"""Native Qt presentation checks, with seeded bracket fixtures in temporary DBs."""
import os,time,json,random,unittest,gc
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from tests import test_season32 as fixture
from idol_manager.service import GameService
from idol_manager.finals_service import FinalsService
from idol_manager.ui.main_window import MainWindow
from idol_manager.ui.finals_festival import overview,stakes
from idol_manager.config import ROOT
from idol_manager.bgm import BgmManager
from tests.test_bgm import FakeAudio

class FestivalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([]);fixture.Season32Tests.setUpClass.__func__(cls)
    def setUp(self):
        gc.collect();self.app.processEvents();fixture.Season32Tests.setUp(self)
        self.service=GameService(ROOT,self.path);self.service.finals.seed_factory=lambda:82
        agencies=[a.id for a in self.service.agencies()];agencies.remove('ador');agencies.insert(2,'ador')
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE game_clock SET absolute_day=184')
            c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json) VALUES (1,'seeded','{}','[]',?)",(json.dumps(agencies),))
            c.execute('UPDATE player_conditions SET injured=0')
            FinalsService._series(c,1,1,agencies[2],agencies[3])
        self.warnings=[];p=patch.object(QMessageBox,'warning',side_effect=lambda *a:self.warnings.append(str(a[2])));p.start();self.addCleanup(p.stop)
        self.bgm=BgmManager(ROOT,self.path.parent/'festival_bgm.json',backend_factory=FakeAudio,transition_ms=0,fade_ms=0)
        self.bgm.set_enabled(False)
        self.window=MainWindow(self.service,bgm=self.bgm);self.addCleanup(self.window.close);self.window.resize(1440,960);self.window.show();self.window.show_finals();QTest.qWait(80);self.page=self.window.finals_page

    def wait(self,predicate,seconds=12):
        end=time.monotonic()+seconds
        while not predicate() and time.monotonic()<end:QTest.qWait(10);time.sleep(.003)
        self.assertTrue(predicate(),self.warnings)

    def dump(self):
        # Existing state_changed signals update coach notifications. Protect
        # gameplay records, not the coach's read/completed UI notification flags.
        with closing(self.db.connect()) as c:return {t:[tuple(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY 1')] for t in ('people','abilities','game_clock','roster_memberships','final_contests','final_series','match_results','finance_contracts','finance_ledger')}

    def choose(self):
        self.page._festival_choose(self.page.fixtures[0].id)
        needed=self.page.selection.selection_count
        for row in range(self.page.lineup_table.rowCount()):
            item=self.page.lineup_table.item(row,0)
            if needed and item.flags()&Qt.ItemFlag.ItemIsUserCheckable:item.setCheckState(Qt.CheckState.Checked);needed-=1
        self.assertEqual(needed,0);self.assertTrue(self.page.start_button.isEnabled())

    def test_home_actual_buttons_read_only_and_narrow_layout(self):
        page=self.page;self.assertEqual(page.festival.mode,'home');self.assertEqual(len(page.festival.cards),1)
        before=self.dump();page._festival_home();page._festival_home();self.assertEqual(before,self.dump())
        self.assertIn('3위',page.festival.subtitle.text());self.assertIn('0 : 0',page.festival.round_cards[0][1].text())
        button=page.festival.cards[page.fixtures[0].id][2];QTest.mouseClick(button,Qt.MouseButton.LeftButton);self.assertEqual(page.festival.mode,'details')
        page._festival_home();self.window.resize(900,720);QTest.qWait(100)
        self.assertLessEqual(page.festival.width(),900);self.assertTrue(page.festival.home_button.isVisible())
        self.assertEqual(before,self.dump())

    def test_vs_skip_saved_result_no_duplicate_and_reload(self):
        self.choose();page=self.page;QTest.mouseClick(page.start_button,Qt.MouseButton.LeftButton)
        self.assertEqual(page.festival.mode,'vs');self.assertTrue(page.is_busy())
        QTest.mouseClick(page.start_button,Qt.MouseButton.LeftButton)
        self.wait(lambda:page.current_result is not None)
        before=self.dump();page.intro_timer.stop()
        if page.festival.mode=='vs':page._festival_skip()
        self.assertEqual(page.festival.mode,'progress');page._festival_skip();self.assertEqual(page.festival.mode,'result');self.assertEqual(before,self.dump())
        with closing(self.db.connect()) as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM final_contests WHERE status='completed'").fetchone()[0],1)
        result=page.current_result;page.start_match();self.assertEqual(result,page.matches.result(result.match_id));self.assertEqual(before,self.dump())
        self.window.close();restored=GameService(ROOT,self.path);self.assertEqual(restored.finals.result(result.match_id)['summary']['order'][0],result.winner_id)

    def test_saved_event_full_regular_replay_pause_and_navigation(self):
        self.choose();page=self.page;page._intro_skipped=True
        QTest.mouseClick(page.start_button,Qt.MouseButton.LeftButton);self.wait(lambda:page.replaying)
        page.intro_timer.stop();page._festival_begin();page.timer.stop();self.assertEqual(page.festival.mode,'progress')
        page.set_paused(True);index=page.frame_index;page.advance_frame();self.assertEqual(index,page.frame_index)
        page.set_paused(False);page.timer.stop();before=self.dump()
        self.assertEqual(page.timer.interval(),500);self.assertGreaterEqual(len(page.frames),60)
        page.advance_frame();self.assertEqual(page.frame_index,1);self.assertEqual(page.festival.progress_bar.value(),1)
        self.window.show_explorer();self.assertTrue(page.paused);self.window.show_finals()
        page.set_paused(False);page.timer.stop();page.advance_frame();page.advance_frame()
        self.assertEqual(page.frame_index,3);self.assertTrue(page.replaying)
        while page.replaying:page.advance_frame()
        self.assertEqual(page.judgments_shown,len(page.current_result.events))
        self.assertEqual(page.festival.mode,'result');self.assertEqual(before,self.dump())
        self.assertEqual(page.live_scores[page.current_result.winner_id],next(t['total_score'] for t in page.current_result.teams if t['agency_id']==page.current_result.winner_id))

    def test_champion_screen_and_reentry_uses_saved_series(self):
        svc=self.service
        while not svc.finals.season_state()['champion_id']:
            row=next(r for r in svc.finals.rows(today_only=False,season=1) if r['status']!='completed')
            with closing(self.db.connect()) as c,c:c.execute('UPDATE game_clock SET absolute_day=?',(row['absolute_day'],))
            svc.finals.play(row['id'])
        self.page.go_current();last=self.page.fixtures[-1];self.page._festival_choose(last.id)
        self.assertEqual(self.page.festival.mode,'champion');self.assertIn('챔피언',self.page.festival.scene_labels['champion'][0].text())
        before=self.dump();self.page._festival_home();QTest.mouseClick(self.page.festival.champion_button,Qt.MouseButton.LeftButton)
        self.assertEqual(self.page.festival.mode,'champion');self.assertEqual(before,self.dump())
        from idol_manager.migrations import SCHEMA_VERSION
        with closing(self.db.connect()) as c:self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION);self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_external_busy_recovers_buttons_and_close_during_intro(self):
        button=next(iter(self.page.festival.cards.values()))[2]
        self.page.set_external_busy(True);self.assertFalse(button.isEnabled())
        self.page.set_external_busy(False);self.assertTrue(button.isEnabled())
        self.choose();QTest.mouseClick(self.page.start_button,Qt.MouseButton.LeftButton)
        identity=self.page.selection.fixture.id;self.window.close();self.app.processEvents()
        self.assertFalse(self.page.intro_timer.isActive());self.assertTrue(self.page._closing)
        self.assertIsNotNone(self.service.finals.result(identity))

if __name__=='__main__':unittest.main()
