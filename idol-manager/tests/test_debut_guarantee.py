"""Disposable DB34 fixtures: commitments, real arrears and fixed debut salaries."""
import os,unittest,json
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from tests import test_records_trainee_termination as fixture
from idol_manager.market_service import _close,_move,_new_contract,active_contract,_installments,_settlement,MarketError
from idol_manager.finance_service import debt,journal,FinanceError,reclassify_release_commitments

class DebutGuaranteeTests(unittest.TestCase):
    setUpClass=classmethod(fixture.TerminationTests.setUpClass.__func__)
    rows=fixture.TerminationTests.rows;dump=fixture.TerminationTests.dump;day=fixture.TerminationTests.day
    def setUp(self):
        fixture.TerminationTests.setUp(self);self.day(224)
        with self.market.write() as c:
            self.pro=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='second_team' LIMIT 1").fetchone()[0]
            _new_contract(c,self.pro,'ador',30000000,2,'pro')
        self.plan=self.market.release('ador',self.pro,'installments',request_id='scheduled')
        self.person=self.people[-1]
    def test_scheduled_release_does_not_block_fixed_two_season_debut_and_reload(self):
        with closing(self.db.connect()) as c:self.assertEqual(debt(c,'ador'),0)
        n=self.market.start_negotiation('ador',self.person,'debut')
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'3,400'):self.market.offer(n,30000000,2,request_id='wrong')
        self.assertEqual(before,self.dump())
        self.market.seed_factory=lambda:(_ for _ in ()).throw(AssertionError('No rejection RNG'))
        result=self.market.offer(n,34000000,2,request_id='fixed')
        self.assertEqual((result['accepted'],result['probability']),(1,1.0))
        self.assertEqual(result,self.market.offer(n,34000000,2,request_id='fixed'))
        with closing(self.db.connect()) as c:
            contract=active_contract(c,self.person);self.assertEqual(contract['annual_krw'],34000000)
            terms=c.execute('SELECT end_season-start_season+1 FROM market_terms WHERE contract_id=?',(contract['id'],)).fetchone()[0];self.assertEqual(terms,2)
            self.assertEqual(debt(c,'ador'),0)
    def test_failed_legacy_debut_can_retry_without_rewriting_old_negotiation(self):
        old=self.market.start_negotiation('ador',self.person,'debut')
        with self.market.write() as c:c.execute("UPDATE market_negotiations SET status='failed' WHERE id=?",(old,))
        n=self.market.start_negotiation('ador',self.person,'debut');self.assertNotEqual(old,n)
        self.assertEqual(n,self.market.start_negotiation('ador',self.person,'debut'))
        self.assertTrue(self.market.offer(n,30000000,1,request_id='one')['accepted'])
        self.assertEqual(self.rows('SELECT status FROM market_negotiations WHERE id=?',(old,)),[('failed',)])
    def test_ten_installments_preserve_total_and_unpaid_amount_is_real_debt(self):
        total=self.plan['total'];before=self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0]
        for ordinal in range(1,11):
            day=224+ordinal*7;self.day(day)
            with self.market.write() as c:_installments(c,day)
        self.assertEqual(self.rows('SELECT SUM(amount),COUNT(*) FROM market_installments'),[(total,10)])
        self.assertEqual(self.rows("SELECT funds_krw FROM agencies WHERE id='ador'"),[(before-total,)])
        self.assertEqual(self.market.release_balances('ador')[0]['remaining'],0)
        with closing(self.db.connect()) as c:self.assertEqual(debt(c,'ador'),0)
    def test_actual_unpaid_installment_still_blocks_spending(self):
        with self.market.write() as c:
            c.execute("UPDATE agencies SET funds_krw=0 WHERE id='ador'");_installments(c,231)
            self.assertGreater(debt(c,'ador'),0)
            c.execute("UPDATE agencies SET funds_krw=1000000000 WHERE id='ador'")
        with self.assertRaises(FinanceError):self.market.start_negotiation('ador',self.person,'debut')
    def test_legacy_debt_reclassification_is_audited_and_idempotent(self):
        with self.market.write() as c:
            s=_settlement(c,'ador','legacy-release')
            cur=c.execute("INSERT INTO finance_debts(game_id,settlement_id,agency_id,person_id,kind,original_krw,outstanding_krw) VALUES (1,?,?,?,'release_scheduled',?,?)",(s['id'],'ador',self.pro,self.plan['total'],self.plan['total']))
            c.execute('UPDATE market_release_plans SET debt_id=? WHERE id=?',(cur.lastrowid,self.plan['id']))
            journal(c,s,'release_penalty_debt',self.plan['total'],debt_delta=self.plan['total'])
        from tests.migration_fixtures import historical_copy
        historical_copy(self.path,self.path,33)
        preserved={t:self.rows('SELECT * FROM '+t+' ORDER BY rowid') for t in ('people','abilities','finance_contracts','market_installments','market_release_plans','market_history','finance_ledger')}
        from idol_manager.migrations import migrate_database
        # Real migration on a disposable DB, never on a user slot.
        migrate_database(Path(self.path))
        from idol_manager.migrations import SCHEMA_VERSION
        self.assertEqual(self.rows('PRAGMA user_version'),[(SCHEMA_VERSION,)])
        for table,rows in preserved.items():
            current=self.rows('SELECT * FROM '+table+' ORDER BY rowid')
            if table=='finance_contracts':
                with closing(self.db.connect()) as c:
                    changes=json.loads(c.execute('SELECT archive_json FROM preparation_calendar').fetchone()[0])['future_contract_deadlines']
                mapped={r['contract_id']:r['new_end_day'] for r in changes}
                rows=[tuple((*r[:7],mapped.get(r[0],r[7]),*r[8:])) for r in rows]
            self.assertEqual(current[:len(rows)],rows,table)
        self.assertEqual(self.rows('SELECT outstanding_krw FROM finance_debts'),[(0,)])
        self.assertEqual(self.market.release_balances('ador')[0]['remaining'],self.plan['total'])
        self.assertEqual(self.rows('SELECT SUM(debt_delta) FROM finance_ledger'),[(0,)])
        before=self.dump()
        with self.market.write() as c:reclassify_release_commitments(c)
        self.assertEqual(before,self.dump())
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
        self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)])

    def test_windows_qt_duration_salary_cancel_and_confirm(self):
        from PySide6.QtWidgets import QApplication,QMessageBox
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        app=QApplication.instance() or QApplication([])
        self.assertEqual(app.platformName(),'windows')
        photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'cache',database=self.db);self.addCleanup(photos.close)
        n=self.market.start_negotiation('ador',self.person,'debut')
        page=MarketPage(self.service,photos);self.addCleanup(page.close);page.resize(1450,950);page.show();page.tabs.setCurrentIndex(1)
        row=next(i for i in range(page.negotiation_table.rowCount()) if page.negotiation_table.item(i,0).text()==n)
        page.negotiation_table.setCurrentCell(row,0);QTest.qWait(60)
        page.offer_duration.setValue(1);self.assertEqual(page.offer_amount.value(),3000)
        page.offer_duration.setValue(2);self.assertEqual(page.offer_amount.value(),3400)
        self.assertTrue(page.offer_amount.isReadOnly());self.assertIn('100%',page.chance.text())
        before=self.dump()
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):QTest.mouseClick(page.offer_button,Qt.MouseButton.LeftButton)
        self.assertEqual(before,self.dump())
        out=Path('reports/release_debut_20261130');out.mkdir(parents=True,exist_ok=True);page.grab().save(str(out/'debut_two_seasons.png'))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
            QTest.mouseClick(page.offer_button,Qt.MouseButton.LeftButton)
        self.assertFalse(warning.called)
        with closing(self.db.connect()) as c:self.assertEqual(active_contract(c,self.person)['annual_krw'],34000000)

if __name__=='__main__':unittest.main()
