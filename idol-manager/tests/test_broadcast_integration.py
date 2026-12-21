"""Presentation integration checks: disposable DB copies only."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from collections import Counter
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import random,tempfile,time,unittest
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings,QSize,QAbstractAnimation,Qt
from PySide6.QtTest import QTest
from idol_manager.ui.match_page import MatchPage
from idol_manager.ui.thumbnails import ThumbnailCache
from idol_manager.ui.broadcast_settings import BattlePresentationSettings
from idol_manager.ui.broadcast_replay import adapt_recording,BroadcastDirector
from idol_manager.match_engine import calculate_match
from idol_manager.match_replay import replay_frames
from idol_manager.service import GameService
from tests.test_match_engine import match_input
from tests import test_match_ui as fixture
copy_db=fixture.copy_db

class BroadcastAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def adapted(self,result):
        people=[dict(id=p['person_id'],agency_id=p['agency_id'],name=p['person_id']) for p in result.players]
        return adapt_recording('음악방송',[('a','SM entertainment'),('b','JYP entertainment')],people,result,replay_frames(result))
    def test_leader_teamwork_and_deathmatch_snapshots_match_engine(self):
        sources=[match_input(count=5)]
        original=match_input(count=5)
        sources.append(replace(original,teams=tuple(replace(t,players=tuple(replace(p,franchise=True) for p in t.players)) for t in original.teams)))
        death=None
        for seed in range(60):
            result=calculate_match(match_input(),random.Random(seed))
            if result.resolution=='deathmatch':death=result;break
        self.assertIsNotNone(death)
        results=[calculate_match(s,random.Random(4)) for s in sources]+[death]
        self.assertTrue(results[1].teamwork)
        for result in results:
            rec=self.adapted(result)
            self.assertEqual(rec.final_scores,tuple(t['total_score'] for t in result.teams))
            self.assertEqual((rec.frames[-1].score_a,rec.frames[-1].score_b),rec.final_scores)
            self.assertEqual(rec.winner_id,result.winner_id)
            self.assertEqual(len(BroadcastDirector(rec).shots),len(replay_frames(result)))
    def test_preferences_default_restart_and_corrupt_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'battle_presentation.ini'
            p=BattlePresentationSettings(path)
            self.assertEqual(p.value('mode'),'classic')
            p.update(mode='broadcast',intensity='off',speed='fast')
            p2=BattlePresentationSettings(path)
            self.assertEqual((p2.value('mode'),p2.value('intensity'),p2.value('speed')),('broadcast','off','fast'))
            p2.settings.setValue('battle/mode','bad');p2.settings.sync()
            self.assertEqual(p2.value('mode'),'classic')

class BroadcastIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        fixture.MatchUITests.setUpClass.__func__(cls)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='broadcast_qa_')
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'copy.sqlite3'
        copy_db(self.wednesday,self.path)
        self.service=GameService(self.base,database_path=self.path)
        self.service.matches.seed_factory=lambda:42
        with closing(self.service.database.connect()) as c,c:
            row=c.execute("SELECT m.season,m.week,m.weekday FROM scheduled_matches m JOIN match_participants p ON p.match_id=m.id WHERE p.agency_id='ador' AND m.day_order=1 AND m.content_id='content-01' ORDER BY m.season,m.match_order LIMIT 1").fetchone()
            if row is None:row=c.execute("SELECT season,week,weekday FROM scheduled_matches WHERE day_order=1 ORDER BY match_order LIMIT 1").fetchone()
            day=self.service.database.regular_day(*row)
            c.execute('UPDATE game_clock SET absolute_day=?',(day,))
        self.service.calendar.ensure_current_schedule()
        self.photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'thumbs',image_size=QSize(88,104),database=self.service.database)
        self.page=MatchPage(self.service,self.photos)
        self.page.resize(1100,900);self.page.show()
        self.addCleanup(self.close_page)
        self.select_own()
    def close_page(self):
        self.page.shutdown();self.page.close();self.photos.close()
        self.app.processEvents()
    def select_own(self):
        f=next(f for f in self.service.matches.fixtures() if f.player_participates and f.day_order==1)
        row=next(i for i in range(self.page.fixture_table.rowCount()) if self.page.fixture_table.item(i,0).data(Qt.ItemDataRole.UserRole)==f.id)
        self.page.fixture_table.setCurrentCell(row,0);self.page.select_fixture()
        for i in range(self.page.selection.selection_count):
            self.page.lineup_table.item(i,0).setCheckState(Qt.CheckState.Checked)
        self.assertTrue(self.page.start_button.isEnabled(),self.page.selection_hint.text())
    def wait(self,predicate):
        end=time.monotonic()+15
        while not predicate() and time.monotonic()<end:
            QTest.qWait(10);time.sleep(.003)
        self.assertTrue(predicate(),self.page.notice.text())
    def dump(self):
        with closing(self.service.database.connect()) as c:return list(c.iterdump())
    def play(self,mode='broadcast'):
        self.page.presentation.update(mode=mode,speed='manual')
        self.page.start_match()
        self.wait(lambda:self.page.replaying)
        return self.page.current_result
    def test_same_engine_result_both_modes_and_records_unchanged_on_all_controls(self):
        notifications=[]
        self.page.state_changed.connect(lambda:notifications.append(True))
        with patch.object(self.service.matches,'play',wraps=self.service.matches.play) as play:
            result=self.play('classic')
            saved=self.dump()
            for _ in range(8):self.page.next_frame()
            scores=dict(self.page.live_scores);index=self.page.frame_index
            self.page.presentation.update(mode='broadcast')
            self.assertTrue(self.page.battle.broadcasting,self.page.battle.error)
            self.assertEqual(self.page.battle.canvas.scores,tuple(scores[a['id']] for a in self.page.battle.recording.agencies))
            for mode in ('classic','broadcast','classic','broadcast'):
                self.page.presentation.update(mode=mode,intensity='off')
                self.assertEqual(self.page.frame_index,index)
                self.assertEqual(dict(self.page.live_scores),scores)
            for speed in ('fast','slow','normal','manual'):
                self.page.presentation.update(speed=speed)
                self.assertEqual(self.page.frame_index,index)
            self.page.set_paused(True);QTest.qWait(100)
            self.assertEqual(self.page.frame_index,index)
            self.page.skip();self.page.skip()
            self.assertEqual(self.page.live_scores,Counter({t['agency_id']:t['total_score'] for t in result.teams}))
            self.assertFalse(self.page.timer.isActive())
            self.assertEqual(self.page.battle.canvas.animation.state(),QAbstractAnimation.State.Stopped)
            self.assertTrue(self.page.broadcast_result.isVisible())
            self.assertEqual(len(notifications),1)
            self.page.watch_again()
            self.assertTrue(self.page.replaying)
            self.page.skip()
            self.assertEqual(play.call_count,1)
            self.assertEqual(len(notifications),1)
            self.assertEqual(saved,self.dump())
        restarted=GameService(self.base,database_path=self.path)
        self.assertEqual(restarted.matches.result(result.match_id),result)
        with closing(restarted.database.connect()) as c:
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
    def test_missing_photos_effects_off_and_repeated_frame_idempotence(self):
        result=self.play()
        host=self.page.battle
        content,agencies,people,teamwork=host.saved_configuration
        host.configure(content,agencies,[dict(p,photo_path='missing-photo.png') for p in people],teamwork)
        host.bind_result(result,self.page.frames)
        self.page.presentation.update(intensity='off')
        frame=self.page.frames[0]
        host.show_frame(frame);score=host.canvas.scores
        host.show_frame(frame)
        self.assertEqual(host.canvas.scores,score)
        self.assertEqual(host.cursor,1)
        self.assertEqual(host.canvas.animation.state(),QAbstractAnimation.State.Stopped)
        self.page.skip()
        self.assertFalse(self.page.timer.isActive())
    def test_render_failure_falls_back_and_replay_can_finish(self):
        self.play()
        host=self.page.battle
        saved=self.dump()
        with patch.object(host.canvas,'show_shot',side_effect=RuntimeError('QA rendering failure')):
            self.page.next_frame()
        self.assertFalse(host.broadcasting)
        self.assertIs(host.stack.currentWidget(),host.legacy)
        self.page.skip()
        self.assertEqual(saved,self.dump())
