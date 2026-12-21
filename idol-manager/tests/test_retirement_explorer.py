"""Retired search completeness and UI visibility, using disposable save copies."""
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
import unittest
from PySide6.QtCore import QObject,Signal,Qt
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from idol_manager.service import GameService
from idol_manager.ui.profile_explorer import ProfileExplorer
from idol_manager.ui.portrait_layout import TablePages
from tests import test_records as fixture


class Photos(QObject):
    changed=Signal()
    def __init__(self):
        super().__init__();self.placeholder=QPixmap(44,52);self.placeholder.fill(Qt.GlobalColor.lightGray)
    def get(self,path):return self.placeholder


class RetirementExplorerTests(unittest.TestCase):
    setUpClass=classmethod(fixture.RecordsTests.setUpClass.__func__)
    dump=fixture.RecordsTests.dump
    def setUp(self):
        fixture.RecordsTests.setUp(self)
        self.service=GameService(self.root,self.path)
        with closing(self.db.connect()) as c,c:
            for i in range(2,8):
                c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='retired' WHERE person_id=?",(f'p{i}',))
            c.execute("UPDATE market_careers SET last_agency=?,retired_day=290 WHERE person_id='p2'",(self.a,))
            c.execute("INSERT INTO market_history(id,person_id,from_agency,absolute_day,kind) VALUES ('past','p3',?,280,'release')",(self.a,))
            c.execute("INSERT INTO market_history(id,person_id,to_agency,absolute_day,kind) VALUES ('future','p3',?,295,'trade')",(self.b,))
            c.execute("UPDATE market_careers SET retired_day=290 WHERE person_id='p3'")

    def page(self):
        self.photos=Photos();page=ProfileExplorer(self.service,self.photos);self.addCleanup(page.close)
        page.resize(1600,850);page.show();page.role.setCurrentIndex(page.role.findData('retired'));QTest.qWait(80)
        return page

    def test_complete_search_former_agency_and_read_only(self):
        before=self.dump();rows=self.service.profiles.search(role='retired');by_id={r['id']:r for r in rows}
        self.assertEqual(set(by_id),{'p0',*('p'+str(i) for i in range(2,8))})
        self.assertEqual(by_id['p0']['retired_from_agency'],self.b)
        self.assertEqual(by_id['p2']['retired_from_agency'],self.a)
        self.assertEqual(by_id['p3']['retired_from_agency'],self.a)
        self.assertEqual(by_id['p7']['retired_from_agency_name'],'기록 없음')
        for row in rows:
            found=self.service.profiles.search(role='retired',name=row['name'])
            self.assertIn(row['id'],{r['id'] for r in found})
            self.assertTrue({r['id'] for r in found}<=set(by_id))
        self.assertEqual({r['id'] for r in self.service.profiles.search(role='retired',agency=self.a)},{'p2','p3'})
        self.assertEqual(before,self.dump())

    def test_search_clear_restores_rows_after_hidden_presentation(self):
        page=self.page();before=self.dump();total=page.table.rowCount()
        # Qt retains hidden-section state when setRowCount reuses old rows.
        page.table.setRowHidden(0,True);page.table.setRowHidden(total-1,True)
        page.reload();self.assertTrue(all(not page.table.isRowHidden(i) for i in range(total)))
        page.search.setText('고정 선수 7');QTest.qWait(250)
        self.assertEqual(page.table.rowCount(),1);self.assertFalse(page.table.isRowHidden(0))
        page.search.clear();QTest.qWait(250)
        self.assertEqual(page.table.rowCount(),total)
        self.assertTrue(all(not page.table.isRowHidden(i) for i in range(total)))
        self.assertEqual(page.table.horizontalHeaderItem(4).text(),'은퇴 전 소속')
        self.assertEqual(before,self.dump())

    def test_pager_search_clear_and_wide_restore(self):
        page=self.page();page.resize(850,420)
        pager=TablePages(page.table,SimpleNamespace(window=page));pager.enable(True);QTest.qWait(100)
        page.search.setText('고정 선수 7');QTest.qWait(250)
        self.assertEqual(page.table.rowCount(),1);self.assertFalse(page.table.isRowHidden(0))
        page.search.clear();QTest.qWait(250);seen=set()
        while True:
            seen.update(page.table.item(i,0).data(Qt.ItemDataRole.UserRole) for i in range(page.table.rowCount()) if not page.table.isRowHidden(i))
            if not pager.next.isEnabled():break
            pager.turn(1);QTest.qWait(50)
        self.assertEqual(seen,{r['id'] for r in page.rows})
        pager.enable(False);page.resize(1600,850);QTest.qWait(80)
        self.assertTrue(all(not page.table.isRowHidden(i) for i in range(page.table.rowCount())))

    def test_visible_retired_list_refreshes_after_save_commit(self):
        page=self.page();self.assertNotIn('p1',{r['id'] for r in page.rows})
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='retired' WHERE person_id='p1'")
        page.refresh_retirements_if_changed();QTest.qWait(250)
        self.assertIn('p1',{r['id'] for r in page.rows})


if __name__=='__main__':unittest.main()
