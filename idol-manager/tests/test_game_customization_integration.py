import json,sqlite3,time,unittest,unicodedata
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from PySide6.QtWidgets import QDialogButtonBox,QMessageBox
from PySide6.QtCore import Qt,QSize
from PySide6.QtTest import QTest
from tests import test_customization as fixtures
from idol_manager.customization import normalize_stage_name
from idol_manager.ui.customization_dialog import AppearanceDialog,StageNameDialog
from idol_manager.portraits import pixel_engine,pixel_spec,pixel_cache_key,render_pixel
from idol_manager.virtual_world import CUSTOMIZED_ASSET_VERSION
from idol_manager.ui.thumbnails import ThumbnailCache

class GameCustomizerIntegrationTests(unittest.TestCase):
    setUpClass=classmethod(fixtures.CustomizationTests.setUpClass.__func__)
    setUp=fixtures.CustomizationTests.setUp
    config=fixtures.CustomizationTests.config
    def test_shared_name_validation_and_preview(self):
        w=StageNameDialog(self.game,self.pid);self.addCleanup(w.close)
        for name in ['', '   ','가'*21,'루아\n','루\u200b아','<루아>','--']:
            with self.assertRaises(ValueError):normalize_stage_name(name)
            with self.assertRaises(ValueError):self.api.confirm_stage_name(self.pid,name)
            w.input.setText(name);self.assertFalse(w.confirm_button.isEnabled(),repr(name))
        w.input.setText('  루아  ');self.assertTrue(w.confirm_button.isEnabled());self.assertIn('루아',w.preview.text());self.assertIn(self.api.state(self.pid)['birth_name'],w.birth_label.text())
        self.assertEqual(normalize_stage_name(unicodedata.normalize('NFD','루아')),'루아')
    def test_alias_duplicate_same_name_idempotent(self):
        before=self.api.state(self.pid)
        with closing(self.game.database.connect()) as c:identity=tuple(c.execute('SELECT id,name_key,photo_path FROM people WHERE id=?',(self.pid,)).fetchone())
        self.assertEqual(self.api.confirm_stage_name(self.pid,'루아'),'루아');generation=self.api.generation
        self.assertEqual(self.api.confirm_stage_name(self.pid,' 루아 '),'루아');self.assertEqual(self.api.generation,generation)
        with self.assertRaises(ValueError):self.api.confirm_stage_name(self.pid,'새이름')
        with closing(self.game.database.connect()) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM person_stage_names WHERE person_id=?',(self.pid,)).fetchone()[0],1)
        self.assertEqual(self.api.state(self.pid)['birth_name'],before['birth_name'])
        with closing(self.game.database.connect()) as c:self.assertEqual(tuple(c.execute('SELECT id,name_key,photo_path FROM people WHERE id=?',(self.pid,)).fetchone()),identity)
    def test_alias_cancel_and_confirmation_no_write_until_yes(self):
        w=StageNameDialog(self.game,self.pid);self.addCleanup(w.close);w.input.setText('루아');before=self.api.state(self.pid)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):w.apply()
        self.assertEqual(before,self.api.state(self.pid));w.reject()
        with closing(self.game.database.connect()) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM person_stage_names').fetchone()[0],0)
    def test_failed_old_contract_does_not_block_confirmed_recruit(self):
        with closing(self.game.database.connect()) as c,c:
            c.execute("INSERT INTO founding_contracts(person_id,agency_id,round_number,status) VALUES (?,?,1,'failed') ON CONFLICT(person_id) DO UPDATE SET status='failed'",(self.pid,self.player))
        self.assertEqual(self.api.state(self.pid)['reason'],'');self.api.confirm_stage_name(self.pid,'루아')
    def test_open_negotiation_blocks_both_edit_apis(self):
        with closing(self.game.database.connect()) as c,c:c.execute("INSERT INTO market_negotiations(id,agency_id,person_id,purpose,status,started_day,context) VALUES ('cosmetic-guard',?,?,'renew','open',7,'cosmetic-test')",(self.player,self.pid))
        _,config=self.config()
        with self.assertRaises(ValueError):self.api.confirm_stage_name(self.pid,'루아')
        with self.assertRaises(ValueError):self.api.save_appearance(self.pid,config,expected_revision=0)
    def test_annual_session_completion_is_checked(self):
        with closing(self.game.database.connect()) as c,c:
            c.execute("INSERT INTO annual_sessions(season,target_season,status,order_json,started_day) VALUES (99,100,'in_progress','[]',7)")
            c.execute("INSERT INTO annual_turns(season,pick_number,round_number,agency_id,pick_id,person_id,status) VALUES (99,1,1,?,'cosmetic-right',?,'signed')",(self.player,self.pid))
        with self.assertRaises(ValueError):self.api.confirm_stage_name(self.pid,'루아')
        with closing(self.game.database.connect()) as c,c:c.execute("UPDATE annual_sessions SET status='completed' WHERE season=99")
        self.assertEqual(self.api.state(self.pid)['reason'],'')
    def test_random_reset_and_cancel_are_pure_preview(self):
        before=self.api.state(self.pid);w=AppearanceDialog(self.game,self.pid);self.addCleanup(w.close);raw=pixel_engine().raw
        self.assertEqual(raw(w.image),raw(render_pixel(before['appearance'])))
        w.randomize();self.assertEqual(self.api.state(self.pid),before);self.assertTrue(w._edited)
        w.reset();self.assertEqual(w.config(),before['appearance'][1]);self.assertEqual(raw(w.image),raw(render_pixel(before['appearance'])))
        self.assertFalse(w._edited);w.reject();self.assertEqual(self.api.state(self.pid),before)
    def test_edited_preview_profile_and_thumbnail_pixels_match(self):
        cache=ThumbnailCache(self.game.root,Path(self.temp.name)/'cache',database=self.game.database);self.addCleanup(cache.close)
        source='pixel:'+self.pid;old=pixel_spec(self.game.database,source);cache.get(source)
        w=AppearanceDialog(self.game,self.pid);self.addCleanup(w.close)
        config=dict(w.config(),face_id='F04',hair_id='H09',eye_id='E09',mouth_id='M03');w.set_config(config,edited=True);preview=pixel_engine().raw(w.image);w.apply()
        new=pixel_spec(self.game.database,source);self.assertEqual(new[0],CUSTOMIZED_ASSET_VERSION);self.assertNotEqual(pixel_cache_key(old,QSize(88,104)),pixel_cache_key(new,QSize(88,104)))
        self.assertEqual(pixel_engine().raw(render_pixel(new)),preview);self.assertNotIn(source,cache.specs)
        cache.get(source);end=time.monotonic()+15
        while cache.pending and time.monotonic()<end:self.app.processEvents();time.sleep(.02)
        self.assertFalse(cache.pending);thumb=cache.get(source).toImage();expected=render_pixel(new).scaled(88,104,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation)
        self.assertEqual(pixel_engine().raw(thumb),pixel_engine().raw(expected))
    def test_revision_retry_no_duplicate_and_invalid_payload_atomic(self):
        _,config=self.config();self.assertEqual(self.api.save_appearance(self.pid,config,expected_revision=0),1);generation=self.api.generation
        self.assertEqual(self.api.save_appearance(self.pid,dict(config),expected_revision=0),1);self.assertEqual(generation,self.api.generation)
        for bad in [{},dict(config,unknown='x'),dict(config,eye_id='E999')]:
            with self.assertRaises(ValueError):self.api.save_appearance(self.pid,bad,expected_revision=1)
        with closing(self.game.database.connect()) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM person_appearance_revisions WHERE person_id=?',(self.pid,)).fetchone()[0],1)
    def test_insert_failure_rolls_back_without_cache_notification(self):
        before=self.api.state(self.pid);generation=self.api.generation
        with closing(self.game.database.connect()) as c,c:c.execute("CREATE TRIGGER test_edit_failure BEFORE INSERT ON person_appearance_revisions BEGIN SELECT RAISE(ABORT,'injected');END")
        _,config=self.config()
        with self.assertRaises(sqlite3.IntegrityError):self.api.save_appearance(self.pid,config,expected_revision=0)
        self.assertEqual(self.api.state(self.pid),before);self.assertEqual(self.api.generation,generation)
    def test_alias_projection_failure_rolls_back_identity(self):
        before=self.api.state(self.pid)
        with closing(self.game.database.connect()) as c,c:c.execute("CREATE TRIGGER test_name_failure BEFORE UPDATE OF name ON people BEGIN SELECT RAISE(ABORT,'injected');END")
        with self.assertRaises(sqlite3.IntegrityError):self.api.confirm_stage_name(self.pid,'루아')
        self.assertEqual(self.api.state(self.pid),before)
    def test_owner_change_while_editor_open_blocks_save(self):
        w=AppearanceDialog(self.game,self.pid);self.addCleanup(w.close);w.randomize()
        with closing(self.game.database.connect()) as c,c:c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='fa' WHERE person_id=?",(self.pid,))
        before=self.api.state(self.pid)
        with patch.object(QMessageBox,'warning'):w.apply()
        self.assertEqual(self.api.state(self.pid),before)
    def test_confirmed_alias_readonly_ui(self):
        self.api.confirm_stage_name(self.pid,'루아');w=StageNameDialog(self.game,self.pid);self.addCleanup(w.close)
        self.assertTrue(w.input.isReadOnly());self.assertFalse(w.confirm_button.isEnabled())

    def test_destroyed_qt_cache_does_not_fail_committed_save(self):
        from shiboken6 import delete
        cache=ThumbnailCache(self.game.root,Path(self.temp.name)/'dead-cache',database=self.game.database);delete(cache)
        self.assertEqual(self.api.confirm_stage_name(self.pid,'루아'),'루아');self.assertEqual(self.api.state(self.pid)['stage_name'],'루아')
