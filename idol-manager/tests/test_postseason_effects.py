"""Postseason presentation checks on native Qt and isolated seeded save copies."""
import os,json,time,statistics,unittest
from pathlib import Path
from contextlib import closing
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from PySide6.QtCore import Qt,QAbstractAnimation,QPropertyAnimation,QTimer,QSettings,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QWidget,QPushButton
from idol_manager.config import ROOT
from idol_manager.service import GameService
from idol_manager.ui.finals_page import FinalsPage
from idol_manager.ui.postseason_effects import PostseasonShow,FestivalBattleView
from idol_manager.ui.battle_view import BattleView
from idol_manager.ui.theme_manager import ThemeManager
from idol_manager.ui.thumbnails import ThumbnailCache
from tests import test_finals_festival as fixture
from tests.test_match_ui import copy_db

OUT=ROOT/'reports/postseason_effects_20261129'


class PostseasonEffectTests(unittest.TestCase):
    setUpClass=classmethod(fixture.FestivalTests.setUpClass.__func__)
    setUp=fixture.FestivalTests.setUp
    choose=fixture.FestivalTests.choose;wait=fixture.FestivalTests.wait;dump=fixture.FestivalTests.dump

    def capture(self,name):
        OUT.mkdir(exist_ok=True);self.window.refresh_calendar();self.app.processEvents();self.window.grab().save(str(OUT/name))

    def test_native_intro_live_cards_effect_switch_pause_skip_and_persistence(self):
        self.capture('01_home.png');self.choose();page=self.page;stage=page.festival
        stage.effects_combo.setCurrentIndex(stage.effects_combo.findData('high'))
        before=self.dump();self.assertEqual(QSettings(str(self.service.settings_dir/'appearance.ini'),QSettings.Format.IniFormat).value('postseason/effects'),'high');self.assertEqual(before,self.dump())
        QTest.mouseClick(page.start_button,Qt.MouseButton.LeftButton);self.assertEqual(stage.mode,'vs')
        self.assertIn('오프닝',stage.showcase.header);self.assertEqual(len(stage.showcase.teams),2)
        stage.showcase.intro.pause();stage.showcase.set_reveal(.55);self.capture('02_intro.png')
        self.wait(lambda:page.current_result is not None);before=self.dump()
        page._festival_skip();page.timer.stop();self.assertEqual(stage.mode,'progress')
        self.assertTrue(page.battle.isVisible());self.assertIsInstance(page.battle.legacy,BattleView)
        page.advance_frame();self.assertEqual(stage.progress_bar.value(),1)
        for identity,card in page.battle.cards.items():
            expected=sum(page.live_counts[(identity,phase,'successes')] for phase in ('main','support','leader','deathmatch'))
            self.assertEqual(card.successes,expected)
        self.wait(lambda:not page.battle_photos.pending,seconds=30);page.battle.refresh_photos();QTest.qWait(40)
        self.capture('03_live.png');page.set_paused(True)
        self.assertNotEqual(stage.showcase.highlight.state(),QAbstractAnimation.State.Running)
        stage.effects_combo.setCurrentIndex(stage.effects_combo.findData('off'))
        self.assertEqual(page.battle.animation.state(),QAbstractAnimation.State.Stopped)
        self.assertEqual(page.battle.pulse_animation.state(),QAbstractAnimation.State.Stopped)
        self.assertEqual(stage.showcase.highlight.state(),QAbstractAnimation.State.Stopped)
        page._festival_skip();self.assertEqual(stage.mode,'result');self.assertEqual(before,self.dump())
        self.capture('04_result.png');self.assertIn('점',stage.scene_labels['result'][2].text())
        # Reopening and toggling effects is read-only and retains the stored result.
        saved=page.current_result;page._festival_home();page._festival_choose(saved.match_id)
        self.assertEqual(page.current_result,saved);self.assertEqual(before,self.dump())

    def test_off_and_high_have_identical_frozen_inputs_events_results_and_game_records(self):
        self.choose();identity=self.page.selection.fixture.id;selected=tuple(self.page.selected_ids())
        baseline=self.path.parent/'baseline.sqlite3';copy_db(self.path,baseline)
        expected=GameService(ROOT,baseline);expected.finals.seed_factory=lambda:82
        expected.finals.play(identity,lineups={'ador':selected})
        protected=('people','idols','abilities','roster_memberships','game_clock','final_contests','final_series','finance_contracts','finance_ledger','match_results')
        def records(database):
            with closing(database.connect()) as c:return {t:sorted(repr(tuple(r)) for r in c.execute('SELECT * FROM '+t)) for t in protected}
        original=self.page
        for level in ('off','high'):
            path=self.path.parent/(level+'.sqlite3');copy_db(self.path,path)
            service=GameService(ROOT,path);service.finals.seed_factory=lambda:82
            photos=ThumbnailCache(ROOT,self.path.parent/('cache_'+level),database=service.database);self.addCleanup(photos.close)
            page=FinalsPage(service,photos);self.addCleanup(page.shutdown);self.addCleanup(page.close)
            page.resize(1280,850);page.show();self.page=page;page.go_current();self.choose()
            for row in range(page.lineup_table.rowCount()):
                item=page.lineup_table.item(row,0)
                if item.flags()&Qt.ItemFlag.ItemIsUserCheckable:item.setCheckState(Qt.CheckState.Checked if item.data(Qt.ItemDataRole.UserRole) in selected else Qt.CheckState.Unchecked)
            self.assertEqual(tuple(page.selected_ids()),selected)
            page.festival.effects_combo.setCurrentIndex(page.festival.effects_combo.findData(level))
            QTest.mouseClick(page.start_button,Qt.MouseButton.LeftButton);self.wait(lambda:page.current_result is not None)
            page.intro_timer.stop()
            if page.festival.mode=='vs':page._festival_skip()
            page._festival_skip();self.assertFalse(page.replaying)
            actual,reference=records(service.database),records(expected.database)
            for table in protected:
                a,b=actual[table],reference[table]
                mismatch=next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),None)
                message=f'{level}: {table}, rows {len(a)}/{len(b)}, mismatch {mismatch}'
                if mismatch is not None:message+='\n'+a[mismatch][:350]+'\n'+b[mismatch][:350]
                self.assertTrue(a==b,message)
            with closing(service.database.connect()) as c:
                self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
            page.shutdown();page.close();photos.close()
        self.page=original

    def test_semifinal_final_champion_dark_and_close_stop_all_effects(self):
        stage=self.page.festival;stage.effects_combo.setCurrentIndex(stage.effects_combo.findData('high'))
        seen=set()
        while not self.service.finals.season_state()['champion_id']:
            row=next(r for r in self.service.finals.rows(today_only=False,season=1) if r['status']!='completed')
            with closing(self.db.connect()) as c,c:c.execute('UPDATE game_clock SET absolute_day=?',(row['absolute_day'],))
            self.page.go_current();self.page._festival_choose(row['id']);self.page._festival_refresh()
            if row['round_number'] not in seen:
                self.page.festival.introduction(self.page.selection.fixture)
                stage.showcase.intro.pause();stage.showcase.set_reveal(1.)
                self.capture(f'round_{row["round_number"]}_intro.png');seen.add(row['round_number'])
            self.service.finals.play(row['id'])
        self.page.go_current();last=self.page.fixtures[-1];self.page._festival_choose(last.id)
        self.assertEqual(stage.mode,'champion');self.assertTrue(stage.showcase.confetti);self.assertIn('결승',stage.showcase.header)
        stage.showcase.highlight.pause();stage.showcase.set_pulse(.6);self.capture('05_champion.png')
        self.window.resize(900,720);QTest.qWait(150)
        self.assertGreaterEqual(stage.effects_combo.width(),90)
        for button in stage.pages['champion'].findChildren(QPushButton):
            bottom=button.mapTo(self.window,QPoint(0,button.height())).y()
            self.assertLessEqual(bottom,self.window.height(),(button.text(),bottom,self.window.height()))
        self.capture('champion_narrow.png');self.window.resize(1440,960);QTest.qWait(100)
        manager=ThemeManager(self.app,self.path.parent/'test_dark.ini');self.addCleanup(lambda:self.app.removeEventFilter(manager));self.addCleanup(lambda:manager.set_mode('light',persist=False))
        manager.set_mode('dark',persist=False);QTest.qWait(100);stage.showcase.set_pulse(.6);self.capture('06_champion_dark.png')
        before=self.dump();stage.effects_combo.setCurrentIndex(stage.effects_combo.findData('off'))
        self.assertEqual(stage.showcase.intro.state(),QAbstractAnimation.State.Stopped);self.assertEqual(stage.showcase.highlight.state(),QAbstractAnimation.State.Stopped)
        stage.effects_combo.setCurrentIndex(stage.effects_combo.findData('high'));stage.set_mode('champion')
        self.window.close();self.assertEqual(stage.showcase.highlight.state(),QAbstractAnimation.State.Stopped);self.assertEqual(before,self.dump())
        self.assertIs(type(self.window.match_page.battle.legacy),BattleView)

    def test_regular_scene_calculation_skip_storage_and_bgm_unchanged(self):
        # The old match suite still assumes games on preparation day 2. Use the
        # actual first regular Wednesday explicitly; never change game dates.
        with closing(self.db.connect()) as c,c:c.execute('UPDATE game_clock SET absolute_day=9')
        self.service.calendar.ensure_current_schedule();self.service.matches.seed_factory=lambda:42
        self.window.show_matches();page=self.window.match_page
        fixture=next(f for f in page.fixtures if f.player_participates)
        row=next(i for i in range(page.fixture_table.rowCount()) if page.fixture_table.item(i,0).data(Qt.ItemDataRole.UserRole)==fixture.id)
        page.fixture_table.setCurrentCell(row,0);page.select_fixture();remaining=page.selection.selection_count
        for row in range(page.lineup_table.rowCount()):
            item=page.lineup_table.item(row,0)
            if remaining and item.flags()&Qt.ItemFlag.ItemIsUserCheckable:item.setCheckState(Qt.CheckState.Checked);remaining-=1
        self.assertEqual(remaining,0);self.assertIs(type(page.battle.legacy),BattleView)
        QTest.mouseClick(page.start_button,Qt.MouseButton.LeftButton);self.wait(lambda:page.current_result is not None)
        self.assertEqual(self.bgm.desired_category,'battle');before=self.dump();result=page.current_result
        QTest.mouseClick(page.skip_button,Qt.MouseButton.LeftButton)
        self.assertFalse(page.replaying);self.assertEqual(self.bgm.desired_category,'default');self.assertEqual(before,self.dump())
        self.assertEqual(result,page.matches.result(result.match_id));self.assertFalse(hasattr(page,'festival'))


class EffectBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_small_bounded_scene_paint_budget_and_no_idle_timers(self):
        host=QWidget();host.resize(1050,250);show=PostseasonShow(host);show.setGeometry(0,0,1050,210);host.show();self.addCleanup(host.close);QTest.qWait(30)
        show.set_level('high');show.present('champion',header='시즌 3 · 결승 무대',teams=[('우리 기획사','1위 시드 · 2승'),('상대 기획사','2위 시드 · 1승')],round_number=3)
        show.stop();times=[]
        for i in range(60):
            show.set_pulse(.1+.8*(i%10)/10);start=time.perf_counter();show.grab();times.append((time.perf_counter()-start)*1000)
        self.assertEqual(len(show.findChildren(QPropertyAnimation)),2);self.assertEqual(show.findChildren(QTimer),[])
        show.set_level('off');self.assertTrue(all(a.state()==QAbstractAnimation.State.Stopped for a in show.findChildren(QPropertyAnimation)))
        OUT.mkdir(exist_ok=True);(OUT/'paint_budget.json').write_text(json.dumps(dict(samples=len(times),header_pixels=[1050,210],median_ms=statistics.median(times),p95_ms=sorted(times)[56],max_ms=max(times),idle_timers=0,finite_property_animations=2),indent=2),encoding='utf8')


if __name__=='__main__':unittest.main()
