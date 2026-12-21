"""Friday/Saturday upkeep FA: disposable DBs, unchanged regular/offseason windows."""
import unittest,os,subprocess,sys
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from tests import test_season30 as fixture
from idol_manager.market_service import MarketError,process_market

class MaintenanceFridayFA(unittest.TestCase):
    setUpClass=classmethod(fixture.Season30Tests.setUpClass.__func__)
    setUp=fixture.Season30Tests.setUp
    rows=fixture.Season30Tests.rows;day=fixture.Season30Tests.day
    def dump(self):
        with closing(self.db.connect()) as c:return list(c.iterdump())
    def vacancy(self,agency='ador'):
        self.day(91);leaders={r[0] for r in self.rows('SELECT person_id FROM squad_leaders WHERE agency_id=?',(agency,))}
        p=next(p for p in self.service.market.public_people(agency=agency) if p['career_status']=='second_team' and p['age']>=17 and p['id'] not in leaders)
        self.service.market.release(agency,p['id'],'immediate',request_id='room:'+agency)
        return p
    def test_only_friday_api_and_action_buttons_allow_fa(self):
        p=self.vacancy();market=self.service.market
        for day in range(91,98):
            self.day(day);reason=market.action_reason('ador','fa');self.assertEqual(not reason,day in (95,96))
            self.assertEqual(not market.action_reason('ador','bid'),day in (95,96))
            if day not in (95,96):
                before=self.dump()
                with self.assertRaisesRegex(MarketError,'금~토요일'):market.start_negotiation('ador',p['id'],'fa')
                with self.assertRaisesRegex(MarketError,'금~토요일'):market.bid('ador',p['id'],p['market'],1,request_id='bad:'+str(day))
                self.assertEqual(before,self.dump())
    def test_friday_contract_and_weekend_new_offer_blocked(self):
        p=self.vacancy();market=self.service.market;self.day(95);n=market.start_negotiation('ador',p['id'],'fa')
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=.999
            result=market.offer(n,p['market']*9//10,1,request_id='decline')
        self.assertFalse(result['accepted']);self.day(97);before=self.dump()
        with self.assertRaisesRegex(MarketError,'금~토요일'):market.offer(n,p['market']*2,1,request_id='weekend')
        self.assertEqual(before,self.dump());self.day(95)
        result=market.offer(n,p['market']*2,2,request_id='sign');self.assertTrue(result['accepted'])
        self.assertEqual(self.rows('SELECT agency_id FROM roster_memberships WHERE person_id=?',(p['id'],)),[('ador',)])
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_friday_auction_waits_two_days_then_settles_sunday(self):
        p=self.vacancy();market=self.service.market;self.day(95)
        auction=market.bid('ador',p['id'],p['market'],1,request_id='friday-bid')
        self.assertEqual(self.rows('SELECT deadline FROM market_auctions WHERE id=?',(auction,)),[(97,)])
        self.day(96)
        with market.write() as c:process_market(c,96,run_ai=False)
        self.assertEqual(self.rows('SELECT status FROM market_auctions WHERE id=?',(auction,)),[('open',)])
        self.day(97)
        with market.write() as c:process_market(c,97,run_ai=False)
        self.assertEqual(self.rows('SELECT status,winner FROM market_auctions WHERE id=?',(auction,)),[('completed','ador')])
        self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)])
    def test_saturday_update_carries_through_sunday_and_settles_monday(self):
        p=self.vacancy();market=self.service.market;self.day(95)
        auction=market.bid('ador',p['id'],p['market'],1,request_id='initial-friday')
        self.day(96);market.bid('ador',p['id'],p['market']*11//10,1,request_id='raise-saturday')
        self.assertEqual(self.rows('SELECT deadline FROM market_auctions WHERE id=?',(auction,)),[(98,)])
        self.day(97)
        with market.write() as c:process_market(c,97,run_ai=False)
        self.assertEqual(self.rows('SELECT status FROM market_auctions WHERE id=?',(auction,)),[('open',)])
        # Keep first-team and leader checks active; a pending second-team bid
        # must not force a Sunday award or block an otherwise valid roster.
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE scheduled_matches SET status='completed'")
            c.execute("UPDATE special_events SET status='completed'")
        date=self.service.calendar.advance_day(expected_absolute_day=97)
        self.assertEqual(date.absolute_day,98);self.assertTrue(date.is_regular)
        self.assertEqual(self.rows('SELECT status,winner FROM market_auctions WHERE id=?',(auction,)),[('completed','ador')])
        self.assertEqual(self.rows('SELECT agency_id FROM roster_memberships WHERE person_id=?',(p['id'],)),[('ador',)])
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_saturday_direct_contract_is_accepted(self):
        p=self.vacancy();self.day(96);market=self.service.market
        n=market.start_negotiation('ador',p['id'],'fa')
        result=market.offer(n,p['market']*2,1,request_id='saturday-direct')
        self.assertTrue(result['accepted'])
    def test_other_fa_windows_remain_unchanged(self):
        market=self.service.market
        for day,allowed in ((7,True),(8,False),(11,False),(203,False),(204,False),(205,True),(206,True)):
            self.day(day);self.assertEqual(not market.action_reason('ador','fa'),allowed,day)
    def test_friday_keeps_capacity_and_budget_checks_before_acceptance_rng(self):
        market=self.service.market;self.day(95)
        target=next(p for p in market.public_people(available=True) if p['age']>=17)
        n=market.start_negotiation('ador',target['id'],'fa')
        market.seed_factory=lambda:(_ for _ in ()).throw(AssertionError('Validation must precede RNG'))
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'정원|2군'):market.offer(n,60000000,1,request_id='full')
        self.assertEqual(before,self.dump())
        self.vacancy();self.day(95)
        with closing(self.db.connect()) as c,c:c.execute("UPDATE agencies SET funds_krw=0 WHERE id='ador'")
        before=self.dump()
        with self.assertRaises(ValueError):market.offer(n,60000000,1,request_id='no-money')
        self.assertEqual(before,self.dump())
    def test_ai_uses_same_friday_window_and_existing_vacancy_policy(self):
        from idol_manager.maintenance_ai import recruit_fa
        self.vacancy('jyp');self.day(94);before=self.dump()
        with closing(self.db.connect()) as c,c:recruit_fa(c)
        self.assertEqual(before,self.dump());self.day(95)
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=0
            with closing(self.db.connect()) as c,c:recruit_fa(c)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM market_history WHERE kind='fa' AND to_agency='jyp' AND absolute_day=95"),[(1,)])
        before=self.dump()
        with closing(self.db.connect()) as c,c:recruit_fa(c)
        self.assertEqual(before,self.dump())
    def test_windows_fa_controls_follow_friday_and_save_contract(self):
        if os.environ.get('IDOL_MAINTENANCE_FA_UI_TEST')!='1':
            result=subprocess.run([sys.executable,'-m','unittest',self.id(),'-q'],env={**os.environ,'IDOL_MAINTENANCE_FA_UI_TEST':'1','QT_QPA_PLATFORM':'windows'},capture_output=True,text=True,errors='replace',timeout=90)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr);return
        from PySide6.QtWidgets import QApplication,QMessageBox
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        p=self.vacancy();app=QApplication.instance() or QApplication([]);self.assertEqual(app.platformName(),'windows')
        photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'cache',database=self.db);self.addCleanup(photos.close)
        self.day(94);w=MarketPage(self.service,photos);self.addCleanup(w.close);w.resize(1450,950);w.show();app.processEvents()
        self.assertFalse(w.direct_button.isEnabled());self.assertFalse(w.bid_button.isEnabled())
        self.day(95);w.reload();app.processEvents();self.assertTrue(w.direct_button.isEnabled());self.assertTrue(w.bid_button.isEnabled());self.assertIn('금~토요일',w.info.text())
        n=self.service.market.start_negotiation('ador',p['id'],'fa');w.reload();w.tabs.setCurrentIndex(1)
        for row in range(w.negotiation_table.rowCount()):
            if w.negotiation_table.item(row,0).text()==n:w.negotiation_table.setCurrentCell(row,0);break
        w.select_negotiation();w.offer_amount.setValue(p['market']*2//10000)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
            QTest.mouseClick(w.offer_button,Qt.MouseButton.LeftButton);warning.assert_not_called()
        self.assertEqual(self.rows('SELECT status FROM market_negotiations WHERE id=?',(n,)),[('accepted',)])
        output=Path(__file__).resolve().parents[1]/'reports/maintenance_friday_fa';output.mkdir(exist_ok=True);w.grab().save(str(output/'friday_contract_windows.png'))
        self.day(96);w.reload();self.assertTrue(w.direct_button.isEnabled());self.assertTrue(w.bid_button.isEnabled());self.day(97);w.reload();self.assertFalse(w.direct_button.isEnabled());self.assertFalse(w.bid_button.isEnabled())

if __name__=='__main__':unittest.main()
