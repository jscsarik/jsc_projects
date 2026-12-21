"""Minimal record membership and trainee termination regression, disposable copies."""
import os
os.environ['QT_QPA_PLATFORM']='windows'
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import unittest,json,sqlite3
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from idol_manager.market_service import MarketError,_new_contract,_move,_close,active_contract,release_penalty
from idol_manager.finance_service import FinanceError,round_10000
from tests import test_draft_contract_rules as draft_fixture
from tests import test_records as records_fixture
OUT=Path(__file__).resolve().parents[1]/'reports/records_trainee_20261127'

class MembershipTests(unittest.TestCase):
    setUpClass=classmethod(records_fixture.RecordsTests.setUpClass.__func__)
    dump=records_fixture.RecordsTests.dump
    def setUp(self):
        records_fixture.RecordsTests.setUp(self)
        # These regression examples use saved 224-day season 2/3 dates.
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE season_calendar SET legacy_seasons=1000000 WHERE id=1')
        self.db.__dict__.pop('_date_calendar',None)
    def prepare(self,arrival=441):
        with closing(self.db.connect()) as c,c:
            c.execute("DELETE FROM development_days WHERE person_id='p1'");c.execute("DELETE FROM market_history WHERE person_id='p1'")
            c.execute('UPDATE game_clock SET absolute_day=458');c.execute("UPDATE roster_memberships SET agency_id=?,career_status='first_team' WHERE person_id='p1'",(self.a,))
            for day,agency in [(7,self.b),(231,self.b),(arrival+1,self.a),(448,self.a)]:c.execute("INSERT INTO development_days VALUES (1,?,'p1',?,'second_team',0)",(day,agency))
            c.execute("INSERT INTO market_history(id,person_id,from_agency,to_agency,absolute_day,kind) VALUES ('offseason-transfer','p1',?,?,?,'fa')",(self.b,self.a,arrival))
    def add_match(self,season,agency):
        with closing(self.db.connect()) as c,c:
            old=c.execute('SELECT * FROM scheduled_matches WHERE status=\'completed\' LIMIT 1').fetchone();mid=f'added-{season}-{agency}'
            schedule=dict(c.execute('SELECT * FROM season_schedules LIMIT 1').fetchone());schedule['season']=season
            c.execute('INSERT OR IGNORE INTO season_schedules('+','.join(schedule)+') VALUES ('+','.join('?' for _ in schedule)+')',tuple(schedule.values()))
            order=c.execute('SELECT COALESCE(MAX(match_order),0)+1 FROM scheduled_matches WHERE season=?',(season,)).fetchone()[0]
            row=dict(old);row.update(id=mid,season=season,week=1,weekday=2 if agency==self.a else 3,day_order=1,match_order=order,status='completed')
            c.execute('INSERT INTO scheduled_matches('+','.join(row)+') VALUES ('+','.join('?' for _ in row)+')',tuple(row.values()))
            result=dict(c.execute('SELECT * FROM match_results LIMIT 1').fetchone());result['match_id']=mid
            c.execute('INSERT INTO match_results('+','.join(result)+') VALUES ('+','.join('?' for _ in result)+')',tuple(result.values()))
            team=dict(c.execute('SELECT * FROM match_team_stats LIMIT 1').fetchone());team.update(match_id=mid,agency_id=agency)
            c.execute('INSERT INTO match_team_stats('+','.join(team)+') VALUES ('+','.join('?' for _ in team)+')',tuple(team.values()))
            stats=dict(c.execute('SELECT * FROM match_player_stats LIMIT 1').fetchone());stats.update(match_id=mid,person_id='p1',agency_id=agency)
            c.execute('INSERT INTO match_player_stats('+','.join(stats)+') VALUES ('+','.join('?' for _ in stats)+')',tuple(stats.values()))
    def team_rows(self):return {(r['season'],r['agency_id']):r['appearances'] for r in self.api.player_seasons('p1') if r['row_type']=='team'}
    def test_offseason_new_team_excluded_but_zero_rows_and_next_season_kept(self):
        self.prepare();self.add_match(3,self.a);before=self.dump()
        self.assertEqual(self.team_rows(),{(1,self.b):0,(2,self.b):0,(3,self.a):1});self.assertEqual(before,self.dump())
        OUT.mkdir(exist_ok=True);(OUT/'season_rows.json').write_text(json.dumps(self.api.player_seasons('p1'),ensure_ascii=False,indent=2),encoding='utf8')
        from idol_manager.service import GameService
        from idol_manager.ui.profile_dialog import ProfilePanel
        from idol_manager.ui.thumbnails import ThumbnailCache
        svc=GameService(self.root,self.path);photos=ThumbnailCache(svc.image_root,Path(self.temp.name)/'profile-cache',database=self.db);panel=ProfilePanel(svc,photos,'p1');self.addCleanup(panel.close);self.addCleanup(photos.close);panel.resize(1500,1000);panel.show();QApplication.processEvents();panel.render_matches()
        cells=[(panel.season_history_table.item(i,0).text(),panel.season_history_table.item(i,1).text(),panel.season_history_table.item(i,2).text()) for i in range(panel.season_history_table.rowCount())]
        names={a.id:a.name for a in svc.agencies()}
        for year,agency,count in [(1,self.b,0),(2,self.b,0),(3,self.a,1)]:self.assertIn((f'시즌 {year}',names[agency],str(count)),cells)
        panel.record_tabs.setCurrentIndex(0)
        for i in range(panel.tabs.count()):
            if '경기' in panel.tabs.tabText(i):panel.tabs.setCurrentIndex(i)
        QApplication.processEvents();panel.grab().save(str(OUT/'season_profile.png'))
    def test_real_two_team_same_season_stats_are_not_merged_or_removed(self):
        self.prepare();self.add_match(2,self.a);self.add_match(2,self.b)
        rows=self.team_rows();self.assertEqual(rows[2,self.a],1);self.assertEqual(rows[2,self.b],1)
    def test_offseason_existing_zero_membership_is_preserved(self):
        self.prepare()
        with closing(self.db.connect()) as c,c:
            c.execute("DELETE FROM development_days WHERE person_id='p1' AND agency_id=?",(self.b,));c.execute("INSERT INTO development_days VALUES (1,430,'p1',?,'second_team',0)",(self.b,))
        self.assertEqual(self.team_rows()[2,self.b],0)
    def test_pre_offseason_arrival_zero_membership_preserved(self):
        self.prepare(arrival=426);self.assertEqual(self.team_rows()[2,self.a],0)
    def test_future_contract_without_move_log_and_earlier_real_contract(self):
        self.prepare()
        with closing(self.db.connect()) as c,c:
            c.execute("DELETE FROM market_history WHERE person_id='p1'");c.execute('UPDATE game_clock SET absolute_day=441');_new_contract(c,'p1',self.a,30000000,1,'pro')
        self.assertNotIn((2,self.a),self.team_rows())
        # A genuine earlier contract in the ending season must retain its zero.
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE game_clock SET absolute_day=300');_new_contract(c,'p1',self.a,30000000,1,'pro')
        self.assertEqual(self.team_rows()[2,self.a],0)

class TerminationTests(unittest.TestCase):
    setUpClass=classmethod(draft_fixture.AnnualContractRules.setUpClass.__func__)
    def setUp(self):
        draft_fixture.AnnualContractRules.setUp(self);self.day(91);self.market=self.service.market
        with self.market.write() as c:
            ids=[r[0] for r in c.execute("SELECT r.person_id FROM roster_memberships r WHERE r.agency_id IS NULL AND r.career_status='unassigned' AND NOT EXISTS(SELECT 1 FROM professional_history h WHERE h.person_id=r.person_id) LIMIT 5")]
            self.people=ids
            for i,person in enumerate(ids):
                c.execute('UPDATE idols SET age=? WHERE person_id=?',(14+i,person));contract=_new_contract(c,person,'ador',20000000 if i<3 else 0,1,'draft_trainee' if i<3 else 'free_trainee',finite_trainee=i<3)
                if i<3:c.execute('INSERT INTO paid_draft_contracts VALUES (?,1,0)',(contract['id'],))
                _move(c,person,'ador','trainee','test-trainee',contract)
    rows=draft_fixture.AnnualContractRules.rows;dump=draft_fixture.AnnualContractRules.dump;day=draft_fixture.AnnualContractRules.day
    def test_one_exact_fee_closed_contract_reload_and_no_future_pay(self):
        person=self.people[0];quote=self.market.trainee_termination_quote('ador',[person]);before=self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0];abilities=self.rows('SELECT * FROM abilities ORDER BY person_id,skill')
        result=self.market.terminate_trainees('ador',[person],request_id='one',expected_contracts=quote['contracts']);self.assertEqual(result['total'],10000000);self.assertEqual(self.rows("SELECT funds_krw FROM agencies WHERE id='ador'"),[(before-10000000,)])
        self.assertEqual(self.rows('SELECT agency_id,career_status FROM roster_memberships WHERE person_id=?',(person,)),[(None,'unassigned')]);self.assertEqual(self.rows('SELECT end_day FROM finance_contracts WHERE id=?',(quote['contracts'][person],)),[(91,)])
        self.assertEqual(abilities,self.rows('SELECT * FROM abilities ORDER BY person_id,skill'))
        from idol_manager.database import Database
        from idol_manager.market_service import MarketService
        restored=MarketService(Database(self.path));before=self.dump();self.assertEqual(result,restored.terminate_trainees('ador',[person],request_id='one'));self.assertEqual(before,self.dump())
        self.day(98)
        with closing(self.db.connect()) as c:
            from idol_manager.market_payroll import allocated_base
            contract=c.execute('SELECT * FROM finance_contracts WHERE id=?',(quote['contracts'][person],)).fetchone();self.assertEqual(allocated_base(c,contract,1,4,98,125)[0],0)
        self.assertNotIn(person,[p['id'] for p in self.market.public_people(available=True) if p['age']>=17])
    def test_five_exact_fee_idempotence_duplicates_and_period_guard(self):
        before=self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0]
        result=self.market.terminate_trainees('ador',self.people,request_id='five');self.assertEqual(result['total'],50000000);self.assertEqual(self.rows("SELECT funds_krw FROM agencies WHERE id='ador'"),[(before-50000000,)])
        snapshot=self.dump();self.assertEqual(result,self.market.terminate_trainees('ador',list(reversed(self.people)),request_id='five'));self.assertEqual(snapshot,self.dump())
        with self.assertRaises(MarketError):self.market.terminate_trainees('ador',self.people[:1],request_id='five')
    def test_insufficient_cash_and_mid_batch_sql_failure_roll_back_everything(self):
        with closing(self.db.connect()) as c,c:c.execute("UPDATE agencies SET funds_krw=49999999 WHERE id='ador'")
        before=self.dump()
        with self.assertRaises(FinanceError):self.market.terminate_trainees('ador',self.people,request_id='poor')
        self.assertEqual(before,self.dump())
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE agencies SET funds_krw=1000000000 WHERE id='ador'");c.execute("CREATE TRIGGER fail_termination BEFORE INSERT ON market_history WHEN NEW.kind='trainee_termination' BEGIN SELECT RAISE(ABORT,'test rollback'); END")
        before=self.dump()
        with self.assertRaises(sqlite3.IntegrityError):self.market.terminate_trainees('ador',self.people,request_id='abort')
        self.assertEqual(before,self.dump())
    def test_invalid_period_stale_contract_duplicate_and_wrong_owner_no_writes(self):
        before=self.dump()
        for ids in ([],[self.people[0]]*2):
            with self.assertRaises(MarketError):self.market.terminate_trainees('ador',ids,request_id='invalid')
        with self.assertRaises(MarketError):self.market.terminate_trainees('ador',self.people,request_id='stale',expected_contracts={})
        with self.assertRaises(MarketError):self.market.terminate_trainees('jyp',self.people,request_id='other')
        self.assertEqual(before,self.dump());self.day(98);before=self.dump()
        with self.assertRaises(MarketError):self.market.terminate_trainees('ador',self.people,request_id='wrong-day')
        self.assertEqual(before,self.dump())
    def debut(self,person):
        self.day(224)
        with self.market.write() as c:
            c.execute('UPDATE idols SET age=18 WHERE person_id=?',(person,));old=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='second_team' LIMIT 1").fetchone()[0];_close(c,active_contract(c,old),224);_move(c,old,None,'fa','test-vacancy')
            # Free trainee debut follows the existing fixed-salary API, not a paid-draft promotion.
            c.execute('DELETE FROM paid_draft_contracts WHERE contract_id=?',(active_contract(c,person)['id'],))
        n=self.market.start_negotiation('ador',person,'debut')
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=0;self.assertTrue(self.market.offer(n,30000000,1,request_id='debut:'+person)['accepted'])
    def test_pro_formula_no_minimum_and_both_existing_payment_methods(self):
        with closing(self.db.connect()) as c:
            for annual,total in ((30000000,10000000),(60000000,20000000),(90000000,30000000)):
                contract=dict(annual_krw=annual,start_day=224,end_day=434,end_season=2)
                self.assertEqual(release_penalty(c,contract,224),total)
            self.assertLess(release_penalty(c,contract,405),10000000)
        for person,method in zip(self.people[-2:],('immediate','installments')):
            self.debut(person);before=self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0];snapshot=self.dump()
            with self.assertRaises(MarketError):self.market.terminate_trainees('ador',[person],request_id='not-trainee:'+person)
            self.assertEqual(snapshot,self.dump());quote=self.market.release_quote('ador',person);self.assertEqual(quote['total'],10000000)
            plan=self.market.release('ador',person,method,request_id='pro:'+person);self.assertEqual(plan['total'],10000000)
            self.assertEqual(self.rows("SELECT funds_krw FROM agencies WHERE id='ador'"),[(before-(10000000 if method=='immediate' else 0),)])
            if method=='installments':
                self.assertIsNone(plan['debt_id']);self.assertEqual(self.market.release_balances('ador')[-1]['remaining'],10000000);self.assertEqual(plan['next_day'],231)
                from idol_manager.market_service import _installments
                self.day(231)
                with self.market.write() as c:_installments(c,231)
                self.assertEqual(self.rows("SELECT funds_krw FROM agencies WHERE id='ador'"),[(before-1000000,)]);self.assertEqual(self.market.release_balances('ador')[-1]['remaining'],9000000)
                self.assertEqual(self.rows('SELECT paid_count,next_day FROM market_release_plans WHERE id=?',(plan['id'],)),[(1,238)])
                saved=self.dump()
                with self.market.write() as c:_installments(c,231)
                self.assertEqual(saved,self.dump())
        self.assertEqual(self.rows("SELECT COUNT(*) FROM finance_ledger WHERE kind='trainee_termination_penalty'"),[(0,)])
    def test_windows_ui_batch_cancel_then_save_refresh(self):
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        app=QApplication.instance() or QApplication([]);self.assertEqual(app.platformName(),'windows');photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'ui-cache',database=self.db);w=MarketPage(self.service,photos);self.addCleanup(w.close);self.addCleanup(photos.close);w.resize(1600,950);w.show();w.tabs.setCurrentIndex(5);app.processEvents()
        for row in range(w.trainee_table.rowCount()):
            item=w.trainee_table.item(row,0)
            if item.data(Qt.ItemDataRole.UserRole) in self.people[:3]:item.setCheckState(Qt.CheckState.Checked);w.trainee_table.setCurrentCell(row,0)
        self.assertTrue(w.terminate_trainee_button.isEnabled());before=self.dump()
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No) as confirm:QTest.mouseClick(w.terminate_trainee_button,Qt.MouseButton.LeftButton)
        self.assertIn('3,000만원',confirm.call_args.args[2]);self.assertEqual(before,self.dump());OUT.mkdir(exist_ok=True);w.grab().save(str(OUT/'trainee_before.png'))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
            QTest.mouseClick(w.terminate_trainee_button,Qt.MouseButton.LeftButton);warning.assert_not_called()
        from idol_manager.migrations import SCHEMA_VERSION
        app.processEvents();self.assertEqual(self.rows("SELECT COUNT(*) FROM market_history WHERE kind='trainee_termination'"),[(3,)]);w.grab().save(str(OUT/'trainee_after.png'));self.assertEqual(self.rows('PRAGMA user_version'),[(SCHEMA_VERSION,)]);self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)]);self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])

if __name__=='__main__':unittest.main()
