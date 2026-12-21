"""Influence is a presentation layer, never a replacement scoring rule."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from idol_manager.ui.influence_layout import anchors,target_shares,fit_bias,cells,area
from idol_manager.ui.territory_view import marked_name

class InfluenceLayoutTests(unittest.TestCase):
    def groups(self,n):return [[f'{s}{i}' for i in range(n)] for s in ('a','b')]
    def check(self,n,counts,scores):
        groups=self.groups(n);points={i:p for s,ids in enumerate(groups) for i,p in zip(ids,anchors(n,s))}
        target=target_shares(groups,counts,scores);polygons=cells(points,fit_bias(points,target))
        self.assertAlmostEqual(sum(area(p) for p in polygons.values()),1,places=6)
        self.assertTrue(all(area(p)>=0 for p in polygons.values()))
        # The approved extreme-score behavior permits defeated areas to vanish.
        # Non-extreme fixtures still require every photo's visible territory.
        if max(scores,default=0)<1000000:
            self.assertTrue(all(area(p)>.001 for p in polygons.values()))
        return {i:area(p) for i,p in polygons.items()}
    def test_small_contribution_difference_is_visibly_amplified(self):
        groups=self.groups(5);counts={i:20 for ids in groups for i in ids};counts['a0']=22
        actual=self.check(5,counts,(102,100))
        self.assertGreater(actual['a0']/actual['a1'],1.20)
    def test_team_lead_pushes_the_opponent_back_without_hiding_players(self):
        balanced=self.check(5,{},(100,100));lead=self.check(5,{},(110,100))
        self.assertGreater(sum(v for i,v in lead.items() if i.startswith('a')),sum(v for i,v in balanced.items() if i.startswith('a'))+.045)
    def test_one_three_five_players_extremes_and_determinism(self):
        for n in (1,3,5):
            first=self.check(n,{'a0':1000000},(1000000,0));self.assertEqual(first,self.check(n,{'a0':1000000},(1000000,0)))
    def test_saved_markers_are_displayed_without_editing_person(self):
        person=dict(name='테스트',leader=True,franchise=True);before=dict(person)
        self.assertEqual(marked_name(person),'★ ♥ 테스트');self.assertEqual(person,before)
        self.assertEqual(marked_name(dict(name='테스트',leader=False,franchise=True)),'♥ 테스트')
        self.assertEqual(marked_name(dict(name='테스트',leader=True)),'★ 테스트')
        self.assertEqual(marked_name(dict(name='테스트 ♥',leader=True,franchise=True)),'★ ♥ 테스트')


from tests import test_finals_festival as festival
from tests import test_photo_collage as collage

class TerritoryInteractionTests(unittest.TestCase):
    setUpClass=classmethod(collage.CollageViewTests.setUpClass.__func__)
    setUp=collage.CollageViewTests.setUp;cleanup=collage.CollageViewTests.cleanup
    configure=collage.CollageViewTests.configure;event=collage.CollageViewTests.event

    def test_background_is_not_rebuilt_on_animation_ticks(self):
        from idol_manager.match_replay import ReplayFrame
        self.configure(5)
        self.view.show_frame(ReplayFrame('regular',0,1,(self.event(1),)))
        self.view._prepare_field(force=True);builds=self.view._field.builds
        for _ in range(160):self.view._advance_territories(1/60)
        self.assertEqual(self.view._field.builds,builds)
        self.assertEqual(self.view.cards['a0'].successes,1)

    def test_caption_only_main_support_counts_and_preserves_other_scores(self):
        from idol_manager.ui.territory_view import success_caption
        self.configure(5);card=self.view.cards['a0']
        card.phase_successes.update(main=12,support=3,leader=2,deathmatch=1);card.successes=18
        self.assertEqual(success_caption(card),'주요 성공 12 · 일반 성공 3')
        self.assertEqual(card.successes,18)

    def test_missing_photos_use_neutral_colors_without_random_palette(self):
        self.configure(5)
        colors=[self.view._color(i).name() for i in self.view.cards]
        self.assertEqual(set(colors),{'#b7b1bd'})
        before={i:self.view._color(i).name() for i in self.view.cards}
        from idol_manager.match_replay import ReplayFrame
        self.view.show_frame(ReplayFrame('regular',0,1,(self.event(1),)))
        self.assertEqual(before,{i:self.view._color(i).name() for i in self.view.cards})

    def test_profile_click_tracks_photo_after_territory_movement(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        from idol_manager.match_replay import ReplayFrame
        self.configure(5);self.view.set_effects('off')
        self.view.show_frame(ReplayFrame('regular',0,1,(self.event(1),)))
        selected=[];self.view.profile_requested.connect(selected.append)
        rect=self.view._portrait_rect('a0',self.view.layout_rects['a0'],None)
        QTest.mouseClick(self.view,Qt.MouseButton.LeftButton,pos=rect.center().toPoint())
        self.assertEqual(selected,['a0'])

    def test_bias_keeps_position_and_velocity_on_new_score_and_pause(self):
        from idol_manager.match_replay import ReplayFrame
        from PySide6.QtTest import QTest
        self.configure(5)
        self.view.show_frame(ReplayFrame('regular',0,1,(self.event(1),)))
        for _ in range(20):self.view._advance_territories(1/60)
        before=dict(self.view._bias);velocity=dict(self.view._bias_velocity)
        old_goal=dict(self.view._bias_goal)
        self.view.show_frame(ReplayFrame('regular',0,2,(self.event(2),)))
        self.assertEqual(self.view._bias,before);self.assertEqual(self.view._bias_velocity,velocity)
        self.assertNotEqual(self.view._bias_goal,old_goal)
        self.view.pause(True);QTest.qWait(100);self.assertEqual(self.view._bias,before)
        self.view.pause(False)
        self.view._advance_territories(1/30)
        self.assertLess(max(abs(v-before[i]) for i,v in self.view._bias.items()),.015)

    def test_target_is_exact_and_settled_polygons_fit_it(self):
        self.configure(5)
        for side,team in enumerate(self.view.teams):
            for i,card in enumerate(team.cards):card.successes=([30,20,20,20,10] if side==0 else [20]*5)[i]
        self.view._team_scores()
        expected=target_shares([[c.person['id'] for c in t.cards] for t in self.view.teams],
                               {i:c.successes for i,c in self.view.cards.items()},self.view._scores)
        self.assertEqual(self.view.target_influence_areas,expected)
        for _ in range(360):self.view._advance_territories(1/60)
        self.assertLess(max(abs(self.view.influence_areas[i]-v) for i,v in expected.items()),.0003)

    def test_face_pixels_stay_clear_and_paint_does_not_analyze_colors_or_clip_polygons(self):
        import time
        from pathlib import Path
        from unittest.mock import patch
        from PySide6.QtGui import QImage,QColor,QPainter
        from PySide6.QtTest import QTest
        image=QImage(120,160,QImage.Format.Format_RGB32);image.fill(QColor('#bc7799'))
        p=QPainter(image);p.fillRect(25,30,70,105,QColor('#22bb66'));p.end()
        path=Path(self.temp.name)/'background_test.png';image.save(str(path))
        people=[dict(id=f'{s}0',agency_id=s,name=s,photo_path=str(path),leader=False) for s in ('a','b')]
        self.view.configure('배경색 확인',[('a','A'),('b','B')],people)
        end=time.monotonic()+4
        while len(self.view._sprite_ids)<2 and time.monotonic()<end:QTest.qWait(20)
        self.assertEqual(len(self.view._sprite_ids),2)
        self.assertEqual(self.view._color('a0'),self.view._color('b0'))
        analyses=self.view._background_colors.analyses;builds=self.view._field.builds
        with patch.object(self.view,'_path',side_effect=AssertionError('visible polygons forbidden')):
            for _ in range(4):self.view.repaint()
            result=self.view.grab().toImage()
        self.assertEqual(analyses,self.view._background_colors.analyses);self.assertEqual(builds,self.view._field.builds)
        sprite=self.view._sprites[self.view._sprite_ids['a0']]
        rect=self.view._portrait_rect('a0',self.view.layout_rects['a0'],sprite)
        pixel=result.pixelColor(rect.center().toPoint());self.assertEqual(pixel.name(),'#22bb66')

class TerritoryFinalsTests(unittest.TestCase):
    setUpClass=classmethod(festival.FestivalTests.setUpClass.__func__)
    setUp=festival.FestivalTests.setUp
    choose=festival.FestivalTests.choose;wait=festival.FestivalTests.wait;dump=festival.FestivalTests.dump

    def test_postseason_replay_effects_and_skip_do_not_rewrite_results(self):
        from PySide6.QtCore import Qt,QAbstractAnimation
        from PySide6.QtTest import QTest
        from idol_manager.ui.territory_view import TerritoryBattleView
        self.choose();page=self.page;page._intro_skipped=True
        QTest.mouseClick(page.start_button,Qt.MouseButton.LeftButton);self.wait(lambda:page.replaying)
        page.intro_timer.stop();page._festival_begin();page.timer.stop()
        stage=page.battle.legacy;self.assertIsInstance(stage,TerritoryBattleView)
        page.set_paused(False);page.timer.stop();saved=self.dump()
        for _ in range(5):page.advance_frame()
        self.assertAlmostEqual(sum(stage.influence_areas.values()),1,places=6)
        for identity,card in stage.cards.items():
            self.assertEqual(card.successes,sum(page.live_counts[(identity,p,'successes')] for p in ('main','support','leader','deathmatch')))
        stage.set_effects('off');self.assertEqual(stage.animation.state(),QAbstractAnimation.State.Stopped)
        page._festival_skip();self.assertEqual(self.dump(),saved)
        self.assertEqual(page.festival.mode,'result')
        stage.set_effects('high');page.watch_again();page.timer.stop();self.assertTrue(all(c.successes==0 for c in stage.cards.values()))
        page.skip();self.assertEqual(self.dump(),saved)

if __name__=='__main__':unittest.main()
