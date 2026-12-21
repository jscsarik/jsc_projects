"""Profile entry/contract facts, exclusively on disposable cloned databases."""
import os
os.environ['QT_QPA_PLATFORM']='windows'
from contextlib import closing
from pathlib import Path
import unittest,time,json,hashlib,statistics
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from tests import test_season30 as fixture
from idol_manager.market_service import _new_contract,_move,process_market
from idol_manager.profile_biography import biography

OUT=Path(__file__).resolve().parents[1]/'reports/profile_overview_20261128'

class BiographyTests(unittest.TestCase):
    setUpClass=classmethod(fixture.Season30Tests.setUpClass.__func__)
    setUp=fixture.Season30Tests.setUp;day=fixture.Season30Tests.day;rows=fixture.Season30Tests.rows;prepare=fixture.Season30Tests.prepare
    def person(self):return self.rows("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='second_team' LIMIT 1")[0][0]
    def data(self,person):return self.service.profiles.get(person)
    def dump(self):
        with closing(self.db.connect()) as c:return list(c.iterdump())
    def start(self,person,agency,day,*,kind='pro',role='second_team',reason='fa',annual=37000000,duration=1):
        self.day(day)
        with closing(self.db.connect()) as c,c:process_market(c,day,run_ai=False)
        if role=='second_team' and self.rows('SELECT agency_id FROM roster_memberships WHERE person_id=?',(person,))[0][0]!=agency and self.rows("SELECT COUNT(*) FROM roster_memberships WHERE agency_id=? AND career_status IN ('first_team','second_team','pro_pending')",(agency,))[0][0]>=16:
            spare=self.rows("SELECT person_id FROM roster_memberships WHERE agency_id=? AND career_status='second_team' LIMIT 1",(agency,))[0][0]
            self.service.market.release(agency,spare,'immediate',request_id=f'room:{person}:{day}:{agency}')
        with closing(self.db.connect()) as c,c:
            contract=_new_contract(c,person,agency,annual,duration,kind,finite_trainee=kind!='pro')
            _move(c,person,agency,role,reason,contract)
        return contract
    def candidate(self):return self.rows("SELECT person_id FROM roster_memberships WHERE agency_id IS NULL AND career_status='unassigned' LIMIT 1")[0][0]
    def test_founding_actual_contract_day_round_and_salary_shared_with_details(self):
        person=self.person();before=self.dump();d=self.data(person);entry=d['biography'];rows=dict(entry['rows'])
        self.assertEqual(entry['first_day'],1);self.assertIn('창단 드래프트',entry['route']);self.assertIn('라운드',entry['route']);self.assertIn('순위',entry['route'])
        self.assertEqual(rows['최초 소속'],'ADOR');self.assertEqual(rows['연봉'],f'{d["contract"]["salary"]//10000:,}만원')
        for removed in ('계약 기획사','계약 시작','계약 만료','계약금'):self.assertNotIn(removed,rows)
        self.assertEqual(len(rows),8);self.assertEqual(before,self.dump())
    def test_annual_draft_pro_contract_uses_signing_day_not_next_applicable_season(self):
        self.prepare();self.day(204);api=self.service.annual_draft
        self.service.market.release('ador',self.person(),'immediate',request_id='room')
        self.service.market.seed_factory=lambda:1
        api.start();chosen=None
        while api.state()['turn']:
            state=api.state();turn=state['turn'];pro=turn['agency_id']=='ador' and chosen is None
            p=next(p for p in state['candidates'] if p['age']>=17) if pro else next(p for p in state['candidates'] if p['age']<17)
            api.pick(turn['agency_id'],p['id'],expected_pick=turn['pick_number'],registration='pro' if pro else 'trainee')
            if pro:
                chosen=p['id'];n=api.state()['negotiation']
                self.assertTrue(api.offer(turn['agency_id'],n['draft_salary']*11//10//10000*10000,1,expected_pick=turn['pick_number'],request_id='annual-pro')['accepted'])
        d=self.data(chosen);self.assertEqual(d['biography']['first_day'],204)
        self.assertIn('시즌 2',dict(d['biography']['rows'])['프로 입단']);self.assertIn('연간 드래프트',d['biography']['route']);self.assertEqual(d['contract']['start_season'],2)
    def test_paid_trainee_debut_is_not_original_trainee_contract(self):
        person=self.candidate();self.start(person,'ador',7,kind='draft_trainee',role='trainee',reason='trainee',duration=2)
        with closing(self.db.connect()) as c,c:
            c.execute('INSERT INTO paid_draft_contracts VALUES (?,1,1)',(self.rows('SELECT id FROM finance_contracts WHERE person_id=?',(person,))[0][0],));c.execute('UPDATE idols SET age=18 WHERE person_id=?',(person,))
        self.day(91);self.service.market.release('ador',self.person(),'immediate',request_id='room')
        self.day(210);self.service.market.promote_contracted_trainee('ador',person)
        d=self.data(person);self.assertEqual(d['biography']['first_day'],210);self.assertEqual(d['biography']['route'],'연습생에서 프로 데뷔');self.assertEqual(d['contract']['start'],7)
    def test_fa_transfer_preserves_first_entry_and_season_two_offseason_signing(self):
        person=self.person();self.start(person,'jyp',91);self.start(person,'ador',415)
        d=self.data(person);self.assertEqual(d['biography']['first_day'],1);self.assertEqual(d['biography']['first_agency'],'ADOR');self.assertEqual(d['contract']['start'],415);self.assertEqual(d['contract']['start_season'],3)
        self.assertEqual(self.db.date_at(d['contract']['start']).season,2)
    def test_first_fa_entry_without_draft_is_distinct(self):
        person=self.candidate();self.start(person,'jyp',415)
        d=self.data(person);self.assertEqual(d['biography']['first_day'],415);self.assertEqual(d['biography']['route'],'FA 계약');self.assertEqual(d['biography']['first_agency'],'JYP entertainment')
    def test_expired_contract_does_not_show_previous_salary_as_current(self):
        person=self.person()
        with closing(self.db.connect()) as c,c:c.execute('UPDATE idols SET age=20 WHERE person_id=?',(person,));c.execute('UPDATE finance_contracts SET end_day=208 WHERE person_id=?',(person,))
        self.day(208)
        with closing(self.db.connect()) as c,c:process_market(c,208,run_ai=False)
        d=self.data(person);self.assertEqual(d['biography']['status'],'계약 만료');self.assertIsNone(d['contract']['salary']);self.assertEqual(d['biography']['first_day'],1)
    def test_undebuted_trainee_has_no_invented_professional_entry(self):
        person=self.candidate();self.start(person,'ador',7,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        d=self.data(person);self.assertIsNone(d['biography']['first_day']);self.assertEqual(dict(d['biography']['rows'])['프로 입단'],'미데뷔');self.assertEqual(d['contract']['salary'],0)
        self.assertEqual(dict(d['biography']['rows'])['최초 소속'],'ADOR');self.assertEqual(d['biography']['route'],'연습생 자유계약')
    def test_trainee_transfer_retains_first_agency_and_trainee_route(self):
        person=self.candidate();self.start(person,'ador',7,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        self.start(person,'jyp',91,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        before=self.dump();d=self.data(person);rows=dict(d['biography']['rows'])
        self.assertEqual(rows['최초 소속'],'ADOR');self.assertEqual(rows['현재 소속'],'JYP entertainment');self.assertEqual(rows['입단 경로'],'연습생 자유계약');self.assertEqual(rows['프로 입단'],'미데뷔');self.assertEqual(before,self.dump())
    def test_annual_draft_trainee_shows_actual_round_and_first_agency(self):
        self.prepare();fixture.Season30Tests.complete_picks(self);self.day(205);self.service.market.seed_factory=lambda:1
        person=self.rows("SELECT person_id FROM annual_turns WHERE agency_id='ador' AND status='signed' ORDER BY pick_number LIMIT 1")[0][0]
        p=self.service.annual_draft.person(person)
        d=self.data(p['id']);rows=dict(d['biography']['rows'])
        self.assertEqual(rows['프로 입단'],'미데뷔');self.assertEqual(rows['최초 소속'],'ADOR');self.assertIn('연간 드래프트',rows['입단 경로']);self.assertIn('라운드',rows['입단 경로']);self.assertIn('연습생 입단',rows['입단 경로'])
    def test_incomplete_legacy_accounting_seed_does_not_invent_entry(self):
        person=self.person()
        with closing(self.db.connect()) as c,c:
            c.execute('DELETE FROM market_history WHERE person_id=?',(person,));c.execute("UPDATE finance_contracts SET source='master_first_pro_30m_forward_only' WHERE person_id=?",(person,))
        d=self.data(person);self.assertIsNone(d['biography']['first_day']);self.assertIn('확인 불가',dict(d['biography']['rows'])['프로 입단']);self.assertEqual(d['biography']['route'],'확인 불가')
    def test_salary_display_preserves_won_precision_in_consistent_manwon_units(self):
        person=self.candidate();self.start(person,'ador',7,kind='draft_trainee',role='trainee',reason='trainee',annual=37000001)
        d=self.data(person);self.assertEqual(dict(d['biography']['rows'])['연봉'],'3,700.0001만원');self.assertEqual(d['contract']['salary'],37000001)
    def test_unpublished_candidate_and_person_scoped_queries_are_read_only(self):
        person=self.candidate();before=self.dump()
        with patch.object(self.service.profiles,'public_ids',side_effect=AssertionError('world-wide query')):
            d=self.data(person);self.assertFalse(d['exact'])
        self.assertIn('미공개',d['biography']['rows'][0][1]);self.assertEqual(before,self.dump())
        with self.service.profiles.read() as c:
            c.execute('PRAGMA query_only=ON')
            identity=dict(c.execute('SELECT p.id,r.agency_id,r.career_status,a.name agency_name FROM people p JOIN roster_memberships r ON r.person_id=p.id LEFT JOIN agencies a ON a.id=r.agency_id WHERE p.id=?',(self.person(),)).fetchone())
            statements=[];c.set_trace_callback(statements.append)
            biography(c,self.person(),identity,self.db.date_at(7),None,[])
        self.assertEqual(sum('FROM finance_contracts' in sql for sql in statements),1)
    def test_missing_earlier_contract_does_not_turn_later_fa_into_first_entry(self):
        person=self.candidate()
        with closing(self.db.connect()) as c,c:c.execute('UPDATE market_careers SET debut_season=1 WHERE person_id=?',(person,))
        self.start(person,'jyp',415)
        d=self.data(person);self.assertIsNone(d['biography']['first_day']);self.assertIn('확인 불가',dict(d['biography']['rows'])['프로 입단'])
    def test_windows_overview_and_contract_tab_refresh_preserve_database(self):
        from idol_manager.ui.profile_dialog import ProfileDialog
        from idol_manager.ui.thumbnails import ThumbnailCache
        app=QApplication.instance() or QApplication([]);self.assertEqual(app.platformName(),'windows')
        from idol_manager.ui.theme import STYLE
        previous_style=app.styleSheet();self.addCleanup(app.setStyleSheet,previous_style);app.setStyleSheet(STYLE)
        person=self.person();photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'cache',database=self.db)
        dialog=ProfileDialog(self.service,photos,[person]);self.addCleanup(dialog.close);self.addCleanup(photos.close);dialog.resize(1200,940);dialog.show();QTest.qWait(120);panel=dialog.panels[0];before=self.dump()
        self.assertTrue(panel.biography_widget.isVisible());self.assertEqual(panel.biography_cells[0][0].text(),'프로 입단')
        self.assertEqual(len(panel.biography_cells),8);self.assertEqual(panel.biography_cells[3][0].text(),'현재 소속')
        for removed in ('계약 기획사','계약 시작','계약 만료','계약금'):self.assertNotIn(removed,[pair[0].text() for pair in panel.biography_cells])
        self.assertEqual(panel.header_captions['entry'].text(),'최초 지명');self.assertIn('시즌 1 · ADOR',panel.header_values['entry'].text());self.assertIn('라운드',panel.header_values['entry'].text());self.assertIn('순위',panel.header_values['entry'].text())
        self.assertEqual(panel.header_values['salary'].text(),dict(panel.data['biography']['rows'])['연봉']);self.assertIn('1시즌',panel.header_values['term'].text());self.assertIn('통산',panel.header_values['awards'].text())
        self.assertGreater(panel.biography_cells[0][1].width(),300)
        OUT.mkdir(exist_ok=True);dialog.grab().save(str(OUT/'overview_windows.png'))
        idx=next(i for i in range(panel.tabs.count()) if panel.tabs.tabText(i)=='계약·경력')
        QTest.mouseClick(panel.tabs.tabBar(),Qt.MouseButton.LeftButton,pos=panel.tabs.tabBar().tabRect(idx).center());QTest.qWait(30)
        self.assertTrue(panel.career_view.summary.isVisible());panel.tabs.setCurrentIndex(0);panel.reload();self.assertEqual(before,self.dump())
        dialog.resize(720,650);QTest.qWait(50);dialog.grab().save(str(OUT/'overview_small_windows.png'));dialog.close();photos.close()
    def test_windows_trainee_header_uses_recruitment_and_initial_agency(self):
        from idol_manager.ui.profile_dialog import ProfileDialog
        from idol_manager.ui.thumbnails import ThumbnailCache
        from idol_manager.ui.theme import STYLE
        person=self.candidate();self.start(person,'ador',7,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        self.start(person,'jyp',91,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        app=QApplication.instance() or QApplication([]);old=app.styleSheet();self.addCleanup(app.setStyleSheet,old);app.setStyleSheet(STYLE)
        photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'cache-trainee',database=self.db);self.addCleanup(photos.close)
        dialog=ProfileDialog(self.service,photos,[person]);self.addCleanup(dialog.close);dialog.resize(1200,980);dialog.show();QTest.qWait(80);panel=dialog.panels[0]
        self.assertEqual(panel.header_captions['entry'].text(),'입단 경로');self.assertEqual(panel.header_values['entry'].text(),'연습생 자유계약 · ADOR');self.assertEqual(panel.biography_cells[2][1].text(),'ADOR')
        self.assertIn('연습생',panel.identity.text());self.assertEqual(panel.header_values['salary'].text(),'0만원')
        OUT.mkdir(exist_ok=True);dialog.grab().save(str(OUT/'trainee_header_windows.png'));dialog.close()
    def test_profile_performance_and_repeated_open_read_only(self):
        person=self.person();before=self.dump();times=[]
        for _ in range(30):
            start=time.perf_counter();self.data(person);times.append((time.perf_counter()-start)*1000)
        self.assertEqual(before,self.dump());self.assertLess(sum(times),5000)
        OUT.mkdir(exist_ok=True);(OUT/'performance.json').write_text(json.dumps(dict(reads=30,median_ms=statistics.median(times),max_ms=max(times),total_ms=sum(times)),indent=2),encoding='utf8')

if __name__=='__main__':unittest.main()
