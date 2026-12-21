"""DB36 weekly timetable; disposable databases and migration copies only."""
import unittest,sqlite3
from contextlib import closing
from tests import test_offseason_priority as fixture
from idol_manager.game_clock import GameDate,SeasonCalendar
from idol_manager.market_service import process_market
from idol_manager.offseason_policy import pending,description
from idol_manager.database import Database

class OffseasonWeekSchedule(unittest.TestCase):
    prepare=fixture.PriorityOffseasonTests.prepare
    setUpClass=classmethod(fixture.PriorityOffseasonTests.setUpClass.__func__)
    rows=fixture.PriorityOffseasonTests.rows;day=fixture.PriorityOffseasonTests.day
    resolve=fixture.PriorityOffseasonTests.resolve;dump=fixture.PriorityOffseasonTests.dump
    def setUp(self):
        fixture.PriorityOffseasonTests.setUp(self)
        with closing(self.db.connect()) as c,c:c.execute('UPDATE offseason_policy SET schedule_first_season=1')
    def finish_draft(self):
        self.day(205);api=self.service.annual_draft;api.start()
        for _ in range(30):
            s=api.state();t=s['turn'];p=next(p for p in s['candidates'] if p['new'] and p['age']<17)
            api.pick(t['agency_id'],p['id'],expected_pick=t['pick_number'])
        self.assertEqual(api.state()['session']['status'],'completed')
    def test_day_windows_and_legacy_calendar(self):
        days=[GameDate(i) for i in range(203,210)]
        self.assertEqual([d.draft_open for d in days],[False,False,True,False,False,False,False])
        self.assertEqual([d.management_open for d in days],[False,False,False,True,True,True,True])
        self.assertEqual([d.debut_open for d in days],[False,True,False,True,True,True,True])
        self.assertTrue(GameDate(204,SeasonCalendar(0,2)).draft_open)
        self.assertTrue(GameDate(210+205,SeasonCalendar(0,2)).draft_open)
    def test_monday_only_intake_then_tuesday_exclusive_gate(self):
        self.assertEqual(self.rows('SELECT COUNT(*) FROM annual_entries'),[(70,)])
        before=self.rows('SELECT * FROM annual_entries ORDER BY person_id')
        self.assertNotEqual(self.market.action_reason('ador','renew'),'')
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=203).absolute_day,204)
        self.assertEqual(self.rows('SELECT COUNT(*) FROM trainee_weeks'),[(0,)])
        self.assertEqual(self.market.action_reason('ador','renew'),'')
        with self.assertRaisesRegex(ValueError,'화요일.*재계약'):self.service.calendar.advance_day(expected_absolute_day=204)
        self.resolve()
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=204).absolute_day,205)
        self.service.annual_draft.start();self.service.annual_draft.rescan()
        self.assertEqual(before,self.rows('SELECT * FROM annual_entries ORDER BY person_id'))
        with self.assertRaisesRegex(ValueError,'수요일.*드래프트'):self.service.calendar.advance_day(expected_absolute_day=205)
    def test_thursday_lottery_friday_bid_sunday_award_next_season(self):
        self.day(204);self.resolve();self.finish_draft()
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=205).absolute_day,206)
        recruits=self.service.recruitment
        candidate=recruits.candidates()[0]
        recruits.apply('ador',[candidate.id],expected_revision=0)
        state=recruits.state('ador');self.assertEqual((state['application_day'],state['draw_day']),(206,206))
        fa=next(p for p in self.market.public_people(available=True) if p['debut_season'] is not None and p['age']>=17)
        auction=self.market.bid('ador',fa['id'],fa['market'],1,request_id='thu-bid')
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=206).absolute_day,207)
        self.assertTrue(recruits.state('ador')['closed'])
        self.assertEqual(self.rows('SELECT COUNT(*) FROM trainee_weeks'),[(1,)])
        self.market.bid('ador',fa['id'],fa['market']*11//10,1,request_id='fri-bid')
        self.assertEqual(self.rows('SELECT deadline FROM market_auctions WHERE id=?',(auction,)),[(209,)])
        self.day(208)
        with self.assertRaisesRegex(ValueError,'금요일'):self.market.bid('ador',fa['id'],fa['market']*12//10,1,request_id='late')
        with self.market.write() as c:process_market(c,208,run_ai=False)
        self.assertEqual(self.rows('SELECT status FROM market_auctions WHERE id=?',(auction,)),[('open',)])
        self.day(209)
        with self.market.write() as c:process_market(c,209,run_ai=False)
        self.assertEqual(self.rows('SELECT winner FROM market_auctions WHERE id=?',(auction,)),[('ador',)])
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=209).absolute_day,210)
        self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)]);self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_release_is_not_limited_to_tuesday(self):
        for day in range(203,210):
            self.day(day);self.assertEqual(self.market.action_reason('ador','release'),'')
        self.day(204);self.assertEqual(self.market.action_reason('ador','debut'),'')
        self.day(205);self.assertNotEqual(self.market.action_reason('ador','debut'),'')
    def test_tuesday_trainee_debut_termination_and_professional_release(self):
        from idol_manager.market_service import _new_contract,_move
        self.day(204)
        candidates=[p for p in self.market.public_people(available=True) if 17<=p['age']<26 and p['debut_season'] is None][:2]
        self.assertEqual(len(candidates),2)
        self.day(7)
        with self.market.write() as c:
            for p in candidates:
                contract=_new_contract(c,p['id'],'ador',0,1,'free_trainee')
                _move(c,p['id'],'ador','trainee','trainee',contract,'tuesday-fixture:'+p['id'])
        self.day(204)
        outgoing=next(p for p in self.own if p['career_status']=='second_team')
        quote=self.market.release_quote('ador',outgoing['id'])
        released=self.market.release('ador',outgoing['id'],'immediate',request_id='tuesday-release')
        self.assertEqual(released['total'],quote['total'])
        with self.assertRaisesRegex(ValueError,'같은 시즌'):self.market.start_negotiation('ador',candidates[0]['id'],'debut')
        self.day(210)
        n=self.market.start_negotiation('ador',candidates[0]['id'],'debut')
        self.assertTrue(self.market.offer(n,30000000,1,request_id='tuesday-debut')['accepted'])
        termination=self.market.trainee_termination_quote('ador',[candidates[1]['id']])
        self.assertEqual(termination['total'],10000000)
        before=self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0]
        self.market.terminate_trainees('ador',[candidates[1]['id']],request_id='tuesday-terminate')
        self.assertEqual(before-self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0],10000000)
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_db35_midweek_defers_without_rewriting_records(self):
        self.day(205)
        from tests.migration_fixtures import historical_copy
        historical_copy(self.path,self.path,35)
        tables=['people','idols','abilities','finance_contracts','market_terms','market_history','game_clock','annual_entries']
        before={t:self.rows('SELECT * FROM '+t+' ORDER BY 1') for t in tables}
        upgraded=Database(self.path);self.assertTrue(upgraded.last_backup_path.exists())
        self.assertEqual(self.rows('SELECT schedule_first_season FROM offseason_policy'),[(2,)])
        from tests.migration_fixtures import assert_preserved
        assert_preserved(self,upgraded.last_backup_path,upgraded,tables=tables)
        with closing(upgraded.connect()) as c:
            from idol_manager.game_clock import current_game_date
            self.assertFalse(current_game_date(c).revised_offseason)
        self.day(210)
        with closing(upgraded.connect()) as c:self.assertTrue(current_game_date(c).revised_offseason)
        saved=self.dump();Database(self.path);self.assertEqual(saved,self.dump())
    def test_db35_monday_adopts_without_rewind(self):
        from tests.migration_fixtures import historical_copy
        historical_copy(self.path,self.path,35)
        Database(self.path)
        self.assertEqual(self.rows('SELECT schedule_first_season FROM offseason_policy'),[(1,)])
        self.assertEqual(self.rows('SELECT absolute_day FROM game_clock'),[(203,)])
    def test_windows_market_schedule_and_application_buttons(self):
        import os,subprocess,sys
        if os.environ.get('IDOL_WEEK_SCHEDULE_UI_TEST')!='1':
            result=subprocess.run([sys.executable,'-m','unittest',self.id(),'-q'],env={**os.environ,'IDOL_WEEK_SCHEDULE_UI_TEST':'1','QT_QPA_PLATFORM':'windows'},capture_output=True,text=True,errors='replace',timeout=90)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr);return
        from pathlib import Path
        from PySide6.QtWidgets import QApplication
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        app=QApplication.instance() or QApplication([]);self.assertEqual(app.platformName(),'windows')
        photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'cache',database=self.db)
        self.addCleanup(photos.close)
        self.day(204);w=MarketPage(self.service,photos);self.addCleanup(w.close);w.resize(1500,950);w.show();app.processEvents()
        self.assertIn('화 원소속 우선 재계약',w.info.text());self.assertIn('수 통합 3R',w.info.text());self.assertFalse(w.recruit_button.isEnabled())
        self.resolve();self.finish_draft();self.day(206);w.reload();app.processEvents()
        self.assertTrue(w.recruit_button.isEnabled());self.assertIn('목 FA 개장',w.info.text())
        output=Path(__file__).resolve().parents[1]/'reports/offseason_week_schedule';output.mkdir(exist_ok=True)
        w.grab().save(str(output/'thursday_market.png'))

if __name__=='__main__':unittest.main()
