"""Draft-only contract changes, using copied disposable DB30 fixtures."""
import os
os.environ['QT_QPA_PLATFORM']='windows'
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import json,random,unittest,hashlib,tempfile
from idol_manager.market_service import MarketError,MarketService,internal_market_salary
from idol_manager.market_rules import market_salary,raised_offer,draft_raised_offer
from idol_manager.migrations import SCHEMA_VERSION
from tests import test_founding_recruitment as founding_fixture
from tests import test_annual_draft as annual_fixture
OUT=Path(__file__).resolve().parents[1]/'reports/draft_contracts_20261127'

class FoundingContractRules(unittest.TestCase):
    protocol=2
    setUpClass=classmethod(founding_fixture.FoundingTests.setUpClass.__func__)
    setUp=founding_fixture.FoundingTests.setUp
    rows=founding_fixture.FoundingTests.rows;dump=founding_fixture.FoundingTests.dump
    def tuesday(self):self.calendar.advance_day(expected_absolute_day=self.calendar.state().date.absolute_day)
    def test_all30_sign_at_exact_salary_and_fixed130_unchanged(self):
        self.tuesday();protected=self.rows('SELECT * FROM finance_contracts ORDER BY id');skills=self.rows('SELECT * FROM abilities ORDER BY person_id,skill');picks=self.rows('SELECT * FROM draft_picks ORDER BY pick_number');funds=self.rows('SELECT id,funds_krw FROM agencies ORDER BY id')
        self.market.seed_factory=lambda: (_ for _ in ()).throw(AssertionError('founding must not draw acceptance RNG'))
        for i,n in enumerate(self.market.negotiations('ador')):
            if n['status']!='open':continue
            salary=n['fixed_annual'];result=self.market.offer(n['id'],salary,2 if i%2 else 1,request_id='auto:'+n['id'])
            self.assertEqual(result['probability'],1);self.assertTrue(result['accepted']);self.assertEqual(result,self.market.offer(n['id'],salary,result['duration'],request_id=result['id']))
        self.assertEqual(self.rows("SELECT COUNT(*),SUM(status='signed') FROM founding_contracts"),[(30,30)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM market_offers WHERE accepted=0"),[(0,)])
        with closing(self.db.connect()) as c:
            for n in c.execute("SELECT * FROM market_negotiations WHERE purpose='founding'"):
                row=c.execute('SELECT * FROM market_offers WHERE negotiation_id=?',(n['id'],)).fetchone();self.assertEqual(row['annual'],internal_market_salary(c,n['person_id']));self.assertEqual(row['probability'],1)
            for row in protected:self.assertEqual(tuple(c.execute('SELECT * FROM finance_contracts WHERE id=?',(row[0],)).fetchone()),row)
        self.assertEqual(self.rows('SELECT COUNT(*) FROM finance_contracts x JOIN draft_picks p ON p.person_id=x.person_id JOIN draft_turns t USING(pick_number) WHERE t.round_number>3 AND x.annual_krw=30000000'),[(130,)])
        self.assertEqual(skills,self.rows('SELECT * FROM abilities ORDER BY person_id,skill'));self.assertEqual(picks,self.rows('SELECT * FROM draft_picks ORDER BY pick_number'));self.assertEqual(funds,self.rows('SELECT id,funds_krw FROM agencies ORDER BY id'))
        before=self.dump();MarketService(self.db).negotiations();self.assertEqual(before,self.dump())
        self.assertEqual(self.rows('PRAGMA user_version'),[(SCHEMA_VERSION,)]);self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)]);self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_salary_and_abandon_bypass_blocked_without_any_write(self):
        self.tuesday();n=next(n for n in self.market.negotiations('ador') if n['status']=='open');salary=n['fixed_annual'];before=self.dump()
        for amount in (10000,salary-10000,salary+10000):
            with self.assertRaisesRegex(MarketError,f'{salary//10000:,}'):self.market.offer(n['id'],amount,1,request_id='bad:'+str(amount))
        with self.assertRaises(MarketError):self.market.abandon(n['id'],'ador')
        self.assertEqual(before,self.dump())
    def test_old_rejected_open_session_now_signs_without_rewriting_prior(self):
        self.tuesday();n=next(n for n in self.market.negotiations('ador') if n['status']=='open')
        with closing(self.db.connect()) as c,c:c.execute('INSERT INTO market_offers VALUES (?,?,1,?,1,.8,\'2\',.99,0,1)',('old-rejection',n['id'],n['fixed_annual']+10000000))
        old=self.rows('SELECT * FROM market_offers WHERE id=?',('old-rejection',));result=self.market.offer(n['id'],n['fixed_annual'],2,request_id='new-auto');self.assertTrue(result['accepted']);self.assertEqual(old,self.rows('SELECT * FROM market_offers WHERE id=?',('old-rejection',)))
    def test_windows_market_auto_contract_button(self):
        self.tuesday()
        from PySide6.QtWidgets import QApplication,QMessageBox
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        from idol_manager.service import GameService
        from idol_manager.config import ROOT
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        app=QApplication.instance() or QApplication([]);self.assertEqual(app.platformName(),'windows');svc=GameService(ROOT,self.path);photos=ThumbnailCache(svc.image_root,Path(self.folder.name)/'cache',database=svc.database);w=MarketPage(svc,photos);self.addCleanup(w.close);self.addCleanup(photos.close)
        w.resize(1500,950);w.show();app.processEvents();w.tabs.setCurrentIndex(1)
        n=next(n for n in self.market.negotiations('ador') if n['status']=='open')
        for row in range(w.negotiation_table.rowCount()):
            if w.negotiation_table.item(row,0).text()==n['id']:w.negotiation_table.setCurrentCell(row,0);break
        w.select_negotiation();app.processEvents();self.assertEqual(w.offer_amount.minimum(),n['fixed_annual']//10000);self.assertEqual(w.offer_amount.minimum(),w.offer_amount.maximum());self.assertTrue(w.offer_amount.isReadOnly());self.assertFalse(w.abandon_button.isEnabled());self.assertIn('100%',w.chance.text());w.offer_duration.setValue(2)
        OUT.mkdir(exist_ok=True);w.grab().save(str(OUT/'founding_before.png'))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
            QTest.mouseClick(w.offer_button,Qt.MouseButton.LeftButton);warning.assert_not_called()
        app.processEvents();self.assertEqual(self.rows('SELECT status FROM market_negotiations WHERE id=?',(n['id'],)),[('accepted',)]);self.assertEqual(self.rows('SELECT duration FROM market_offers WHERE negotiation_id=?',(n['id'],)),[(2,)]);w.grab().save(str(OUT/'founding_after.png'))

class AnnualContractRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        from idol_manager.service import GameService
        from tests.game_fixtures import complete_initial_setup
        cls.app=QApplication.instance() or QApplication([]);cls.folder=tempfile.TemporaryDirectory(prefix='draft_contract_base_');cls.addClassCleanup(cls.folder.cleanup);cls.root=Path(cls.folder.name);cls.base=cls.root/'base.sqlite3'
        svc=GameService(cls.root,cls.base);svc.new_game(seed=923);complete_initial_setup(svc.database);cls.ranks=[a.id for a in svc.agencies()]
        with closing(svc.database.connect()) as c,c:
            c.execute("UPDATE season_calendar SET legacy_seasons=1000000,policy='legacy_contract_test' WHERE id=1")
            c.execute('DELETE FROM preparation_calendar')
            c.execute('UPDATE game_clock SET absolute_day=203');c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json,champion_id) VALUES (1,'completed','{}','[]',?,?)",(json.dumps(cls.ranks),cls.ranks[-1]))
        svc.annual_draft.rescan()
    setUp=annual_fixture.AnnualTests.setUp
    rows=annual_fixture.AnnualTests.rows;dump=annual_fixture.AnnualTests.dump;day=annual_fixture.AnnualTests.day;free=annual_fixture.AnnualTests.free
    def negotiating(self,player_first=False,registration='pro'):
        self.day(210)
        if player_first:
            player=self.service.draft_session.player_agency();order=[a for a in self.ranks if a!=player]+[player]
            with closing(self.db.connect()) as c,c:c.execute('UPDATE season_finals SET final_order_json=?',(json.dumps(order),))
        self.api.start();s=self.api.state();t=s['turn'];self.free(t['agency_id']);p=next(p for p in s['candidates'] if p['age']>=17);self.api.pick(t['agency_id'],p['id'],expected_pick=1,registration=registration);return t,p
    def test_ceil_latest_rejection_and_minimum_api_message(self):
        t,p=self.negotiating();agency=t['agency_id'];self.service.market.seed_factory=lambda:2
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=.999
            self.assertFalse(self.api.offer(agency,30010000,1,expected_pick=1,request_id='reject1')['accepted'])
            self.assertEqual(self.api.state()['negotiation']['minimum_annual'],31520000)
            before=self.dump()
            with self.assertRaisesRegex(MarketError,'3,152'):self.api.offer(agency,31510000,1,expected_pick=1,request_id='too-low')
            self.assertEqual(before,self.dump());self.assertFalse(self.api.offer(agency,31520000,1,expected_pick=1,request_id='reject2')['accepted'])
            self.assertEqual(self.api.state()['negotiation']['minimum_annual'],33100000)
            with self.assertRaisesRegex(MarketError,'3,310'):self.api.offer(agency,33090000,1,expected_pick=1,request_id='too-low-again')
        result=self.api.offer(agency,66000000,2,expected_pick=1,request_id='accept');self.assertTrue(result['accepted']);self.assertEqual(self.api.state()['turns'][0]['status'],'signed')
        self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)]);self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_windows_annual_minimum_and_ui_ceiling(self):
        t,p=self.negotiating(player_first=True);agency=t['agency_id']
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=.999;self.api.offer(agency,30010000,1,expected_pick=1,request_id='ui-reject')
        from PySide6.QtWidgets import QApplication,QMessageBox
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        from idol_manager.ui.annual_page import AnnualDraftPage
        app=QApplication.instance() or QApplication([]);self.assertEqual(app.platformName(),'windows');w=AnnualDraftPage(self.service);w.auto.setChecked(False);self.addCleanup(w.close);self.addCleanup(w.shutdown);w.resize(1500,950);w.show();app.processEvents()
        self.assertEqual(w.annual.minimum(),3152);w.annual.setValue(3151);self.assertEqual(w.annual.value(),3152);self.assertIn('3,152',w.contract_notice.text());OUT.mkdir(exist_ok=True);w.grab().save(str(OUT/'annual_minimum.png'))
        # Existing UI ceiling is presentation-only: do not invent an API cap.
        with closing(self.db.connect()) as c,c:c.execute("UPDATE market_offers SET annual=10000000000 WHERE id='ui-reject'")
        w.reload();self.assertFalse(w.offer_button.isEnabled());self.assertIn('초과',w.contract_notice.text());w.grab().save(str(OUT/'annual_over_limit.png'))
        with closing(self.db.connect()) as c,c:c.execute("UPDATE market_offers SET annual=30010000 WHERE id='ui-reject'")
        w.reload();w.annual.setValue(6600);w.duration.setValue(2)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'warning') as warning:
            QTest.mouseClick(w.offer_button,Qt.MouseButton.LeftButton);warning.assert_not_called()
        app.processEvents();self.assertEqual(self.api.state()['turns'][0]['status'],'signed');w.grab().save(str(OUT/'annual_signed.png'))
    def test_minor_automatic_age_terms_unchanged(self):
        self.day(210);self.api.start();s=self.api.state();t=s['turn'];p=next(p for p in s['candidates'] if 14<=p['age']<=16)
        self.api.pick(t['agency_id'],p['id'],expected_pick=1)
        self.assertEqual(self.api.state()['turns'][0]['status'],'signed')
        self.assertEqual(self.rows('SELECT annual_krw,kind FROM finance_contracts WHERE person_id=?',(p['id'],)),[(30000000,'draft_trainee')])
        self.assertEqual(self.rows('SELECT COUNT(*) FROM market_negotiations WHERE person_id=?',(p['id'],)),[(0,)])
    def trainee_contract(self,duration):
        self.day(210);self.api.start();s=self.api.state();t=s['turn'];p=next(p for p in s['candidates'] if 17<=p['age']<26 and p['debut_season'] is None)
        self.api.pick(t['agency_id'],p['id'],expected_pick=1,registration='trainee')
        n=self.api.state()['negotiation'];self.assertEqual(n['fixed_annual'],30000000)
        self.assertEqual(next(x for x in self.service.market.negotiations(t['agency_id']) if x['id']==n['id'])['fixed_annual'],30000000)
        before=self.dump()
        for salary in (29990000,34000000):
            with self.assertRaisesRegex(MarketError,'3,000'):self.api.offer(t['agency_id'],salary,duration,expected_pick=1,request_id=str(salary))
        self.assertEqual(before,self.dump())
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=0
            result=self.api.offer(t['agency_id'],30000000,duration,expected_pick=1,request_id='trainee-fixed')
        self.assertTrue(result['accepted']);self.assertEqual(result['duration'],duration);self.assertGreaterEqual(result['probability'],.75);self.assertLessEqual(result['probability'],.95)
        self.assertEqual(self.rows('SELECT annual_krw,kind FROM finance_contracts WHERE person_id=?',(p['id'],)),[(30000000,'draft_trainee')])
        self.assertEqual(self.rows('SELECT career_status FROM roster_memberships WHERE person_id=?',(p['id'],)),[('trainee',)])
        saved=self.dump();MarketService(self.db).negotiations();self.assertEqual(saved,self.dump())
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_trainee_one_season_fixed_with_ability_chance(self):self.trainee_contract(1)
    def test_trainee_two_seasons_same_fixed_salary(self):self.trainee_contract(2)
    def test_old_trainee_rejection_preserved_and_new_offer_fixed(self):
        t,p=self.negotiating(registration='trainee');n=self.api.state()['negotiation']
        with closing(self.db.connect()) as c,c:c.execute("INSERT INTO market_offers VALUES (?,?,1,70000000,2,.5,'2',.99,0,210)",('old-trainee-rejection',n['id']))
        old=self.rows("SELECT * FROM market_offers WHERE id='old-trainee-rejection'")
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=0
            result=self.api.offer(t['agency_id'],30000000,2,expected_pick=1,request_id='after-old-rejection')
        self.assertTrue(result['accepted'])
        self.assertEqual(old,self.rows("SELECT * FROM market_offers WHERE id='old-trainee-rejection'"))
        before=self.dump();MarketService(self.db).negotiations();self.assertEqual(before,self.dump())
    def test_windows_trainee_fixed_salary_and_duration(self):
        # Native Qt thumbnail workers and widgets from other suites can outlive
        # their fixtures. Run this two-window interaction in a fresh process.
        if os.environ.get('IDOL_DRAFT_TRAINEE_UI_TEST')!='1':
            import subprocess,sys
            result=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'tools/release_regression_check.py'),'--child',self.id()],env={**os.environ,'IDOL_DRAFT_TRAINEE_UI_TEST':'1'},capture_output=True,text=True,errors='replace',timeout=90)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr);return
        t,p=self.negotiating(player_first=True,registration='trainee')
        from PySide6.QtWidgets import QApplication,QMessageBox
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        from idol_manager.ui.annual_page import AnnualDraftPage
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        app=QApplication.instance() or QApplication([]);self.assertEqual(app.platformName(),'windows')
        w=AnnualDraftPage(self.service);w.auto.setChecked(False);self.addCleanup(w.close);self.addCleanup(w.shutdown);w.resize(1500,950);w.show();app.processEvents()
        self.assertEqual((w.annual.minimum(),w.annual.maximum()),(3000,3000));self.assertTrue(w.annual.isReadOnly());w.duration.setValue(2);self.assertEqual(w.annual.value(),3000);self.assertIn('수락 확률',w.contract_notice.text())
        photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'trainee_cache',database=self.db);self.addCleanup(photos.close)
        m=MarketPage(self.service,photos);self.addCleanup(m.close);m.resize(1500,950);m.show();app.processEvents()
        negotiation=self.api.state()['negotiation']['id']
        for row in range(m.negotiation_table.rowCount()):
            if m.negotiation_table.item(row,0).text()==negotiation:m.negotiation_table.setCurrentCell(row,0);break
        m.select_negotiation();m.offer_duration.setValue(2);app.processEvents()
        self.assertEqual((m.offer_amount.minimum(),m.offer_amount.maximum()),(3000,3000));self.assertTrue(m.offer_amount.isReadOnly());self.assertIn('수락',m.chance.text())
        OUT.mkdir(exist_ok=True);m.grab().save(str(OUT/'trainee_fixed_market.png'));w.grab().save(str(OUT/'trainee_fixed_annual.png'))
        with patch('idol_manager.market_service.random.Random') as rng,patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'warning') as warning:
            rng.return_value.random.return_value=0
            QTest.mouseClick(w.offer_button,Qt.MouseButton.LeftButton);warning.assert_not_called()
        self.assertEqual(self.rows('SELECT annual,duration,accepted FROM market_offers WHERE negotiation_id=?',(negotiation,)),[(30000000,2,1)])
    def test_fa_and_renewal_keep_legacy_rounding(self):
        self.day(7);person=self.free('ador');self.day(7);market=self.service.market
        fa=market.start_negotiation('ador',person,'fa')
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=.999
            self.assertFalse(market.offer(fa,30010000,1,request_id='fa1')['accepted']);self.assertFalse(market.offer(fa,31510000,1,request_id='fa2')['accepted'])
        self.day(203);owned=self.rows("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='second_team' LIMIT 1")[0][0]
        renewal=market.start_negotiation('ador',owned,'renew')
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=.999
            self.assertFalse(market.offer(renewal,30010000,1,request_id='renew1')['accepted']);self.assertFalse(market.offer(renewal,31510000,1,request_id='renew2')['accepted'])
    def test_salary_formula_and_draft_rounding_only(self):
        self.assertEqual(market_salary([100]*8,20),60000000);self.assertEqual(market_salary([60]*8,24),35000000)
        for prior,minimum in ((30000000,31500000),(40000000,42000000),(50000000,52500000),(30010000,31520000),(31520000,33100000)):
            self.assertEqual(draft_raised_offer(prior),minimum)
        self.assertEqual(raised_offer(30010000),31510000) # FA / renew unchanged.

if __name__=='__main__':unittest.main()
