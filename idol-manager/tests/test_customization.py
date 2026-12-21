import json,sqlite3,tempfile,unittest,time
from pathlib import Path
from contextlib import closing
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSize
from idol_manager.service import GameService
from idol_manager.customization import activity_names
from idol_manager.virtual_world import saved_appearance
from idol_manager.portraits import render_pixel,pixel_spec
from idol_manager.ui.thumbnails import ThumbnailCache
from idol_manager.ui.customization_dialog import AppearanceDialog

ROOT=Path(__file__).resolve().parents[1]
class CustomizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.path=Path(self.temp.name)/'game.sqlite3'
        with closing(sqlite3.connect(ROOT/'diagnostics/virtual_stage2_20261122/regular_ui.sqlite3')) as src,closing(sqlite3.connect(self.path)) as dst:src.backup(dst)
        self.game=GameService(ROOT,self.path);self.api=self.game.customization
        with closing(self.game.database.connect()) as c:
            self.player=c.execute('SELECT agency_id FROM player_settings').fetchone()[0]
            self.pid=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id=? AND career_status='second_team'",(self.player,)).fetchone()[0]
            self.ai=c.execute('SELECT person_id FROM roster_memberships WHERE agency_id<>?',(self.player,)).fetchone()[0]
    def config(self):
        state=self.api.state(self.pid);config=dict(state['appearance'][1]);config['hair_id']='H02' if config['hair_id']!='H02' else 'H03';return state,config
    def test_alias_once_birth_and_ids_preserved(self):
        before=self.api.state(self.pid);self.assertIsNone(before['stage_name']);self.api.confirm_stage_name(self.pid,'루아')
        self.assertEqual(self.api.state(self.pid)['birth_name'],before['birth_name'])
        with closing(self.game.database.connect()) as c:self.assertEqual(activity_names(c,{self.pid:'old'})[self.pid],'루아')
        with self.assertRaises(ValueError):self.api.confirm_stage_name(self.pid,'새이름')
        with closing(self.game.database.connect()) as c,c:
            for sql in ['UPDATE person_stage_names SET stage_name=stage_name','DELETE FROM person_stage_names',"INSERT OR REPLACE INTO person_stage_names SELECT * FROM person_stage_names","UPDATE people SET name='변경' WHERE id=?"]:
                with self.assertRaises(sqlite3.IntegrityError):c.execute(sql,(self.pid,) if '?' in sql else ())
    def test_permissions_ai_draft_contract(self):
        with self.assertRaises(ValueError):self.api.confirm_stage_name(self.ai,'차단')
        with closing(self.game.database.connect()) as c,c:c.execute("UPDATE draft_state SET status='in_progress'")
        with self.assertRaises(ValueError):self.api.confirm_stage_name(self.pid,'차단')
        with closing(self.game.database.connect()) as c,c:
            c.execute("UPDATE draft_state SET status='completed'");c.execute('DELETE FROM finance_contracts WHERE person_id=?',(self.pid,))
        with self.assertRaises(ValueError):self.api.confirm_stage_name(self.pid,'차단')
    def test_preview_cancel_and_20_choices(self):
        before=self.api.state(self.pid);dialog=AppearanceDialog(self.game,self.pid)
        for field in ['hair_id','eye_id','mouth_id']:self.assertEqual(dialog.fields[field].count(),20)
        dialog.randomize();dialog.reject();self.assertEqual(self.api.state(self.pid),before)
    def test_revision_reload_original_protection_and_conflict(self):
        before,config=self.config();self.assertEqual(self.api.save_appearance(self.pid,config,expected_revision=0),1)
        loaded=GameService(ROOT,self.path).customization.state(self.pid);self.assertEqual(loaded['appearance'][1],config)
        with self.assertRaises(ValueError):self.api.save_appearance(self.pid,before['appearance'][1],expected_revision=0)
        with closing(self.game.database.connect()) as c,c:
            self.assertEqual(json.loads(c.execute('SELECT config_json FROM person_appearances WHERE person_id=?',(self.pid,)).fetchone()[0]),before['appearance'][1])
            for table in ['person_appearances','person_appearance_revisions']:
                for op in ['UPDATE '+table+' SET config_json=config_json','DELETE FROM '+table,'INSERT OR REPLACE INTO '+table+' SELECT * FROM '+table]:
                    with self.assertRaises(sqlite3.IntegrityError):c.execute(op)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
    def test_transfer_release_rehire_persistence(self):
        self.api.confirm_stage_name(self.pid,'루아');before,config=self.config();self.api.save_appearance(self.pid,config,expected_revision=0)
        with closing(self.game.database.connect()) as c,c:c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='fa' WHERE person_id=?",(self.pid,))
        self.assertEqual(self.api.state(self.pid)['appearance'][1],config)
        with self.assertRaises(ValueError):self.api.save_appearance(self.pid,before['appearance'][1],expected_revision=1)
        with closing(self.game.database.connect()) as c,c:c.execute("UPDATE roster_memberships SET agency_id=?,career_status='second_team' WHERE person_id=?",(self.player,self.pid))
        with self.assertRaises(ValueError):self.api.confirm_stage_name(self.pid,'다시')
        self.assertEqual(self.api.state(self.pid)['stage_name'],'루아')
    def test_cache_invalidation_and_determinism(self):
        cache=ThumbnailCache(ROOT,Path(self.temp.name)/'cache',database=self.game.database);self.addCleanup(cache.close)
        source='pixel:'+self.pid;cache.get(source);old=cache.specs[source];before,config=self.config();self.api.save_appearance(self.pid,config,expected_revision=0)
        self.assertNotIn(source,cache.specs);cache.get(source);new=cache.specs[source];self.assertNotEqual(new,old)
        self.assertEqual(render_pixel(new),render_pixel(pixel_spec(self.game.database,source)))
    def test_related_rows_unchanged(self):
        def snapshot():
            with closing(self.game.database.connect()) as c:
                tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'") if r[0] not in ('people','person_stage_names','person_appearance_revisions')]
                return {t:sorted(repr(tuple(r)) for r in c.execute('SELECT * FROM "'+t+'"')) for t in tables}
        before=snapshot();self.api.confirm_stage_name(self.pid,'루아');_,config=self.config();self.api.save_appearance(self.pid,config,expected_revision=0);self.assertEqual(before,snapshot())

    def test_completed_match_and_record_names_resolve_without_rewriting_snapshot(self):
        game=self.game
        game.calendar.advance_day(expected_absolute_day=7)
        sheet=game.training.state(self.player);game.training.save(self.player,{},confirm=True,expected_revision=sheet['revision'])
        game.calendar.advance_day(expected_absolute_day=8)
        match=next(f for f in game.matches.fixtures() if f.player_participates)
        result=game.matches.play(match.id)
        person=next(p['person_id'] for p in result.players if p['agency_id']==self.player)
        with closing(game.database.connect()) as c:before=c.execute('SELECT input_json FROM match_runs WHERE match_id=?',(match.id,)).fetchone()[0]
        game.customization.confirm_stage_name(person,'루아')
        self.assertEqual(game.matches.result_names(match.id)[person],'루아')
        records=game.records.players(season=1,person_ids=[person]);self.assertTrue(any(p['name']=='루아' for p in records))
        with closing(game.database.connect()) as c:self.assertEqual(c.execute('SELECT input_json FROM match_runs WHERE match_id=?',(match.id,)).fetchone()[0],before)
