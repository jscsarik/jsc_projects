from contextlib import closing
import json,sqlite3,unittest
from unittest.mock import patch,Mock
from PySide6.QtCore import Qt,QCoreApplication,QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from idol_manager.config import SKILLS
from idol_manager.database import Database
from idol_manager.game_clock import current_game_date,calendar_for,regular_day_for,season_start
from idol_manager.trainee_camp import COST,plan_ai
from tests import test_finance as fixture

class CampRollTests(unittest.TestCase):
    def test_gap_boundaries_and_both_random_endpoints(self):
        from idol_manager.trainee_camp import camp_roll
        for gap,limits in ((1,(0,1)),(9,(0,1)),(10,(0,1)),(11,(0,2)),(19,(0,2)),(20,(1,2)),(21,(1,2)),(100,(1,2))):
            for endpoint in limits:
                with self.subTest(gap=gap,endpoint=endpoint):
                    rng=Mock();rng.randint.return_value=endpoint
                    self.assertEqual(camp_roll(rng,gap),endpoint);rng.randint.assert_called_once_with(*limits)
        rng=Mock();self.assertEqual(camp_roll(rng,0),0);rng.randint.assert_not_called()

class TraineeCampTests(unittest.TestCase):
    setUpClass=classmethod(fixture.FinanceTests.setUpClass.__func__)
    dump=fixture.FinanceTests.dump
    rows=fixture.FinanceTests.rows
    def setUp(self):
        fixture.FinanceTests.setUp(self)
        self.people=self.add_trainees('ador',6)
        with closing(self.db.connect()) as c,c:
            self.maintenance=calendar_for(c).maintenance_start(1)
            c.execute('UPDATE game_clock SET absolute_day=?',(self.maintenance,))
    def add_trainees(self,agency,count):
        with closing(self.db.connect()) as c,c:
            people=[r[0] for r in c.execute("SELECT person_id FROM roster_memberships WHERE career_status='unassigned' ORDER BY person_id LIMIT ?",(count,))]
            for p in people:
                c.execute('UPDATE idols SET age=16 WHERE person_id=?',(p,))
                c.execute("UPDATE roster_memberships SET agency_id=?,career_status='trainee' WHERE person_id=?",(agency,p))
            return people
    def test_cost_all_skills_caps_average_and_replay_are_exact(self):
        before=self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0]
        potentials=self.rows('SELECT person_id,skill,potential FROM abilities ORDER BY person_id,skill')
        results=self.service.trainee_camp.send('ador',self.people[:5])
        self.assertEqual(before-self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0],5*COST)
        self.assertEqual(len(results),5)
        for r in results:
            caps=dict(self.rows('SELECT skill,potential FROM abilities WHERE person_id=?',(r['person_id'],)))
            self.assertEqual(len(r['after']),8)
            for s,a,b,roll in zip(SKILLS,r['before'],r['after'],r['rolls']):
                self.assertIn(roll,(0,1,2));self.assertEqual(b,min(caps[s],a+roll))
                gap=caps[s]-a
                self.assertIn(roll,(1,2) if gap>=20 else (0,1,2) if gap>10 else (0,1) if gap>0 else (0,))
            self.assertEqual(self.rows('SELECT average FROM idols WHERE person_id=?',(r['person_id'],))[0][0],round(sum(r['after'])/8,2))
        self.assertEqual(potentials,self.rows('SELECT person_id,skill,potential FROM abilities ORDER BY person_id,skill'))
        saved=self.dump();self.assertEqual(results,self.service.trainee_camp.send('ador',list(reversed(self.people[:5]))));self.assertEqual(saved,self.dump())
        with self.assertRaises(ValueError):self.service.trainee_camp.send('ador',self.people[1:6])
        self.assertEqual(saved,self.dump())
        self.assertEqual(sum(-r['cash_delta'] for r in self.finance.ledger('ador') if r['kind']=='trainee_camp'),5*COST)
    def test_zero_fewer_than_five_and_reload(self):
        before=self.dump();self.assertEqual(self.service.trainee_camp.send('ador',[]),[]);self.assertEqual(before,self.dump())
        result=self.service.trainee_camp.send('ador',self.people[:2])
        from idol_manager.trainee_camp import TraineeCampService
        self.assertEqual(TraineeCampService(Database(self.path)).state('ador')['results'],result)
        self.assertEqual(self.rows('SELECT cost FROM trainee_camps'),[(2*COST,)])
    def test_insufficient_funds_invalid_count_duplicate_and_outsiders_do_not_write(self):
        for ids in (self.people,self.people[:1]*2,[self.rows("SELECT person_id FROM roster_memberships WHERE agency_id='jyp' LIMIT 1")[0][0]]):
            before=self.dump()
            with self.assertRaises(ValueError):self.service.trainee_camp.send('ador',ids)
            self.assertEqual(before,self.dump())
        with closing(self.db.connect()) as c,c:c.execute("UPDATE agencies SET funds_krw=100 WHERE id='ador'")
        before=self.dump()
        with self.assertRaises(ValueError):self.service.trainee_camp.send('ador',self.people[:1])
        self.assertEqual(before,self.dump())
        with self.assertRaises(ValueError):self.service.trainee_camp.send('jyp',[])
    def test_outside_maintenance_and_pro_are_blocked(self):
        pro=self.rows("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='first_team' LIMIT 1")[0][0]
        with self.assertRaises(ValueError):self.service.trainee_camp.send('ador',[pro])
        with closing(self.db.connect()) as c,c:c.execute('UPDATE game_clock SET absolute_day=?',(self.maintenance-1,))
        before=self.dump()
        with self.assertRaises(ValueError):self.service.trainee_camp.send('ador',self.people[:1])
        self.assertEqual(before,self.dump())
    def test_failed_payment_rolls_back_growth_cash_and_camp(self):
        before=self.dump()
        with patch('idol_manager.trainee_camp.journal',side_effect=RuntimeError('payment failure')):
            with self.assertRaises(RuntimeError):self.service.trainee_camp.send('ador',self.people[:5])
        self.assertEqual(before,self.dump())
    def test_capped_skills_stay_capped_and_saved_records_are_immutable(self):
        with closing(self.db.connect()) as c,c:c.execute('UPDATE abilities SET value=potential WHERE person_id=?',(self.people[0],))
        r=self.service.trainee_camp.send('ador',self.people[:1])[0];self.assertEqual(r['deltas'],[0]*8)
        before=self.dump()
        for sql in ('UPDATE trainee_camps SET cost=0','DELETE FROM trainee_camps','INSERT OR REPLACE INTO trainee_camps SELECT * FROM trainee_camps'):
            with closing(self.db.connect()) as c,c:
                with self.assertRaises(sqlite3.IntegrityError):c.execute(sql)
        self.assertEqual(before,self.dump())
    def test_ai_uses_same_cost_and_rules_once_and_skips_poor_agency(self):
        self.add_trainees('jyp',6);self.add_trainees('cube',2)
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE agencies SET funds_krw=0 WHERE id='cube'");before=c.execute("SELECT funds_krw FROM agencies WHERE id='jyp'").fetchone()[0]
            plan_ai(c)
            self.assertEqual(before-c.execute("SELECT funds_krw FROM agencies WHERE id='jyp'").fetchone()[0],5*COST)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM trainee_camps WHERE agency_id='cube'"),[(0,)])
        saved=self.dump()
        with closing(self.db.connect()) as c,c:plan_ai(c)
        self.assertEqual(saved,self.dump())
    def test_existing_ai_focus_training_still_runs_for_all_nine_agencies(self):
        from idol_manager.ai_training import plan
        from idol_manager.training_service import FOCUS_COST
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE game_clock SET absolute_day=?',(regular_day_for(c,1,1,1),))
            before=c.execute("SELECT funds_krw FROM agencies WHERE id='jyp'").fetchone()[0]
            # Policy selection must continue to use public skills only.
            c.set_authorizer(lambda action,table,column,*_:sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and column in ('potential','archetype','special_prospect') else sqlite3.SQLITE_OK)
            plan(c,self.base);c.set_authorizer(None)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM training_sheets WHERE confirmed=1').fetchone()[0],9)
            selected=c.execute("SELECT COUNT(*) FROM training_choices WHERE agency_id='jyp' AND skill IS NOT NULL").fetchone()[0]
            self.assertEqual(selected,11)
            self.assertEqual(before-c.execute("SELECT funds_krw FROM agencies WHERE id='jyp'").fetchone()[0],selected*FOCUS_COST)
    def test_new_season_allows_next_camp_and_game_replacement_clears_old_camp(self):
        self.service.trainee_camp.send('ador',self.people[:1])
        with closing(self.db.connect()) as c,c:
            day=season_start(c,2)+calendar_for(c).maintenance_start(2)
            c.execute('UPDATE game_clock SET absolute_day=?',(day,))
        self.service.trainee_camp.send('ador',self.people[:1])
        self.assertEqual(self.rows('SELECT season FROM trainee_camps ORDER BY season'),[(1,),(2,)])
        # Exercise the new table's cascade independently; virtual worlds are
        # intentionally replaced by deleting a slot, not by new_game in-place.
        from idol_manager.trainee_camp import V42_STATEMENTS
        with closing(sqlite3.connect(':memory:')) as c:
            c.execute('PRAGMA foreign_keys=ON');c.execute('CREATE TABLE game(id INTEGER PRIMARY KEY)');c.execute('CREATE TABLE agencies(id TEXT PRIMARY KEY)')
            for sql in V42_STATEMENTS:c.execute(sql)
            c.execute('INSERT INTO game VALUES (1)');c.execute("INSERT INTO agencies VALUES ('ador')")
            c.execute("INSERT INTO trainee_camps VALUES (1,1,'ador',91,2000000,'[]','[]')")
            c.execute('DELETE FROM game');self.assertEqual(c.execute('SELECT COUNT(*) FROM trainee_camps').fetchone()[0],0)
    def test_native_dialog_selection_cancel_confirmation_and_results(self):
        from idol_manager.ui.trainee_camp_dialog import TraineeCampDialog
        from idol_manager.ui.training_page import TrainingPage
        page=TrainingPage(self.service)
        self.assertIn('훈련소',page.camp_button.text())
        from idol_manager.ui.theme import STYLE
        dialog=TraineeCampDialog(self.service,'ador',None)
        def cleanup_windows():
            for widget in (dialog,page):widget.close();widget.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);self.app.processEvents()
        self.addCleanup(cleanup_windows)
        dialog.setStyleSheet(STYLE);dialog.show();self.app.processEvents()
        if self.app.platformName()=='windows':self.assertTrue(QTest.qWaitForWindowExposed(dialog,5000))
        before=self.dump()
        for i in range(2):dialog.table.item(i,0).setCheckState(Qt.CheckState.Checked)
        self.assertIn('4,000,000',dialog.status.text());self.assertTrue(dialog.confirm.isEnabled())
        if self.app.platformName()=='windows':
            from pathlib import Path
            folder=Path(__file__).resolve().parents[1]/'reports/trainee_camp';folder.mkdir(exist_ok=True)
            dialog.grab().save(str(folder/'selection.png'))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):QTest.mouseClick(dialog.confirm,Qt.MouseButton.LeftButton)
        self.assertEqual(before,self.dump())
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):QTest.mouseClick(dialog.confirm,Qt.MouseButton.LeftButton)
        self.assertTrue(dialog.state['confirmed']);self.assertFalse(dialog.confirm.isEnabled());self.assertEqual(dialog.table.rowCount(),2)
        if self.app.platformName()=='windows':
            dialog.grab().save(str(folder/'results.png'))
            from idol_manager.ui.theme_manager import dark_style,DARK_EXTRA
            dialog.setStyleSheet(dark_style(STYLE)+DARK_EXTRA);self.app.processEvents()
            dialog.grab().save(str(folder/'results_dark.png'))
        self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)]);self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_v41_upgrade_only_adds_camp_structure_and_preserves_tables(self):
        with closing(self.db.connect()) as c,c:
            for name, in c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='trainee_camps'").fetchall():c.execute('DROP TRIGGER '+name)
            c.execute('DROP TABLE trainee_camps');c.execute('PRAGMA user_version=41')
            tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            before={t:[tuple(r) for r in c.execute(f'SELECT * FROM "{t}" ORDER BY 1')] for t in tables}
        upgraded=Database(self.path);self.assertTrue(upgraded.last_backup_path.is_file())
        with closing(upgraded.connect()) as c:
            for table,rows in before.items():self.assertEqual(rows,[tuple(r) for r in c.execute(f'SELECT * FROM "{table}" ORDER BY 1')],table)
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],42)

if __name__=='__main__':unittest.main()
