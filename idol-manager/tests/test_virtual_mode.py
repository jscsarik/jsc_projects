"""DB29 / actual isolated slot and Qt portrait adapter tests."""
import json,random,sqlite3,tempfile,time,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from PySide6.QtCore import Qt,QSize
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtGui import QImage
from idol_manager.service import GameService
from idol_manager.storage import UserPaths
from idol_manager.save_slots import SlotManager
from idol_manager.database import Database
from idol_manager.migrations import SCHEMA_VERSION
from idol_manager.virtual_world import saved_appearance,assign_appearances
from idol_manager.fictional_names import FemaleNameGenerator
from idol_manager.portraits import pixel_spec,render_pixel,portrait_transform
from idol_manager.ui.thumbnails import ThumbnailCache
from idol_manager.ui.battle_view import CardPhoto

class VirtualModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.temp=tempfile.TemporaryDirectory(prefix='idol_virtual_slot_');cls.addClassCleanup(cls.temp.cleanup)
        cls.root=Path(cls.temp.name);cls.paths=UserPaths(cls.root/'profile');cls.paths.ensure()
        cls.manager=SlotManager(cls.paths,cls.root/'no-photos')
        cls.manager.create(1,approved=True,mode='virtual_test')
        cls.base=cls.paths.slot(1).save

    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(prefix='idol_virtual_case_');self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name)/'test.sqlite3'
        with closing(sqlite3.connect(self.base)) as src,closing(sqlite3.connect(self.path)) as dst:src.backup(dst)
        self.service=GameService(self.root/'no-photos',self.path)

    def test_real_slot_new_game_has200_distinct_frozen_identities(self):
        self.assertTrue(self.service.virtual_mode)
        with closing(self.service.database.connect()) as c:
            self.assertEqual(tuple(c.execute('SELECT COUNT(*),COUNT(DISTINCT name) FROM people').fetchone()),(200,200))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM fictional_identities').fetchone()[0],200)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM person_appearances').fetchone()[0],200)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM annual_assets').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM agencies').fetchone()[0],10)
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
            self.assertTrue(all(p.photo_path=='pixel:'+p.id for p in self.service.scan.people))
        self.assertEqual(self.manager.scan()[0]['state'],'ready')

    def test_no_scan_or_reroll_on_load(self):
        with closing(self.service.database.connect()) as c:before=list(c.iterdump())
        with patch('idol_manager.service.scan_idols',side_effect=AssertionError('photo scan')):
            with patch('idol_manager.fictional_identity.FemaleNameGenerator',side_effect=AssertionError('name reroll')):
                restored=GameService(self.root/'no-photos',self.path)
        with closing(restored.database.connect()) as c:self.assertEqual(list(c.iterdump()),before)

    def test_appearance_immutable_and_repeated_assignment_noop(self):
        p=self.service.scan.people[0]
        with closing(self.service.database.connect()) as c,c:
            before=saved_appearance(c,p.id)
            assign_appearances(c,[p],seed='changed');self.assertEqual(saved_appearance(c,p.id),before)
            for sql in ['UPDATE person_appearances SET config_json=config_json WHERE person_id=?',
                        'DELETE FROM person_appearances WHERE person_id=?']:
                with self.assertRaises(sqlite3.IntegrityError):c.execute(sql,(p.id,))
            with self.assertRaises(sqlite3.IntegrityError):c.execute('INSERT OR REPLACE INTO person_appearances(person_id,asset_version,config_json) VALUES (?,?,?)',(p.id,*[before[0],json.dumps(before[1])]))

    def test_auto_annual70_without_photos_reuses_existing_intake(self):
        from idol_manager.annual_recruitment import intake
        with closing(self.service.database.connect()) as c,c:
            c.execute('DELETE FROM founding_setup');c.execute('UPDATE game_clock SET absolute_day=210')
            self.assertEqual(intake(c,self.root/'no-photos')['status'],'completed')
            self.assertEqual(tuple(c.execute('SELECT COUNT(*),SUM(initial_age BETWEEN 14 AND 16),SUM(initial_age>=17) FROM annual_entries').fetchone()),(70,30,40))
            self.assertEqual(tuple(c.execute('SELECT COUNT(*),COUNT(DISTINCT name) FROM people').fetchone()),(270,270))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM person_appearances').fetchone()[0],270)
            before=list(c.iterdump());intake(c,self.root/'no-photos');self.assertEqual(before,list(c.iterdump()))

    def test_dictionary_exhaustion_allows_duplicates_without_blocking(self):
        g=FemaleNameGenerator(1,surnames=(('김',1),),given_names=('서연',))
        self.assertEqual(g.generate_unique({'김서연'}).full_name,'김서연')

    def test_actual_qt_thumbnail_and_card_use_nearest_and_preserve_aspect(self):
        p=self.service.scan.people[0];r=pixel_spec(self.service.database,p.photo_path)
        original=render_pixel(r);self.assertEqual(original.size(),QSize(144,144))
        cache=ThumbnailCache(self.service.image_root,Path(self.folder.name)/'thumbnails',database=self.service.database,image_size=QSize(360,480));self.addCleanup(cache.close)
        cache.get(p.photo_path);deadline=time.monotonic()+20
        while cache.pending and time.monotonic()<deadline:
            self.app.processEvents();time.sleep(.02)
        self.assertFalse(cache.pending)
        pix=cache.get(p.photo_path);self.assertTrue(getattr(pix,'_idol_pixel_art',False))
        self.assertEqual(portrait_transform(pix),Qt.TransformationMode.FastTransformation)
        card=CardPhoto(190);card.resize(150,190);card.show();card.set_photo(pix);QTest.qWait(30)
        fitted=card.pixmap();self.assertEqual(fitted.width(),fitted.height());self.assertLessEqual(fitted.width(),150)
        expected=QImage(original).scaled(360,480,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation)
        actual=pix.toImage().convertToFormat(QImage.Format.Format_RGBA8888);expected=expected.convertToFormat(QImage.Format.Format_RGBA8888)
        self.assertEqual(bytes(actual.constBits()),bytes(expected.constBits()))
        self.assertIs(cache.get(''),cache.placeholder)
        self.assertIs(cache.get('pixel:missing'),cache.placeholder)
        card.close()

    def test_old_save29_upgrade_adds_only_empty_tables(self):
        # Disposable old-schema fixture, never the actual user save.
        path=Path(self.folder.name)/'legacy.sqlite3';db=Database(path)
        from tests.migration_fixtures import historical_copy
        historical_copy(path,path,28)
        with closing(db.connect()) as c,c:
            c.execute("INSERT INTO people VALUES ('legacy','기존 이름','legacy-name','assets/idols/old.png')")
            before={t[0]:[tuple(v) for v in c.execute('SELECT * FROM "'+t[0]+'"')] for t in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        restored=Database(path)
        with closing(restored.connect()) as c:
            for table,rows in before.items():self.assertEqual(rows,[tuple(v) for v in c.execute('SELECT * FROM "'+table+'"')])
            for table in ['person_appearance_revisions','person_stage_names','person_appearances','virtual_world','fictional_identities']:self.assertEqual(c.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())

    def test_virtual_creation_requires_explicit_test_storage(self):
        with self.assertRaises(ValueError):GameService(self.root,creation_mode='virtual_test')
        with self.assertRaises(ValueError):self.service.new_game(mode='virtual_test')
        with self.assertRaises(ValueError):self.service.new_game()
        with self.assertRaises(ValueError):self.service.new_game(mode='photo')

    def test_stage1_saved_v1_birth_name_survives29_migration_and_v2_dictionary(self):
        from idol_manager.fictional_identity import get_birth_identity,assign_birth_name
        path=Path(self.folder.name)/'stage1.sqlite3';db=Database(path)
        from tests.migration_fixtures import historical_copy
        historical_copy(path,path,28)
        from idol_manager.fictional_identity import install_identity_schema
        with closing(db.connect()) as c,c:
            # Stage 1 deliberately installed this optional table on DB28.
            install_identity_schema(c)
            c.execute("INSERT INTO people VALUES ('stage1','원래 표시 이름','old-key','old-photo.png')")
            c.execute("INSERT INTO fictional_identities(person_id,birth_name,surname,given_name,generator_version,origin) VALUES ('stage1','김승민','김','승민','ko-female-v1','attached')")
        restored=Database(path)
        with closing(restored.connect()) as c,c:
            before=get_birth_identity(c,'stage1')
            self.assertEqual(assign_birth_name(c,'stage1',seed='changed'),before)
            self.assertEqual(before.birth_name,'김승민')
            self.assertEqual(tuple(c.execute("SELECT id,name,name_key,photo_path FROM people WHERE id='stage1'").fetchone()),('stage1','원래 표시 이름','old-key','old-photo.png'))

if __name__=='__main__':unittest.main()
