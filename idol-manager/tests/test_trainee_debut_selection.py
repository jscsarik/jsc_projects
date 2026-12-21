"""The debut action must use the checked trainee, never another UI control."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtTest import QTest
from tests import test_records_trainee_termination as fixture
from idol_manager.market_service import MarketError
from idol_manager.ui.market_page import MarketPage
from idol_manager.ui.thumbnails import ThumbnailCache
from idol_manager.config import ROOT

class TraineeDebutSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        fixture.TerminationTests.setUpClass.__func__(cls)
    rows=fixture.TerminationTests.rows;dump=fixture.TerminationTests.dump;day=fixture.TerminationTests.day
    def setUp(self):
        fixture.TerminationTests.setUp(self);self.day(672)
        self.photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'debut-cache',database=self.db);self.addCleanup(self.photos.close)
        self.page=MarketPage(self.service,self.photos);self.addCleanup(self.page.close);self.page.resize(1500,950);self.page.show();self.page.tabs.setCurrentIndex(5);QTest.qWait(60)
    def row(self,person):return next(i for i in range(self.page.trainee_table.rowCount()) if self.page.trainee_table.item(i,0).data(Qt.ItemDataRole.UserRole)==person)
    def check(self,person):self.page.trainee_table.item(self.row(person),0).setCheckState(Qt.CheckState.Checked)
    def click(self,answer=QMessageBox.StandardButton.Yes):
        with patch.object(QMessageBox,'question',return_value=answer) as question,patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
            QTest.mouseClick(self.page.debut_button,Qt.MouseButton.LeftButton)
        return question,warning
    def test_checked_trainee_overrides_different_row_and_contract_combo(self):
        target=self.people[-1];self.check(target)
        other=next(p['id'] for p in self.page.by_id.values() if p['agency_id'] is None and any(self.page.trainee_table.item(i,0).data(Qt.ItemDataRole.UserRole)==p['id'] for i in range(self.page.trainee_table.rowCount())))
        self.page.trainee_table.setCurrentCell(self.row(other),0);self.page.person.setCurrentIndex(self.page.person.findData(other))
        contracts=self.rows('SELECT * FROM finance_contracts ORDER BY id')
        question,warning=self.click();self.assertFalse(warning.called)
        self.assertIn(self.page.by_id[target]['name'],question.call_args.args[1])
        self.assertEqual(self.rows("SELECT person_id FROM market_negotiations WHERE purpose='debut'"),[(target,)])
        self.assertEqual(self.page.tabs.currentIndex(),1);self.assertEqual(self.page.person.currentData(),target)
        self.assertEqual(contracts,self.rows('SELECT * FROM finance_contracts ORDER BY id'))
        out=ROOT/'reports/trainee_debut_selection_20261129';out.mkdir(exist_ok=True);self.page.grab().save(str(out/'correct_debut_negotiation.png'))
    def test_unchecked_current_row_still_supported_and_cancel_writes_nothing(self):
        target=self.people[-1];self.page.trainee_table.setCurrentCell(self.row(target),0)
        before=self.dump();_,warning=self.click(QMessageBox.StandardButton.No)
        self.assertFalse(warning.called);self.assertEqual(before,self.dump())
        self.click();self.assertEqual(self.rows("SELECT person_id FROM market_negotiations WHERE purpose='debut'"),[(target,)])
    def test_multiple_checks_or_underage_are_explicit_and_read_only(self):
        self.check(self.people[-1]);self.check(self.people[-2]);before=self.dump()
        question,warning=self.click();self.assertFalse(question.called);self.assertIn('1명',warning.call_args.args[2]);self.assertEqual(before,self.dump())
        for person in self.people[-2:]:self.page.trainee_table.item(self.row(person),0).setCheckState(Qt.CheckState.Unchecked)
        self.check(self.people[0]);before=self.dump();question,warning=self.click()
        self.assertFalse(question.called);self.assertIn('17세',warning.call_args.args[2]);self.assertEqual(before,self.dump())
    def test_wrong_owner_api_uses_debut_message_and_rejects(self):
        other=next(p['id'] for p in self.service.market.public_people(available=True))
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'정식 소속된 연습생'):self.service.market.start_negotiation('ador',other,'debut')
        self.assertEqual(before,self.dump())

if __name__=='__main__':unittest.main()
