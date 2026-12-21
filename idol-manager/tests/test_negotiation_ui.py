import sqlite3,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from tests import test_preparation2 as fixture
from idol_manager.ui.market_page import MarketPage
from idol_manager.ui.thumbnails import ThumbnailCache
from idol_manager.ui.theme import STYLE
from idol_manager.ui.theme_manager import dark_style

OUT=fixture.ROOT/'reports/negotiation_ui'


class NegotiationUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):fixture.PreparationTests.setUpClass.__func__(cls);OUT.mkdir(parents=True,exist_ok=True)
    def setUp(self):
        fixture.PreparationTests.setUp(self)
        self.person=fixture.PreparationTests.sign(self,age=20)
        self.day(217)
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE finance_contracts SET end_day=1000 WHERE kind='pro'")
            c.execute("UPDATE market_terms SET end_season=4 WHERE contract_id IN(SELECT id FROM finance_contracts WHERE kind='pro')")
            spare=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='second_team' AND person_id NOT IN(SELECT person_id FROM squad_leaders) LIMIT 1").fetchone()[0]
            c.execute('UPDATE finance_contracts SET end_day=217 WHERE person_id=?',(spare,))
            c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='fa' WHERE person_id=?",(spare,))
            photo=next(p for p in (fixture.ROOT/'assets/idols').rglob('*') if p.suffix.lower() in ('.jpg','.png','.webp','.jpeg'))
            c.execute('UPDATE people SET photo_path=? WHERE id=?',(photo.relative_to(fixture.ROOT).as_posix(),self.person))
            c.execute("UPDATE agencies SET funds_krw=5000000000 WHERE id='ador'")
        self.n=self.api.start_negotiation('ador',self.person,'debut')
        self.photos=ThumbnailCache(fixture.ROOT,Path(self.temp.name)/'ui_cache',database=self.db)
        self.addCleanup(self.photos.close)
        self.page=MarketPage(self.svc,self.photos);self.addCleanup(self.page.close)
        self.page.setStyleSheet(STYLE);self.page.resize(1450,900);self.page.show();self.page.tabs.setCurrentIndex(1);self.app.processEvents()
        self.select(self.n)
    def day(self,n):fixture.PreparationTests.day(self,n)
    def dump(self):return fixture.PreparationTests.dump(self)
    def select(self,n):
        row=next(i for i in range(self.page.negotiation_table.rowCount()) if self.page.negotiation_table.item(i,0).text()==n)
        self.page.negotiation_table.setCurrentCell(row,2);self.page.select_negotiation();self.app.processEvents()
        return row
    def photos_ready(self):
        self.page.refresh_market_photos();self.photos.pool.waitForDone();self.app.processEvents();self.page.refresh_market_photos();self.app.processEvents()
    def test_compact_korean_list_photos_filters_and_readonly(self):
        before=self.dump()
        self.photos_ready();self.page.reload();row=self.select(self.n);self.photos_ready()
        table=self.page.negotiation_table
        self.assertTrue(table.isColumnHidden(0));self.assertEqual(table.columnCount(),7)
        self.assertEqual(table.item(row,3).text(),'프로 데뷔');self.assertEqual(table.item(row,2).text(),self.page.negotiation_name.text())
        self.assertFalse(table.item(row,1).icon().isNull());self.assertIsNotNone(self.page.negotiation_photo.original)
        self.assertNotEqual(self.page.negotiation_photo.original.cacheKey(),self.photos.placeholder.cacheKey())
        photo_right=self.page.negotiation_photo.mapTo(self.page,QPoint(0,0)).x()+self.page.negotiation_photo.width()
        self.assertGreaterEqual(self.page.negotiation_name.mapTo(self.page,QPoint(0,0)).x(),photo_right)
        requested=[];self.page.profile_requested.connect(requested.append)
        QTest.mouseClick(self.page.negotiation_photo,Qt.MouseButton.LeftButton)
        self.assertEqual(requested,[self.person])
        self.page.negotiation_filter.setCurrentIndex(self.page.negotiation_filter.findData('all'));self.page.reload();self.photos_ready()
        self.assertEqual(before,self.dump())
        self.page.grab().save(str(OUT/'negotiation_light.png'))
        self.page.setStyleSheet(dark_style(STYLE));self.page.resize(1180,820);self.app.processEvents();self.photos_ready()
        self.assertTrue(table.isColumnHidden(0));self.assertEqual(before,self.dump())
        self.page.grab().save(str(OUT/'negotiation_dark.png'))
    def test_native_offer_keeps_contract_rules_and_result_visible(self):
        with closing(self.db.connect()) as c:abilities=[tuple(r) for r in c.execute('SELECT * FROM abilities ORDER BY person_id,skill')]
        self.page.offer_duration.setValue(2);self.app.processEvents()
        self.assertEqual(self.page.offer_amount.value(),3400);self.assertTrue(self.page.offer_amount.isReadOnly())
        self.assertTrue(self.page.offer_button.isEnabled())
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'):
            QTest.mouseClick(self.page.offer_button,Qt.MouseButton.LeftButton)
        self.assertEqual(self.page.negotiation_id,self.n);self.assertFalse(self.page.offer_button.isEnabled())
        self.assertFalse(self.page.abandon_button.isEnabled());self.assertIn('계약 수락',self.page.chance.text())
        with closing(self.db.connect()) as c:
            self.assertEqual(tuple(c.execute('SELECT annual,duration,accepted FROM market_offers WHERE negotiation_id=?',(self.n,)).fetchone()),(34000000,2,1))
            self.assertEqual(abilities,[tuple(r) for r in c.execute('SELECT * FROM abilities ORDER BY person_id,skill')])
    def test_completed_retired_person_resolves_name_and_photo_without_raw_id(self):
        self.api.offer(self.n,30000000,1,request_id='archived-offer')
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE finance_contracts SET end_day=217 WHERE person_id=?',(self.person,))
            c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='retired' WHERE person_id=?",(self.person,))
            name=c.execute('SELECT name FROM people WHERE id=?',(self.person,)).fetchone()[0]
        before=self.dump();self.page.negotiation_filter.setCurrentIndex(self.page.negotiation_filter.findData('all'))
        self.page.reload();row=self.select(self.n);self.photos_ready()
        self.assertNotIn(self.person,self.page.by_id);self.assertEqual(self.page.negotiation_table.item(row,2).text(),name)
        self.assertEqual(self.page.negotiation_name.text(),name);self.assertFalse(self.page.offer_button.isEnabled())
        self.assertEqual(before,self.dump())
    def test_declined_offer_displays_next_minimum_and_keeps_id(self):
        self.day(224)
        with closing(self.db.connect()) as c:
            p=c.execute("SELECT person_id FROM roster_memberships WHERE career_status='unassigned' AND agency_id IS NULL AND person_id!=? LIMIT 1",(self.person,)).fetchone()[0]
        with closing(self.db.connect()) as c,c:c.execute('UPDATE idols SET age=20 WHERE person_id=?',(p,))
        n=self.api.start_negotiation('ador',p,'fa');self.api.seed_factory=lambda:0
        self.page.reload();self.select(n);self.page.offer_amount.setValue(1)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'):
            QTest.mouseClick(self.page.offer_button,Qt.MouseButton.LeftButton)
        with closing(self.db.connect()) as c:
            last=c.execute('SELECT annual,accepted FROM market_offers WHERE negotiation_id=?',(n,)).fetchone()
            self.assertEqual(last['accepted'],0)
        from idol_manager.market_rules import raised_offer
        self.assertEqual(self.page.negotiation_id,n);self.assertEqual(self.page.offer_amount.value(),raised_offer(last['annual'])//10000)
        self.assertIn('다음 최소',self.page.chance.text());self.assertIn('거절',self.page.negotiation_status.text())
    def test_empty_active_filter_disables_actions_and_abandon_is_confirmed(self):
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):self.page.abandon()
        with closing(self.db.connect()) as c:self.assertEqual(c.execute('SELECT status FROM market_negotiations WHERE id=?',(self.n,)).fetchone()[0],'open')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'):
            self.page.abandon()
        self.page.negotiation_filter.setCurrentIndex(self.page.negotiation_filter.findData('open'));self.app.processEvents()
        self.assertEqual(self.page.negotiation_table.rowCount(),0);self.assertFalse(self.page.offer_button.isEnabled());self.assertFalse(self.page.abandon_button.isEnabled())
    def test_main_window_keeps_photo_and_internal_id_hidden(self):
        from idol_manager.ui.main_window import MainWindow
        self.page.hide()
        window=MainWindow(self.svc);self.addCleanup(window.close);window.resize(1560,1000)
        window.setStyleSheet(dark_style(STYLE));window.show();window.show_market();window.market_page.tabs.setCurrentIndex(1)
        self.app.processEvents();QTest.qWait(150)
        page=window.market_page
        row=next(i for i in range(page.negotiation_table.rowCount()) if page.negotiation_table.item(i,0).text()==self.n)
        page.negotiation_table.setCurrentCell(row,2);page.select_negotiation();page.photos.pool.waitForDone();self.app.processEvents();page.refresh_market_photos()
        self.assertTrue(page.negotiation_table.isColumnHidden(0));self.assertEqual(page.negotiation_id,self.n)
        self.assertIsNotNone(page.negotiation_photo.original)
        window.grab().save(str(OUT/'negotiation_in_game.png'))


if __name__=='__main__':unittest.main()
