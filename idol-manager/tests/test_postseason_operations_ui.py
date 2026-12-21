"""Real Windows Qt controls against temporary saves, never user slots."""
import os,time
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from pathlib import Path
from contextlib import closing
import unittest
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from idol_manager.config import ROOT
from idol_manager.bgm import BgmManager
from tests.test_bgm import FakeAudio
from idol_manager.ui.main_window import MainWindow
from idol_manager.ui.profile_dialog import ProfileDialog
from tests import test_postseason_operations as core

OUT=ROOT/'reports/postseason_operations_20261129'


class PostseasonOperationUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        core.PostseasonOperationTests.setUpClass.__func__(cls)
    setUp=core.PostseasonOperationTests.setUp
    rows=core.PostseasonOperationTests.rows;day=core.PostseasonOperationTests.day
    people=core.PostseasonOperationTests.people;strong=core.PostseasonOperationTests.strong
    next_game=core.PostseasonOperationTests.next_game;play=core.PostseasonOperationTests.play
    finish=core.PostseasonOperationTests.finish
    def open(self):
        self.warnings=[];warning=patch.object(QMessageBox,'warning',side_effect=lambda *args:self.warnings.append(str(args[2])));warning.start();self.addCleanup(warning.stop)
        bgm=BgmManager(ROOT,self.path.parent/'bgm.json',backend_factory=FakeAudio,transition_ms=0,fade_ms=0);bgm.set_enabled(False)
        self.window=MainWindow(self.service,bgm=bgm);self.addCleanup(self.window.close);self.window.resize(1500,1000);self.window.show();self.window.show_finals();QTest.qWait(100)
        self.assertTrue(QTest.qWaitForWindowExposed(self.window,5000));self.window.raise_();self.window.activateWindow()
        self.page=self.window.finals_page;OUT.mkdir(exist_ok=True)
    def wait(self,predicate):
        until=time.monotonic()+15
        while not predicate() and time.monotonic()<until:QTest.qWait(20);time.sleep(.003)
        self.assertTrue(predicate(),getattr(self,'warnings',[]))
    def test_alive_unified_squad_and_coach_restore_next_season(self):
        from idol_manager.coach_service import tasks
        from idol_manager.game_clock import current_game_date
        before=self.rows('SELECT * FROM roster_memberships ORDER BY person_id')
        self.open();self.window.show_squads();QTest.qWait(80)
        page=self.window.squad_page
        self.assertTrue(page.postseason_unified);self.assertIn('통합 프로',page.summary.text())
        self.assertFalse(page.moves_group.isVisible());self.assertFalse(page.leaders_group.isVisible());self.assertFalse(page.filter_combo.isVisible())
        self.assertEqual(page.proxy.rowCount(),16)
        for i in range(page.proxy.rowCount()):self.assertEqual(page.proxy.index(i,4).data(),'통합 프로')
        person=self.people('ador','second_team')[0]
        dialog=ProfileDialog(self.service,self.window.thumbnails,[person],self.window);self.addCleanup(dialog.close)
        panel=dialog.panels[0];self.assertIn('포스트시즌 통합 프로',panel.identity.text());self.assertNotIn('정규 출전 불가',panel.state_badge.text())
        dialog.hide()
        with closing(self.db.connect()) as c:
            monday=tasks(c,current_game_date(c),'ador')
        self.assertFalse(any('두 리더' in t['text'] for t in monday))
        self.day(183)
        with closing(self.db.connect()) as c:
            tuesday=tasks(c,current_game_date(c),'ador')
        self.assertFalse(any(t['target']=='training' for t in tuesday))
        self.day(182);self.window.show_squads();QTest.qWait(50)
        self.window.grab().save(str(OUT/'unified_squad_windows.png'))
        self.day(210);page.reload();QTest.qWait(40)
        self.assertFalse(page.postseason_unified);self.assertTrue(page.moves_group.isVisible())
        self.assertEqual(before,self.rows('SELECT * FROM roster_memberships ORDER BY person_id'))
    def test_blocked_three_consecutive_checkbox_second_team_selection_and_saved_result(self):
        self.strong();chosen=tuple(self.people('ador','first_team'))
        for _ in range(2):self.play(self.next_game('ador',required=5),{'ador':chosen})
        row=self.next_game('ador',required=5);self.day(row['absolute_day']);self.open();self.page._festival_choose(row['id'])
        table=self.page.lineup_table;self.assertEqual(table.rowCount(),16);QTest.qWait(180)
        self.assertGreater(table.viewport().height(),180)
        self.assertEqual(table.horizontalHeader().visualIndex(14),2)
        for i in range(table.rowCount()):
            item=table.item(i,0);person=item.data(Qt.ItemDataRole.UserRole)
            if person in chosen:
                self.assertFalse(item.flags()&Qt.ItemFlag.ItemIsUserCheckable);self.assertIn('2경기 연속',table.item(i,14).text())
                self.assertIn('최근 기획사 포스트시즌 경기',item.toolTip())
                table.scrollToItem(item);QTest.qWait(15)
                QTest.mouseClick(table.viewport(),Qt.MouseButton.LeftButton,pos=table.visualItemRect(item).center())
                self.assertEqual(item.checkState(),Qt.CheckState.Unchecked)
        selected=[]
        for i in range(table.rowCount()):
            item=table.item(i,0)
            if len(selected)<5 and item.flags()&Qt.ItemFlag.ItemIsUserCheckable:
                item.setCheckState(Qt.CheckState.Checked);selected.append(item.data(Qt.ItemDataRole.UserRole))
        self.assertTrue(self.page.start_button.isEnabled());self.assertTrue(set(selected).isdisjoint(chosen))
        table.scrollToTop();QTest.qWait(50)
        self.window.grab().save(str(OUT/'rotation_selection_windows.png'))
        QTest.mouseClick(self.page.start_button,Qt.MouseButton.LeftButton);self.wait(lambda:self.page.current_result is not None)
        self.page.intro_timer.stop();self.page._festival_skip();self.page._festival_skip()
        self.assertEqual({p['person_id'] for p in self.page.current_result.players if p['agency_id']=='ador'},set(selected))
        self.assertEqual(self.warnings,[])
    def test_champion_ring_notice_and_profile_summary_and_historical_team(self):
        self.strong();champion=self.finish(required=1);person=self.people(champion,'second_team')[0];self.open()
        self.page._festival_choose(self.page.fixtures[-1].id);self.assertEqual(self.page.festival.mode,'champion')
        self.assertIn('16명 지급 완료',self.page.festival.scene_labels['champion'][2].text())
        self.window.grab().save(str(OUT/'ring_champion_windows.png'))
        dialog=ProfileDialog(self.service,self.window.thumbnails,[person],self.window);self.addCleanup(dialog.close);dialog.resize(1300,1000);dialog.show();QTest.qWait(100)
        panel=dialog.panels[0];self.assertIn('총 1개',panel.ring_summary.text());self.assertIn('시즌 1',panel.ring_summary.text())
        self.assertEqual(panel.data['championship_rings'][0]['agency_id'],champion)
        dialog.grab().save(str(OUT/'ring_profile_overview_windows.png'))
        index=next(i for i in range(panel.tabs.count()) if panel.tabs.tabText(i)=='계약·경력')
        QTest.mouseClick(panel.tabs.tabBar(),Qt.MouseButton.LeftButton,pos=panel.tabs.tabBar().tabRect(index).center());QTest.qWait(60)
        self.assertTrue(panel.career_view.milestones.isVisible());self.assertTrue(any(panel.career_view.milestones.item(i,1).text()=='ADOR' and '우승' in panel.career_view.milestones.item(i,2).text() for i in range(panel.career_view.milestones.rowCount())))
        dialog.grab().save(str(OUT/'ring_profile_history_windows.png'))


if __name__=='__main__':unittest.main()
