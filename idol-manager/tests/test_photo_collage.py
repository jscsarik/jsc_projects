"""Collage geometry, animation and existing match replay checks."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from collections import Counter
from contextlib import closing
from pathlib import Path
import gc,random,tempfile,time,unittest
from unittest.mock import patch
from PySide6.QtCore import QSize,Qt,QAbstractAnimation,QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from idol_manager.config import ROOT
from idol_manager.ui.collage_layout import partition,shares,meaningful
from idol_manager.ui.collage_view import CollageBattleView,feather_mask
from idol_manager.ui.battle_view import BattleView,CardBattleView
from idol_manager.ui.postseason_effects import FestivalBattleView
from idol_manager.ui.thumbnails import ThumbnailCache
from idol_manager.match_replay import ReplayFrame,replay_frames
from idol_manager.match_types import Judgment
from idol_manager.match_engine import calculate_match
from tests.test_match_engine import match_input
from tests import test_broadcast_integration as fixture

class CollageLayoutTests(unittest.TestCase):
    def test_1_3_5_partitions_cover_stage_without_lost_participants(self):
        for n in (1,3,5):
            teams=[[f'{t}{i}' for i in range(n)] for t in ('a','b')]
            cells,weights,fraction=partition(teams,{},(0,0))
            self.assertEqual(len(cells),n*2)
            self.assertAlmostEqual(sum(c.area for c in cells.values()),1.)
            for i,c in cells.items():
                self.assertGreater(c.area,0)
                self.assertGreaterEqual(c.x,-1e-9);self.assertLessEqual(c.x+c.width,1+1e-9)
                self.assertGreaterEqual(c.y,-1e-9);self.assertLessEqual(c.y+c.height,1+1e-9)
            rects=list(cells.values())
            for i,a in enumerate(rects):
                for b in rects[i+1:]:
                    overlap=max(0,min(a.x+a.width,b.x+b.width)-max(a.x,b.x))*max(0,min(a.y+a.height,b.y+b.height)-max(a.y,b.y))
                    self.assertAlmostEqual(overlap,0.)
    def test_contribution_grows_area_and_keeps_minimum_share(self):
        teams=[[f'{t}{i}' for i in range(5)] for t in ('a','b')]
        initial,_,_=partition(teams,{},(0,0))
        later,w,fraction=partition(teams,{'a0':1000000},(1000000,0))
        self.assertGreater(later['a0'].area,initial['a0'].area*2)
        self.assertTrue(all(v>=.55/5 for v in w.values()))
        self.assertTrue(all(c.area>=.36*.55/5-1e-9 for c in later.values()))
        self.assertLessEqual(fraction,.64)
    def test_thirty_vs_twenty_has_about_double_territory(self):
        from idol_manager.ui.influence_layout import target_shares
        values=[30,20,20,20,10]
        weights=target_shares([list('abcde'),[]],dict(zip('abcde',values)),(100,100))
        self.assertGreater(weights['a']/weights['b'],2.)
    def test_equal_successes_do_not_replan_and_phase_is_pure(self):
        teams=[['a0','a1','a2'],['b0','b1','b2']]
        a,_,_=partition(teams,{},(0,0))
        b,_,_=partition(teams,{p:30 for team in teams for p in team},(90,90))
        self.assertFalse(meaningful(a,b))
        self.assertEqual(shares([0,0,0]),shares([30,30,30]))

class CollageViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.cache=ThumbnailCache(ROOT,Path(self.temp.name)/'thumb',image_size=QSize(360,480))
        self.view=BattleView(self.cache);self.view.resize(1100,650);self.view.show()
        self.addCleanup(self.cleanup)
    def cleanup(self):
        self.view.close();self.cache.close()
        self.view.deleteLater();self.cache.deleteLater()
        self.app.sendPostedEvents(None,QEvent.Type.DeferredDelete);self.app.processEvents()
    def configure(self,n,photo=False):
        people=[dict(id=f'{t}{i}',agency_id=t,name=f'출연자 {t}{i}',photo_path='assets/idols/카리나.png' if photo else '',leader=i==0) for t in ('a','b') for i in range(n)]
        self.view.configure('음악방송',[('a','SM entertainment'),('b','JYP entertainment')],people)
    def event(self,seq,person='a0',success=True):
        return Judgment(seq,person[0],person,'main','vocal',seq,0,seq,.5,.1 if success else .9,success)
    def test_regular_default_and_postseason_card_theme_are_separate(self):
        self.assertIsInstance(self.view,CollageBattleView)
        self.assertTrue(issubclass(FestivalBattleView,CardBattleView))
        self.assertFalse(issubclass(FestivalBattleView,CollageBattleView))
    def test_success_tween_pause_resume_and_no_duplicate_score(self):
        self.configure(5);initial=self.view.target_rects['a0'].area
        frame=ReplayFrame('regular',0,1,(self.event(1),))
        self.view.show_frame(frame)
        self.assertEqual(self.view.cards['a0'].successes,1)
        self.assertGreater(self.view.target_rects['a0'].area,initial)
        self.assertEqual(self.view.animation.state(),QAbstractAnimation.State.Running)
        QTest.qWait(45);self.view.pause(True)
        time_value=self.view.animation.currentTime();geometry=self.view.layout_rects
        QTest.qWait(100)
        self.assertEqual(self.view.animation.currentTime(),time_value);self.assertEqual(self.view.layout_rects,geometry)
        self.view.pause(False);QTest.qWait(400)
        self.assertNotEqual(self.view.layout_rects,self.view.target_rects)
        for _ in range(360):self.view._advance_territories(1/60)
        self.assertEqual(self.view.layout_rects,self.view.target_rects)
        self.view.show_frame(frame);self.assertEqual(self.view.cards['a0'].successes,1)
    def test_failure_does_not_penalize_area_and_equal_ticks_skip_layout(self):
        self.configure(3);rects=self.view.target_rects;replans=self.view.layout_recalculations
        self.view.show_frame(ReplayFrame('regular',0,1,(self.event(1,success=False),)))
        self.assertEqual(rects,self.view.target_rects)
        self.assertEqual(replans,self.view.layout_recalculations)
        events=tuple(self.event(i+2,f'{t}{n}') for i,(t,n) in enumerate((t,n) for t in ('a','b') for n in range(3)))
        with patch('idol_manager.ui.collage_view.partition',side_effect=AssertionError('equal weights must skip partition')):
            self.view.show_frame(ReplayFrame('regular',0,2,events))
        self.assertEqual(replans,self.view.layout_recalculations)
    def test_feather_alpha_and_prepared_sprites_reused_without_paint_io(self):
        mask=feather_mask()
        self.assertEqual(mask.pixelColor(0,0).alpha(),0)
        self.assertEqual(mask.pixelColor(64,80).alpha(),255)
        self.assertTrue(0<mask.pixelColor(6,80).alpha()<255)
        self.configure(3,photo=True)
        deadline=time.monotonic()+6
        while self.view.sprite_builds<1 and time.monotonic()<deadline:QTest.qWait(10);time.sleep(.003)
        self.assertGreater(self.view.sprite_builds,0)
        builds=self.view.sprite_builds;replans=self.view.layout_recalculations
        with patch.object(self.view._photo_cache,'get',side_effect=AssertionError('paint must not load photo')):
            for width in (700,1100,1500):
                self.view.resize(width,650);self.view.repaint();self.app.processEvents()
        self.assertEqual(self.view.sprite_builds,builds)
        self.assertEqual(self.view.layout_recalculations,replans)
        self.assertLessEqual(self.view.sprite_bytes(),48*1024*1024)
    def test_saved_1_3_5_engine_frames_final_counts_and_effects_off(self):
        for n in (1,3,5):
            self.configure(n);self.view.set_effects('off')
            result=calculate_match(match_input(count=n),random.Random(42))
            for frame in replay_frames(result):self.view.show_frame(frame)
            expected={t['agency_id']:t['total_score'] for t in result.teams}
            self.assertEqual({t.identity:int(t.total.text()) for t in self.view.teams},expected)
            for p in result.players:
                self.assertEqual(self.view.cards[p['person_id']].successes,p['base_successes']+p['leader_successes']+p['deathmatch_successes'])
            self.assertEqual(self.view.animation.state(),QAbstractAnimation.State.Stopped)
            self.assertEqual(len(self.view.target_rects),2*n)
    def test_restored_prefix_and_final_result_ignore_stale_events(self):
        self.configure(1)
        self.view.restore_progress(Counter(a0=8,b0=4),{},20,ReplayFrame('regular',0,10,()))
        self.view.show_frame(ReplayFrame('regular',0,10,(self.event(11),)))
        self.assertEqual(self.view.cards['a0'].successes,8)
        self.view.final_counts(Counter(a0=12,b0=9))
        self.view.show_frame(ReplayFrame('regular',0,30,(self.event(99),)))
        self.assertEqual(self.view.cards['a0'].successes,12)

    def test_only_territory_grows_portraits_and_names_stay_fixed(self):
        self.configure(5)
        before={i:self.view._portrait_rect(i,c,None) for i,c in self.view.target_rects.items()}
        initial_area=self.view.layout_rects['a2'].area
        for i in range(1,13):
            self.view.show_frame(ReplayFrame('regular',0,i,(self.event(i,person='a2'),)))
        self.assertEqual(self.view.layout_rects['a2'].area,initial_area)
        self.view.clear_animations()
        self.assertGreater(self.view.target_influence_areas['a2'],initial_area*3)
        for identity,cell in self.view.target_rects.items():
            self.assertEqual(self.view._portrait_rect(identity,cell,None),before[identity])

    def test_retarget_preserves_motion_and_two_second_response(self):
        self.configure(5);start=self.view.layout_rects['a0'].area
        self.view.show_frame(ReplayFrame('regular',0,1,(self.event(1),)))
        goal=self.view.target_rects['a0'].area
        for _ in range(30):self.view._advance_territories(1/60)
        area=self.view.layout_rects['a0'].area;velocity=dict(self.view._velocity)
        clock=self.view.animation.currentTime()
        self.view.show_frame(ReplayFrame('regular',0,2,(self.event(2),)))
        self.assertEqual(self.view.layout_rects['a0'].area,area)
        self.assertEqual(self.view._velocity,velocity)
        self.assertEqual(self.view.animation.currentTime(),clock)
        # Reconfigure for a stationary target; settling must be slow and monotone.
        self.configure(5);self.view.show_frame(ReplayFrame('regular',0,1,(self.event(1),)))
        history=[]
        for _ in range(120):
            self.view._advance_territories(1/60);history.append(self.view.layout_rects['a0'].area)
        self.assertGreater((history[29]-start)/(goal-start),.3)
        self.assertLess((history[29]-start)/(goal-start),.6)
        self.assertGreater((history[-1]-start)/(goal-start),.98)
        self.assertLess(history[-1],goal)
        self.assertEqual(history,sorted(history))

    def test_exact_target_and_rapid_reversals_do_not_jump(self):
        self.configure(3)
        for i in range(1,25):
            before=self.view.layout_rects
            self.view.show_frame(ReplayFrame('regular',0,i,(self.event(i,'a0' if i%2 else 'a1'),)))
            self.assertEqual(self.view.layout_rects,before)
            expected=shares([self.view.cards[f'a{j}'].successes for j in range(3)])
            self.assertEqual(tuple(self.view.weights[f'a{j}'] for j in range(3)),expected)
            self.view._advance_territories(1/30)
            self.assertLess(max(abs(self.view.layout_rects[p].area-before[p].area) for p in before),.015)

    def test_pulse_finishes_independently_from_territory(self):
        self.configure(5);self.view.show_frame(ReplayFrame('regular',0,1,(self.event(1),)))
        QTest.qWait(520)
        self.assertEqual(self.view.pulse_animation.state(),QAbstractAnimation.State.Stopped)
        self.assertEqual(self.view._pulse,1.)
        self.assertEqual(self.view.animation.state(),QAbstractAnimation.State.Running)

    def test_pixel_source_placeholder_and_close_cleanup(self):
        self.view.configure('음악방송',[('a','SM'),('b','JYP')],[dict(id='a0',agency_id='a',name='A',leader=False,photo_path='pixel:do-not-render'),dict(id='b0',agency_id='b',name='B',leader=False,photo_path='')])
        self.assertEqual(self.view._photo_cache.paths,())
        self.assertEqual(self.view.sprite_builds,0)
        self.view.show_frame(ReplayFrame('regular',0,1,(self.event(1),)))
        self.view.shutdown()
        self.assertEqual(self.view.animation.state(),QAbstractAnimation.State.Stopped)
        self.assertEqual(self.view._photo_cache.cache.pool.activeThreadCount(),0)

class CollageIntegrationTests(unittest.TestCase):
    setUpClass=classmethod(fixture.BroadcastIntegrationTests.setUpClass.__func__)
    setUp=fixture.BroadcastIntegrationTests.setUp
    def close_page(self):
        fixture.BroadcastIntegrationTests.close_page(self)
        self.page.deleteLater();self.photos.deleteLater()
        self.app.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        self.app.processEvents()

    select_own=fixture.BroadcastIntegrationTests.select_own
    wait=fixture.BroadcastIntegrationTests.wait
    dump=fixture.BroadcastIntegrationTests.dump
    play=fixture.BroadcastIntegrationTests.play
    def test_default_collage_save_reload_next_match_and_no_repeat_store(self):
        self.assertIsInstance(self.page.battle.legacy,CollageBattleView)
        result=self.play('classic');saved=self.dump()
        for _ in range(15):self.page.next_frame()
        self.page.skip();self.page.skip();self.assertEqual(self.dump(),saved)
        self.assertEqual(self.service.matches.result(result.match_id),result)
        with closing(self.service.database.connect()) as c:
            first_stats=list(c.execute('SELECT * FROM match_player_stats WHERE match_id=? ORDER BY person_id',(result.match_id,)))
            before_count=c.execute('SELECT count(*) FROM match_results').fetchone()[0]
        other=next(f for f in self.service.matches.fixtures() if not f.player_participates and not f.block_reason and f.status!='completed' and f.day_order==1)
        row=next(i for i in range(self.page.fixture_table.rowCount()) if self.page.fixture_table.item(i,0).data(Qt.ItemDataRole.UserRole)==other.id)
        self.page.fixture_table.setCurrentCell(row,0);self.page.select_fixture();self.page.start_match()
        self.wait(lambda:self.page.replaying);self.page.skip()
        self.assertEqual(self.page.current_result.match_id,other.id)
        with closing(self.service.database.connect()) as c:
            self.assertEqual(first_stats,list(c.execute('SELECT * FROM match_player_stats WHERE match_id=? ORDER BY person_id',(result.match_id,))))
            self.assertEqual(c.execute('SELECT count(*) FROM match_results').fetchone()[0],before_count+1)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
    def test_switch_restores_live_collage_not_final_state(self):
        self.play('classic')
        for _ in range(10):self.page.next_frame()
        QTest.qWait(450)
        self.assertTrue(self.page.paused)
        self.assertNotEqual(self.page.battle.legacy.layout_rects,self.page.battle.legacy.target_rects)
        saved=self.dump();counts={p:c.successes for p,c in self.page.battle.legacy.cards.items()}
        self.page.presentation.update(mode='broadcast')
        self.page.presentation.update(mode='classic')
        collage=self.page.battle.legacy
        self.assertFalse(collage.finished)
        self.assertEqual({p:c.successes for p,c in collage.cards.items()},counts)
        self.assertEqual(self.page.frame_index,10)
        self.page.skip();self.page.watch_again()
        self.assertEqual(self.page.frame_index,0)
        self.assertTrue(all(c.successes==0 for c in self.page.battle.legacy.cards.values()))
        self.page.next_frame();self.page.skip();self.assertEqual(self.dump(),saved)
