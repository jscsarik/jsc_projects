"""Undebuted trainees remain affiliated, with no renewal or automatic FA."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from contextlib import closing
from pathlib import Path
from tests import test_records_trainee_termination as fixture
from idol_manager.market_service import MarketError,_new_contract,_expire,active_contract,_close,_move

class TraineeWaitingTests(unittest.TestCase):
    setUpClass=classmethod(fixture.TerminationTests.setUpClass.__func__)
    setUp=fixture.TerminationTests.setUp
    rows=fixture.TerminationTests.rows;dump=fixture.TerminationTests.dump;day=fixture.TerminationTests.day
    def paid(self):
        self.day(98);person=self.people[-1]
        with self.market.write() as c:
            contract=_new_contract(c,person,'ador',34000000,1,'draft_trainee',finite_trainee=True)
            c.execute('INSERT INTO paid_draft_contracts VALUES(?,1,1)',(contract['id'],))
        return person,contract
    def test_negotiated_draft_trainee_is_not_renewable_in_ui_or_api(self):
        person,contract=self.paid();self.day(203)
        self.assertNotIn(person,[p['id'] for p in self.market.renewal_people('ador')])
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'미데뷔 연습생'):self.market.start_negotiation('ador',person,'renew')
        self.assertEqual(before,self.dump())
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        app=QApplication.instance() or QApplication([])
        photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'waiting-cache',database=self.db);self.addCleanup(photos.close)
        page=MarketPage(self.service,photos);self.addCleanup(page.close);page.show()
        ids=[page.renew_table.item(i,0).data(Qt.ItemDataRole.UserRole) for i in range(page.renew_table.rowCount())]
        self.assertNotIn(person,ids)
    def test_expired_trainee_keeps_affiliation_and_can_still_be_terminated(self):
        person,contract=self.paid();self.day(contract['end_day'])
        abilities=self.rows('SELECT * FROM abilities ORDER BY person_id,skill')
        with self.market.write() as c:_expire(c,contract['end_day'])
        self.assertEqual(self.rows('SELECT agency_id,career_status FROM roster_memberships WHERE person_id=?',(person,)),[('ador','trainee')])
        self.assertEqual(self.rows('SELECT end_day FROM finance_contracts WHERE id=?',(contract['id'],)),[(contract['end_day'],)])
        self.day(224)
        quote=self.market.trainee_termination_quote('ador',[person]);self.assertEqual(quote['total'],10000000)
        self.market.terminate_trainees('ador',[person],request_id='waiting-exit')
        self.assertEqual(abilities,self.rows('SELECT * FROM abilities ORDER BY person_id,skill'))
        self.assertEqual(self.rows('SELECT end_day FROM finance_contracts WHERE id=?',(contract['id'],)),[(contract['end_day'],)])
    def test_existing_open_trainee_renewal_waits_and_cannot_be_signed(self):
        person,contract=self.paid();self.day(203)
        with self.market.write() as c:c.execute("INSERT INTO market_negotiations VALUES('old-trainee-renew',1,'ador',?,'renew','open',203,'old')",(person,))
        before=self.dump();entry=next(n for n in self.market.negotiations('ador') if n['id']=='old-trainee-renew')
        self.assertEqual(entry['status'],'waiting');self.assertEqual(before,self.dump())
        with self.assertRaisesRegex(MarketError,'미데뷔 연습생'):self.market.offer('old-trainee-renew',34000000,1,request_id='blocked')
        self.assertEqual(before,self.dump())
        self.day(224)
        with self.market.write() as c:
            old=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='second_team' LIMIT 1").fetchone()[0]
            _close(c,active_contract(c,old),224);_move(c,old,None,'fa','test-vacancy')
        n=self.market.start_negotiation('ador',person,'debut')
        self.assertTrue(self.market.offer(n,30000000,1,request_id='waiting-debut')['accepted'])
        self.assertEqual(self.rows("SELECT status FROM market_negotiations WHERE id='old-trainee-renew'"),[('abandoned',)])

if __name__=='__main__':unittest.main()
