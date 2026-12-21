"""Only contracts due this season belong in the renewal queue."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from tests import test_season32 as fixture
from idol_manager.market_service import _new_contract,active_contract,MarketError
from idol_manager.ui.main_window import MainWindow
from idol_manager.bgm import BgmManager
from tests.test_bgm import FakeAudio

class RenewalEligibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        fixture.Season32Tests.setUpClass.__func__(cls)
    setUp=fixture.Season32Tests.setUp
    day=fixture.Season32Tests.day
    rows=fixture.Season32Tests.rows

    def members(self):return [r[0] for r in self.rows("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='second_team' ORDER BY person_id")]
    def sign(self,person,day,duration):
        self.day(day)
        with self.service.market.write() as c:return dict(_new_contract(c,person,'ador',30000000,duration,'pro'))
    def dump(self):
        with closing(self.db.connect()) as c:return list(c.iterdump())

    def test_season3_expiring_included_season4_already_signed_excluded(self):
        due,covered=self.members()[:2]
        self.sign(due,455,1);self.sign(covered,455,2);self.day(651)
        before=self.dump();people={p['id']:p for p in self.service.market.renewal_people('ador')}
        self.assertIn(due,people);self.assertEqual(people[due]['end_season'],3)
        self.assertNotIn(covered,people);self.assertEqual(before,self.dump())
        with self.assertRaisesRegex(MarketError,'시즌 4'):self.service.market.start_negotiation('ador',covered,'renew')
        self.assertEqual(before,self.dump())

    def test_stale_open_renewal_cannot_overwrite_next_season_contract(self):
        person=self.members()[0];self.day(203)
        negotiation=self.service.market.start_negotiation('ador',person,'renew')
        self.sign(person,203,1);before=self.dump()
        with self.assertRaisesRegex(MarketError,'시즌 2'):self.service.market.offer(negotiation,66000000,1,request_id='stale')
        self.assertEqual(before,self.dump())

    def test_accepted_renewal_leaves_queue_but_cached_offer_is_idempotent(self):
        person=self.members()[0];self.day(203);self.service.market.seed_factory=lambda:1
        negotiation=self.service.market.start_negotiation('ador',person,'renew')
        offer=self.service.market.offer(negotiation,66000000,1,request_id='once')
        self.assertTrue(offer['accepted'])
        self.assertNotIn(person,{p['id'] for p in self.service.market.renewal_people('ador')})
        self.assertEqual(offer,self.service.market.offer(negotiation,66000000,1,request_id='once'))
        with self.assertRaises(MarketError):self.service.market.start_negotiation('ador',person,'renew',context='another')

    def test_unknown_legacy_expiry_remains_available(self):
        person=self.members()[0];self.day(203)
        with closing(self.db.connect()) as c,c:
            contract=active_contract(c,person)
            c.execute('UPDATE finance_contracts SET end_day=NULL WHERE id=?',(contract['id'],))
            c.execute('UPDATE market_terms SET end_season=NULL WHERE contract_id=?',(contract['id'],))
        self.assertIn(person,{p['id'] for p in self.service.market.renewal_people('ador')})
        self.assertTrue(self.service.market.start_negotiation('ador',person,'renew'))

    def test_native_renewal_table_excludes_next_season_contract(self):
        due,covered=self.members()[:2]
        self.sign(due,455,1);self.sign(covered,455,2);self.day(651)
        bgm=BgmManager(self.root,self.path.parent/'bgm.json',backend_factory=FakeAudio,transition_ms=0,fade_ms=0);bgm.set_enabled(False)
        window=MainWindow(self.service,bgm=bgm)
        try:
            window.resize(1500,950);window.show();window.show_market();page=window.market_page;page.tabs.setCurrentIndex(3);QTest.qWait(100)
            ids={page.renew_table.item(i,0).data(Qt.ItemDataRole.UserRole) for i in range(page.renew_table.rowCount())}
            self.assertIn(due,ids);self.assertNotIn(covered,ids)
            confirmed_ids=lambda:{page.confirmed_table.item(i,0).data(Qt.ItemDataRole.UserRole) for i in range(page.confirmed_table.rowCount())}
            self.assertEqual(confirmed_ids(),{covered});self.assertIn('시즌 4',page.confirmed_heading.text())
            self.assertTrue(page.confirmed_table.isVisible());self.assertGreater(page.confirmed_table.viewport().height(),80)
            # Exercise the real confirmation -> offer -> reload UI path.
            self.service.market.seed_factory=lambda:1
            negotiation=self.service.market.start_negotiation('ador',due,'renew');page.reload();page.tabs.setCurrentIndex(1)
            row=next(i for i in range(page.negotiation_table.rowCount()) if page.negotiation_table.item(i,0).text()==negotiation)
            page.negotiation_table.setCurrentCell(row,0);page.offer_amount.setValue(6600);page.offer_duration.setValue(1)
            with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
                QTest.mouseClick(page.offer_button,Qt.MouseButton.LeftButton)
                self.assertFalse(warning.called)
            page.tabs.setCurrentIndex(3);QTest.qWait(70)
            self.assertEqual(confirmed_ids(),{due,covered})
            self.assertNotIn(due,{page.renew_table.item(i,0).data(Qt.ItemDataRole.UserRole) for i in range(page.renew_table.rowCount())})
            # Refreshing the read-only confirmed list does not rewrite contracts.
            before=self.rows('SELECT * FROM finance_contracts ORDER BY id');page.reload()
            self.assertEqual(before,self.rows('SELECT * FROM finance_contracts ORDER BY id'))
            from idol_manager.config import ROOT
            out=ROOT/'reports/renewal_eligibility_20261129';out.mkdir(exist_ok=True)
            window.grab().save(str(out/'renewal_windows.png'))
        finally:window.close();self.app.processEvents()

if __name__=='__main__':unittest.main()
