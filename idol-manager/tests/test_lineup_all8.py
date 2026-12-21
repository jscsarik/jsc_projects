"""Regression coverage for the current all-eight regular-match policy."""
import random
import unittest

from idol_manager.condition_rules import PublicCondition
from idol_manager.config import SKILLS
from idol_manager.judgments import basic_trials
from idol_manager.lineup_planning import ScheduleAwareLineup, expected_success
from idol_manager.match_policy import ExpectedSuccessLineup
from idol_manager.match_types import MatchPlayer, MatchTeam


class AllEightLineupTests(unittest.TestCase):
    main = ('vocal', 'dance')

    def setUp(self):
        self.specialist = MatchPlayer('specialist', 'a', 'Specialist', 90, (90,90,20,20,20,20,20,20))
        self.balanced = MatchPlayer('balanced', 'b', 'Balanced', 90, (60,)*8)
        self.players = (self.specialist, self.balanced)

    def test_both_policies_choose_the_higher_scoring_specialist(self):
        self.assertAlmostEqual(expected_success(self.specialist, self.main, 0, None), 38.25)
        self.assertAlmostEqual(expected_success(self.balanced, self.main, 0, None), 36)
        for policy in (ScheduleAwareLineup(), ExpectedSuccessLineup()):
            with self.subTest(policy=type(policy).__name__):
                self.assertEqual(policy.select(self.players, 1, self.main, None), (self.specialist,))

    def test_schedule_search_uses_the_same_corrected_ranking(self):
        conditions = {p.id: PublicCondition(None,0,1,0,1,False,None,None,0) for p in self.players}
        selected = ScheduleAwareLineup().select_for_match(self.players,1,self.main,None,conditions,9,())
        self.assertEqual(selected, (self.specialist,))

    def test_fatigue_can_still_make_the_balanced_player_preferable(self):
        conditions = {
            self.specialist.id: PublicCondition(8,3,4,.2,1,False,None,None,0),
            self.balanced.id: PublicCondition(None,0,1,0,1,False,None,None,0),
        }
        selected = ScheduleAwareLineup().select_for_match(self.players,1,self.main,None,conditions,9,())
        self.assertEqual(selected, (self.balanced,))

    def test_leader_bonus_and_fatigue_are_still_applied_together(self):
        self.assertAlmostEqual(expected_success(self.balanced,self.main,.2,self.balanced.id), 37.2*.8)

    def test_actual_engine_trials_agree_with_policy_expectations(self):
        teams = tuple(MatchTeam(p.agency_id,(p,),None,p.id) for p in self.players)
        probabilities = {p.id: dict(zip(SKILLS,(v/100 for v in p.skills))) for p in self.players}
        totals = {p.agency_id: 0 for p in self.players}
        rng = random.Random(731)
        for _ in range(2000):
            scores = basic_trials(teams,self.main,probabilities,rng,[],60,support_pool=SKILLS)
            for agency, score in scores.items():
                totals[agency] += score
        for p in self.players:
            self.assertAlmostEqual(totals[p.agency_id]/2000,expected_success(p,self.main,0,None),delta=.4)
        self.assertGreater(totals['a'],totals['b'])


if __name__ == '__main__':
    unittest.main()
