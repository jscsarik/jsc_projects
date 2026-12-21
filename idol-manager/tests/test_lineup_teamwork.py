"""AI must value actual team synergy without giving franchise flags a flat boost."""
from dataclasses import replace
from itertools import combinations, product
import random
import unittest

from idol_manager.condition_rules import PublicCondition, fatigue_penalty, projected_streak
from idol_manager.config import SKILLS
from idol_manager.judgments import basic_trials
from idol_manager.lineup_planning import PublicFixture, ScheduleAwareLineup, expected_team_success
from idol_manager.match_policy import ExpectedSuccessLineup
from idol_manager.match_types import MatchPlayer, MatchTeam


def player(identity, value, *, franchise=False):
    return MatchPlayer(identity, 'team', identity, 90, (value,)*8, franchise)


class TeamworkLineupTests(unittest.TestCase):
    main = ('vocal', 'dance')

    def setUp(self):
        self.anchors = (player('a',90), player('b',90))
        self.regular = player('c',60)
        self.franchise = player('d',59,franchise=True)
        self.players = (*self.anchors,self.regular,self.franchise)
        self.conditions = {p.id: PublicCondition(None,0,1,0,1,False,None,None,0) for p in self.players}

    def test_slightly_lower_individual_score_can_make_a_better_team(self):
        wanted = (*self.anchors,self.franchise)
        self.assertGreater(expected_team_success(wanted,self.main,None),
                           expected_team_success((*self.anchors,self.regular),self.main,None))
        for policy in (ScheduleAwareLineup(),ExpectedSuccessLineup()):
            self.assertEqual(policy.select(self.players,3,self.main,None),wanted)
        self.assertEqual(ScheduleAwareLineup().select_for_match(
            self.players,3,self.main,None,self.conditions,9,()),wanted)

    def test_a_weak_franchise_player_is_not_selected_just_for_the_flag(self):
        weak = replace(self.franchise,skills=(30,)*8)
        self.assertEqual(ScheduleAwareLineup().select((*self.anchors,self.regular,weak),3,self.main,None),
                         (*self.anchors,self.regular))

    def test_teamwork_requires_three_and_caps_at_forty_five_percent(self):
        for count in (1,2,3,4,5):
            team = tuple(player(str(i),100,franchise=True) for i in range(count))
            bonus = 0 if count<3 else 60*min(.45,.15*count)
            self.assertAlmostEqual(expected_team_success(team,self.main,None),60*count+bonus)

    def test_fatigue_reduces_both_individual_and_teamwork_success(self):
        tired = replace(self.franchise,skills=(90,)*8)
        conditions = dict(self.conditions)
        conditions[tired.id] = PublicCondition(8,6,7,.5,1,False,None,None,0)
        self.assertEqual(ScheduleAwareLineup().select_for_match(
            (*self.anchors,self.regular,tired),3,self.main,None,conditions,9,()),
            (*self.anchors,self.regular))
        team = (*self.anchors,tired)
        base = 54+54+27
        bonus = 60*.9*.9*.45*.15
        self.assertAlmostEqual(expected_team_success(team,self.main,None,{tired.id:.5}),base+bonus)

    def test_main_trials_share_skill_but_random_trials_choose_independently(self):
        team = (
            MatchPlayer('a','team','a',90,(100,0,0,0,0,0,0,0),True),
            MatchPlayer('b','team','b',90,(0,100,0,0,0,0,0,0)),
            player('c',100),
        )
        # Main rounds never all succeed; random rounds can choose different skills.
        base = 18.75+18.75+60
        self.assertAlmostEqual(expected_team_success(team,self.main,None),base+30*.125*.125*.15)

    def test_prediction_matches_real_engine_teamwork(self):
        players = (*self.anchors,self.franchise)
        probabilities = {p.id: dict(zip(SKILLS,(v/100 for v in p.skills))) for p in players}
        team = MatchTeam('team',players,None,players[0].id)
        rng = random.Random(972)
        scores = [basic_trials((team,),self.main,probabilities,rng,[],60,
                              support_pool=SKILLS,teamwork=[])['team'] for _ in range(2000)]
        self.assertAlmostEqual(sum(scores)/len(scores),expected_team_success(players,self.main,None),delta=.5)

    def test_selection_is_deterministic_and_does_not_depend_on_input_order(self):
        policy = ScheduleAwareLineup()
        expected = policy.select(self.players,3,self.main,None)
        self.assertEqual(policy.select(tuple(reversed(self.players)),3,self.main,None),expected)

    def test_weekly_teamwork_plan_matches_exhaustive_small_roster_search(self):
        conditions = {p.id: PublicCondition(8,2,3,.1,1,False,None,None,0) for p in self.players}
        future = (PublicFixture(10,('rap','intelligence'),3),PublicFixture(11,self.main,3))
        choices = tuple(combinations(range(4),3))
        def rank(plan):
            last = {p.id: conditions[p.id].last_day for p in self.players}
            runs = {p.id: conditions[p.id].streak for p in self.players}
            total = 0
            for selected, fixture in zip(plan,(PublicFixture(9,self.main,3),*future)):
                team = tuple(self.players[i] for i in selected)
                penalties = {}
                for p in team:
                    runs[p.id] = projected_streak(last[p.id],runs[p.id],fixture.absolute_day)
                    last[p.id] = fixture.absolute_day
                    penalties[p.id] = fatigue_penalty(runs[p.id])
                total += expected_team_success(team,fixture.main_skills,None,penalties)
            return (round(total,10),sum(self.players[i].health for i in plan[0]),tuple(-i for i in plan[0]))
        best = max(product(choices,repeat=3),key=rank)
        actual = ScheduleAwareLineup().select_for_match(self.players,3,self.main,None,conditions,9,future)
        self.assertEqual(actual,tuple(self.players[i] for i in best[0]))


if __name__ == '__main__':
    unittest.main()
