"""Historical status, salary display and native Qt checks on disposable DBs."""
import unittest,json,os,subprocess,sys
from contextlib import closing
from pathlib import Path
from tests import test_profile_biography as fixture
from idol_manager.market_service import _settlement,process_market

class ProfileCareerTests(unittest.TestCase):
    setUpClass=classmethod(fixture.BiographyTests.setUpClass.__func__)
    setUp=fixture.BiographyTests.setUp
    rows=fixture.BiographyTests.rows;day=fixture.BiographyTests.day;dump=fixture.BiographyTests.dump
    person=fixture.BiographyTests.person;candidate=fixture.BiographyTests.candidate;start=fixture.BiographyTests.start;data=fixture.BiographyTests.data
    def team_rows(self,person):return [r for r in self.service.records.player_seasons(person) if r['row_type']=='team']
    def add_match(self,person):
        with closing(self.db.connect()) as c,c:
            m=c.execute('SELECT * FROM scheduled_matches WHERE week=13 AND weekday=2 LIMIT 1').fetchone()
            c.execute("UPDATE scheduled_matches SET status='completed' WHERE id=?",(m['id'],))
            c.execute("INSERT INTO match_results(match_id,resolution,winner_id,loser_id,summary_json) VALUES (?,'normal','ador','jyp','{}')",(m['id'],))
            c.execute("INSERT INTO match_team_stats VALUES (?,'ador',30,0,30,'win',1,0)",(m['id'],))
            c.execute("INSERT INTO match_player_stats VALUES (?,?,'ador',?,60,30,30,30,30,0,0,0,0,.5,.5,'win',0,0)",(m['id'],person,m['content_id']))
            for i in range(60):
                c.execute("INSERT INTO match_events VALUES (?,?, 'ador',?,?,?,?,0,?,.5,.1,?)",(m['id'],i+1,person,'main' if i<30 else 'support','vocal' if i<30 else 'dance',i+1,i+1,int(i%2==0)))
    def payments(self,person):
        contract=self.rows('SELECT id,annual_krw FROM finance_contracts WHERE person_id=? ORDER BY start_day LIMIT 1',(person,))[0]
        with closing(self.db.connect()) as c,c:
            settlement=_settlement(c,'ador','career-test-payments')
            for season in (1,2,3):
                for cycle in range(1,7):
                    c.execute("INSERT INTO finance_payroll VALUES (?,1,?,?,?,'ador',?,?,?,8050000,4,0,0,810000,7240000,6500000,'{}')",(f'pay:{season}:{cycle}',settlement['id'],contract[0],person,season,cycle,contract[1]))
    def test_trainee_seasons_keep_rows_without_numeric_zero_or_career_stats(self):
        person=self.candidate();self.start(person,'ador',7,kind='draft_trainee',role='trainee',reason='trainee',annual=30000000);self.day(300)
        before=self.dump();rows=self.team_rows(person)
        self.assertEqual({r['season'] for r in rows},{1,2})
        for r in rows:self.assertEqual(r['season_status'],'trainee');self.assertIsNone(r['appearances']);self.assertIsNone(r['wins']);self.assertIsNone(r['attempts']);self.assertIsNone(r['rate'])
        total=self.service.records.player_seasons(person)[-1];self.assertEqual(total['season_status'],'trainee');self.assertIn('프로 0시즌',total['label'])
        d=self.data(person);self.assertEqual(d['statistics']['appearances'],{});self.assertEqual(before,self.dump())
    def test_professional_without_appearance_remains_zero(self):
        person=self.person();self.day(7);rows=self.team_rows(person)
        self.assertTrue(rows);self.assertEqual(rows[0]['season_status'],'pro');self.assertEqual(rows[0]['appearances'],0);self.assertEqual(rows[0]['status_text'],'0경기 · 미출전')
    def test_incomplete_debut_evidence_does_not_invent_trainee_only_year(self):
        person=self.candidate();self.start(person,'ador',7,kind='draft_trainee',role='trainee',reason='trainee',annual=30000000)
        with closing(self.db.connect()) as c,c:c.execute('UPDATE market_careers SET debut_season=1 WHERE person_id=?',(person,))
        before=self.dump();r=self.team_rows(person)[0]
        self.assertEqual(r['season_status'],'unknown');self.assertIsNone(r['appearances']);self.assertEqual(before,self.dump())
    def test_midseason_debut_counts_only_saved_matches_and_filters_future(self):
        person=self.candidate();self.start(person,'ador',7,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        self.day(91);self.service.market.release('ador',self.person(),'immediate',request_id='debut-room')
        self.start(person,'ador',91,kind='pro',role='second_team',reason='debut');self.add_match(person)
        self.day(99);self.assertEqual(self.data(person)['matches'],());self.assertEqual(self.team_rows(person)[0]['appearances'],0)
        self.day(100);before=self.dump();r=self.team_rows(person)[0]
        self.assertIn('시즌 중 데뷔',r['status_text']);self.assertEqual((r['appearances'],r['attempts'],r['successes'],r['rate']),(1,60,30,.5))
        d=self.data(person);self.assertEqual(d['statistics']['appearances'],{'regular':1});self.assertEqual(before,self.dump())
    def test_contract_events_payments_and_reads_preserve_database(self):
        person=self.person();self.start(person,'ador',203,reason='renew',annual=41000000)
        self.start(person,'ador',413,reason='renew',annual=45000000);self.payments(person)
        before=self.dump();d=self.data(person);career=d['career']
        self.assertEqual(len([e for e in career['events'] if e['title']=='재계약']),2)
        self.assertFalse(any(e['title'] in ('renew','founding_auto_contract') for e in career['events']))
        raw=self.rows('SELECT SUM(base_krw),SUM(paid_krw),SUM(due_krw-paid_krw) FROM finance_payroll WHERE person_id=?',(person,))[0]
        self.assertEqual(tuple(sum(g[k] for g in career['salary_payments']) for k in ('base','paid','unpaid')),raw)
        self.assertEqual(len(career['salary_payments']),3);self.assertEqual(sum(len(g['rows']) for g in career['salary_payments']),18)
        self.assertEqual(before,self.dump())
    def test_pay_lookup_reuses_contract_index_and_public_check_is_person_scoped(self):
        from unittest.mock import patch
        person=self.person();before=self.dump()
        with closing(self.db.connect()) as c:
            plan=[r[3] for r in c.execute('EXPLAIN QUERY PLAN SELECT * FROM finance_payroll WHERE contract_id IN (SELECT id FROM finance_contracts WHERE person_id=?) AND person_id=?',(person,person))]
        self.assertTrue(any('SEARCH finance_payroll' in step for step in plan),plan)
        with patch.object(self.service.profiles,'public_ids',side_effect=AssertionError('Do not load world public IDs')):
            self.data(person);self.team_rows(person)
        self.assertEqual(before,self.dump())
    def test_fa_transfer_and_unknown_older_debut(self):
        person=self.person();self.start(person,'jyp',91);self.start(person,'ador',415)
        before=self.dump();rows=self.team_rows(person)
        self.assertNotIn((2,'ador'),{(r['season'],r['agency_id']) for r in rows if r['season']!=1})
        self.assertEqual(self.data(person)['biography']['first_agency'],'ADOR');self.assertEqual(before,self.dump())
        unknown=self.candidate()
        with closing(self.db.connect()) as c,c:c.execute('UPDATE market_careers SET debut_season=1 WHERE person_id=?',(unknown,))
        self.start(unknown,'jyp',415);self.assertIsNone(self.data(unknown)['biography']['first_day'])
    def test_expired_professional_does_not_show_historical_salary_as_current(self):
        person=self.person();self.day(209)
        with closing(self.db.connect()) as c,c:process_market(c,209,run_ai=False)
        d=self.data(person);self.assertIsNone(d['contract']['salary']);self.assertIn(d['contract']['status'],('계약 만료','미계약'));self.assertTrue(d['career']['events'])
    def test_ring_keeps_championship_agency_after_transfer(self):
        person=self.person();self.day(202)
        with closing(self.db.connect()) as c,c:
            c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,champion_id) VALUES (1,'completed','{}','[]','ador')")
            c.execute("INSERT INTO final_contests(id,season,kind,round_number,game_number,absolute_day,agencies_json,content_json,required,status,events_json,result_json) VALUES ('career-final',1,'post',3,1,202,'[\"ador\",\"jyp\"]','{}',1,'completed','[]','{\"order\":[\"ador\",\"jyp\"],\"players\":[]}')")
            c.execute("INSERT INTO championship_ring_awards(season,agency_id,confirmed_day,status,recipient_count,match_id) VALUES (1,'ador',202,'awarded',1,'career-final')")
            c.execute('INSERT INTO championship_rings VALUES (?,1)',(person,))
        self.start(person,'jyp',224);before=self.dump();d=self.data(person)
        champion=[r for r in d['career']['milestones'] if '우승 반지' in r['title']]
        self.assertEqual([(r['season'],r['agency']) for r in champion],[(1,'ADOR')]);self.assertEqual(before,self.dump())
    def test_windows_structured_contracts_folded_pay_and_trainee_statistics(self):
        if os.environ.get('IDOL_CAREER_UI_TEST')!='1':
            result=subprocess.run([sys.executable,'-m','unittest',self.id(),'-q'],env={**os.environ,'IDOL_CAREER_UI_TEST':'1','QT_QPA_PLATFORM':'windows'},capture_output=True,text=True,errors='replace',timeout=90)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr);return
        from shiboken6 import isValid
        from PySide6.QtWidgets import QApplication
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        from idol_manager.ui.profile_dialog import ProfileDialog
        from idol_manager.ui.thumbnails import ThumbnailCache
        from idol_manager.ui.theme import STYLE
        app=QApplication.instance() or QApplication([]);app.setStyleSheet(STYLE);self.assertEqual(app.platformName(),'windows')
        person=self.person();self.start(person,'ador',630,reason='renew',annual=46500000);self.payments(person);before=self.dump()
        photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'cache',database=self.db);self.addCleanup(photos.close)
        dialog=ProfileDialog(self.service,photos,[person]);self.addCleanup(lambda:dialog.close() if isValid(dialog) else None);dialog.resize(1400,950);dialog.show();QTest.qWait(100)
        panel=dialog.panels[0];index=next(i for i in range(panel.tabs.count()) if panel.tabs.tabText(i)=='계약·경력');panel.tabs.setCurrentIndex(index);app.processEvents();view=panel.career_view
        self.assertEqual(view.summary.rowCount(),8);self.assertEqual(view.payroll.topLevelItemCount(),3)
        self.assertTrue(all(not view.payroll.topLevelItem(i).isExpanded() for i in range(3)))
        view.payroll.topLevelItem(0).setExpanded(True);self.assertEqual(view.payroll.topLevelItem(0).childCount(),6)
        self.assertIn('원',view.payroll.topLevelItem(0).child(0).text(3))
        QTest.mouseClick(view.more,Qt.MouseButton.LeftButton);self.assertTrue(view.details.isHidden());QTest.mouseClick(view.more,Qt.MouseButton.LeftButton);self.assertFalse(view.details.isHidden())
        output=Path(__file__).resolve().parents[1]/'reports/profile_career';output.mkdir(exist_ok=True);dialog.grab().save(str(output/'contracts_windows.png'));photo_position=panel.photo.pos();view.verticalScrollBar().setValue(view.verticalScrollBar().maximum());app.processEvents();self.assertEqual(panel.photo.pos(),photo_position);dialog.grab().save(str(output/'payments_windows.png'))
        dialog.close();trainee=self.candidate();self.start(trainee,'ador',7,kind='free_trainee',role='trainee',reason='trainee',annual=0);before=self.dump()
        other=ProfileDialog(self.service,photos,[trainee]);self.addCleanup(lambda:other.close() if isValid(other) else None);other.resize(1400,950);other.show();app.processEvents();p=other.panels[0];p.tabs.setCurrentIndex(3);app.processEvents()
        self.assertNotIn('신분·경기 상태',[p.season_history_table.horizontalHeaderItem(i).text() for i in range(p.season_history_table.columnCount())]);self.assertIn('경기 기록 해당 없음',p.match_summary.text());self.assertEqual(p.season_history_table.item(0,2).text(),'—');self.assertEqual(p.skill_total_table.item(0,1).text(),'—')
        other.grab().save(str(output/'trainee_records_windows.png'));self.assertEqual(before,self.dump())

if __name__=='__main__':unittest.main()
