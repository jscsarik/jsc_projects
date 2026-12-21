"""Schedule and roster-needs decisions, using disposable game databases only."""
from contextlib import closing,contextmanager
from dataclasses import replace
import json
import sqlite3
import unittest
from unittest.mock import patch

from idol_manager.condition_rules import PublicCondition
from idol_manager.config import SKILLS
from idol_manager.lineup_planning import PublicFixture
from idol_manager.recruitment_policy import rank_recruits
from idol_manager.squad_policy import CoverageSquadPolicy
from idol_manager.squad_types import SquadMember
from idol_manager.weekly_roster import public_week,replan
from tests import test_season30 as fixture


def member(identity,values):
    return SquadMember(identity,identity,'',20,'second_team',sum(values)/8,90,*values)


def recruit(identity,values,*,role='fa',age=20):
    return dict(id=identity,skills=values,age=age,career_status=role,exact=True,ranges=None,
                injured=False,health=90,annual=30000000,remaining_seasons=1)


class WeeklyDecisionTests(unittest.TestCase):
    def test_weekly_content_changes_the_five_player_roster(self):
        anchors=[member(str(i),[80]*8) for i in range(4)]
        balanced=member('balanced',[70]*8)
        specialist=member('specialist',[100,100,35,35,35,35,35,35])
        players=(*anchors,balanced,specialist)
        conditions={p.id:PublicCondition(None,0,1,0,1,False,None,None,0) for p in players}
        policy=CoverageSquadPolicy()
        music=policy.plan_week(players,[PublicFixture(9,('vocal','dance'),5)],conditions)
        other=policy.plan_week(players,[PublicFixture(9,('rap','intelligence'),5)],conditions)
        self.assertIn(specialist.id,music.first_team_ids)
        self.assertNotIn(balanced.id,music.first_team_ids)
        self.assertIn(balanced.id,other.first_team_ids)
        self.assertNotIn(specialist.id,other.first_team_ids)

    def test_injury_recovery_is_considered_on_the_actual_fixture_day(self):
        players=tuple(member(str(i),[90-i]*8) for i in range(6))
        conditions={p.id:PublicCondition(None,0,1,0,1,False,None,None,0) for p in players}
        conditions['0']=replace(conditions['0'],injured=True,recovery_day=16)
        policy=CoverageSquadPolicy()
        self.assertNotIn('0',policy.plan_week(players,[PublicFixture(9,('vocal','dance'),5)],conditions).first_team_ids)
        conditions['0']=replace(conditions['0'],recovery_day=8)
        self.assertIn('0',policy.plan_week(players,[PublicFixture(9,('vocal','dance'),5)],conditions).first_team_ids)

    def test_recruit_fills_weakness_even_with_lower_average(self):
        own=[recruit(str(i),[90]*6+[20,20],role='first_team') for i in range(5)]
        redundant=recruit('redundant',[95]*6+[20,20])
        cover=recruit('cover',[60]*6+[85,85])
        self.assertLess(sum(cover['skills']),sum(redundant['skills']))
        self.assertEqual(rank_recruits([redundant,cover],own)[0]['id'],'cover')
        trainees=[recruit('trainee',[100]*8,role='trainee')]
        self.assertEqual(rank_recruits([redundant,cover],own+trainees)[0]['id'],'cover')

    def test_reserve_depth_changes_which_recruit_is_needed(self):
        own=[recruit(str(i),[90]*6+[20,20],role='first_team') for i in range(5)]
        candidates=[recruit('redundant',[95]*6+[20,20]),recruit('cover',[60]*6+[85,85])]
        own.extend(recruit('reserve'+str(i),[60]*6+[95,95],role='second_team') for i in range(2))
        self.assertEqual(rank_recruits(candidates,own)[0]['id'],'redundant')

    def test_an_existing_team_with_strong_chemistry_is_not_lost_to_the_shortlist(self):
        first=tuple(replace(member('first'+str(i),[84]*8),squad='first_team') for i in range(5))
        reserves=tuple(member('reserve'+str(i),[85]*8) for i in range(8))
        players=first+reserves
        conditions={p.id:PublicCondition(None,0,1,0,1,False,None,None,0) for p in players}
        plan=CoverageSquadPolicy().plan_week(players,[PublicFixture(9,('vocal','dance'),5)],conditions,
                                            franchises={p.id for p in first[:3]})
        self.assertEqual(set(plan.first_team_ids),{p.id for p in first})


class WeeklyIntegrationTests(unittest.TestCase):
    setUpClass=classmethod(fixture.Season30Tests.setUpClass.__func__)
    setUp=fixture.Season30Tests.setUp
    rows=fixture.Season30Tests.rows
    day=fixture.Season30Tests.day

    def prepare_week(self):
        self.day(7)
        with closing(self.db.connect()) as c,c:
            first=[r[0] for r in c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='jyp' AND career_status='first_team' ORDER BY person_id")]
            specialist=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='jyp' AND career_status='second_team' ORDER BY person_id LIMIT 1").fetchone()[0]
            own=[r[0] for r in c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='jyp'")]
            c.executemany('UPDATE abilities SET potential=100,value=10 WHERE person_id=?',[(p,) for p in own])
            c.executemany('UPDATE idols SET average=10 WHERE person_id=?',[(p,) for p in own])
            for index,p in enumerate(first):
                value=80 if index<4 else 70
                c.execute('UPDATE abilities SET value=? WHERE person_id=?',(value,p))
                c.execute('UPDATE idols SET average=? WHERE person_id=?',(value,p))
            c.execute("UPDATE abilities SET value=CASE WHEN skill IN ('vocal','dance') THEN 100 ELSE 35 END WHERE person_id=?",(specialist,))
            c.execute('UPDATE idols SET average=51.25 WHERE person_id=?',(specialist,))
            c.executemany('UPDATE player_conditions SET injured=0,return_not_before=NULL WHERE person_id=?',[(p,) for p in own])
            # Install a synthetic week only in this disposable fixture, restoring
            # the normal immutable-schedule guard immediately afterwards.
            guard=c.execute("SELECT sql FROM sqlite_master WHERE name='immutable_match_schedule'").fetchone()[0]
            c.execute('DROP TRIGGER immutable_match_schedule')
            c.execute('''UPDATE scheduled_matches SET main_abilities_json='["보컬","댄스"]',participants_min=5,participants_max=5
                WHERE season=1 AND week=1 AND id IN(SELECT match_id FROM match_participants WHERE agency_id='jyp')''')
            c.execute(guard)
        return specialist

    def test_weekly_change_uses_public_data_and_preserves_player_and_funds(self):
        specialist=self.prepare_week()
        player=self.rows("SELECT * FROM roster_memberships WHERE agency_id='ador'")
        funds=self.rows('SELECT id,funds_krw FROM agencies ORDER BY id')
        with closing(self.db.connect()) as c,c:
            c.set_authorizer(lambda a,t,col,*_:sqlite3.SQLITE_DENY if a==sqlite3.SQLITE_READ and col in ('potential','archetype') else sqlite3.SQLITE_OK)
            self.assertTrue(replan(c,'jyp'))
            self.assertFalse(replan(c,'ador'))
            self.assertFalse(replan(c,'jyp'))
        self.assertEqual(self.rows('SELECT career_status FROM roster_memberships WHERE person_id=?',(specialist,)),[('first_team',)])
        self.assertEqual(player,self.rows("SELECT * FROM roster_memberships WHERE agency_id='ador'"))
        self.assertEqual(funds,self.rows('SELECT id,funds_krw FROM agencies ORDER BY id'))
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])

    def test_return_restriction_and_monday_gate_are_preserved(self):
        specialist=self.prepare_week()
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE player_conditions SET return_not_before=21 WHERE person_id=?',(specialist,))
            replan(c,'jyp')
        self.assertEqual(self.rows('SELECT career_status FROM roster_memberships WHERE person_id=?',(specialist,)),[('second_team',)])
        self.day(8)
        before=self.rows('SELECT * FROM roster_memberships ORDER BY person_id')
        with closing(self.db.connect()) as c,c:self.assertFalse(replan(c,'jyp'))
        self.assertEqual(before,self.rows('SELECT * FROM roster_memberships ORDER BY person_id'))

    def test_only_current_week_and_published_participant_ranges_are_used(self):
        self.prepare_week()
        with closing(self.db.connect()) as c,c:
            guard=c.execute("SELECT sql FROM sqlite_master WHERE name='immutable_match_schedule'").fetchone()[0]
            c.execute('DROP TRIGGER immutable_match_schedule')
            c.execute('UPDATE scheduled_matches SET participants_min=3,participants_max=5 WHERE week=1')
            c.execute(guard)
            before=public_week(c,'jyp')
            c.execute('UPDATE scheduled_matches SET required_participants=participants_min WHERE week=2')
            c.execute('UPDATE scheduled_matches SET required_participants=3 WHERE week=1')
            self.assertEqual(before,public_week(c,'jyp'))
            self.assertTrue(before)
            self.assertTrue(all(f.participants==4 and f.main_skills==('vocal','dance') for f in before))

    def test_regular_market_worker_actually_runs_weekly_planning(self):
        specialist=self.prepare_week()
        from idol_manager.market_service import process_market
        with closing(self.db.connect()) as c,c:
            c.execute('DELETE FROM market_days WHERE absolute_day=7')
            process_market(c,7)
        self.assertEqual(self.rows('SELECT career_status FROM roster_memberships WHERE person_id=?',(specialist,)),[('first_team',)])
        snapshot=self.rows('SELECT * FROM roster_memberships ORDER BY person_id')
        with closing(self.db.connect()) as c,c:process_market(c,7)
        self.assertEqual(snapshot,self.rows('SELECT * FROM roster_memberships ORDER BY person_id'))

    def fa_inputs(self):
        self.day(7)
        outgoing=next(p for p in self.service.market.public_people(agency='jyp') if p['career_status']=='second_team')
        self.service.market.release('jyp',outgoing['id'],'immediate',request_id='test-fa-room')
        from idol_manager import market_service as market
        with closing(self.db.connect()) as c:
            candidates=[dict(p) for p in market.public_people(c,available=True) if p['age']>=17 and p['id']!=outgoing['id']][:2]
            own=[dict(p,skills=[90]*6+[20,20],exact=True) for p in market.public_people(c,agency='jyp')]
        redundant=dict(candidates[0],skills=[95]*6+[20,20],exact=True)
        cover=dict(candidates[1],skills=[60]*6+[85,85],exact=True)
        original=market.public_people
        def projection(c,*,agency=None,available=False,**kwargs):
            if available:return (redundant,cover)
            if agency=='jyp':return own
            return original(c,agency=agency,available=available,**kwargs)
        return market,redundant,cover,projection

    def test_fa_contract_uses_needs_ranking_through_normal_contract_api(self):
        market,redundant,cover,projection=self.fa_inputs()
        with closing(self.db.connect()) as c,c:
            class Bound(market.MarketService):
                @contextmanager
                def write(self):yield c
            with patch.object(market,'public_people',side_effect=projection):
                market.ai_fa_replacement(c,Bound(None,seed_factory=lambda:1),'jyp',7)
        self.assertEqual(self.rows('SELECT agency_id FROM roster_memberships WHERE person_id=?',(cover['id'],)),[('jyp',)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM market_offers o JOIN market_negotiations n ON n.id=o.negotiation_id WHERE n.purpose='fa' AND n.agency_id='jyp'"),[(1,)])
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])

    def test_unaffordable_fa_is_skipped_without_leaving_an_open_negotiation(self):
        market,redundant,cover,projection=self.fa_inputs()
        cover['market']=100000000000
        with closing(self.db.connect()) as c,c:
            class Bound(market.MarketService):
                @contextmanager
                def write(self):yield c
            with patch.object(market,'public_people',side_effect=projection):
                market.ai_fa_replacement(c,Bound(None,seed_factory=lambda:1),'jyp',7)
        self.assertEqual(self.rows('SELECT agency_id FROM roster_memberships WHERE person_id=?',(redundant['id'],)),[('jyp',)])
        self.assertEqual(self.rows('SELECT COUNT(*) FROM market_negotiations WHERE person_id=?',(cover['id'],)),[(0,)])

    def test_fa_debt_guard_rejects_every_candidate_without_writes(self):
        market,_,_,projection=self.fa_inputs()
        with closing(self.db.connect()) as c,c:
            from idol_manager.finance_service import begin,obligation
            c.execute("UPDATE agencies SET funds_krw=0 WHERE id='jyp'")
            settlement=begin(c,'jyp',7,'weekly')
            obligation(c,settlement,'test-expense',10000)
            before=list(c.iterdump())
            class Bound(market.MarketService):
                @contextmanager
                def write(self):yield c
            with patch.object(market,'public_people',side_effect=projection):
                market.ai_fa_replacement(c,Bound(None),'jyp',7)
            self.assertEqual(before,list(c.iterdump()))

    def test_offseason_bidding_uses_needs_ranking(self):
        market,redundant,cover,projection=self.fa_inputs()
        self.day(205)
        with closing(self.db.connect()) as c,c:
            with patch.object(market,'public_people',side_effect=projection),patch.object(market,'renewal_window',return_value=False):
                market.ai_market_day(c,205)
        bid=self.rows("SELECT a.person_id FROM market_auctions a JOIN market_bids b ON b.auction_id=a.id WHERE b.agency_id='jyp'")
        self.assertEqual(bid,[(cover['id'],)])
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])

    def test_offseason_bid_can_fall_back_to_an_affordable_candidate(self):
        market,redundant,cover,projection=self.fa_inputs()
        cover['market']=100000000000
        self.day(205)
        with closing(self.db.connect()) as c,c:
            with patch.object(market,'public_people',side_effect=projection),patch.object(market,'renewal_window',return_value=False):
                market.ai_market_day(c,205)
        self.assertEqual(self.rows("SELECT a.person_id FROM market_auctions a JOIN market_bids b ON b.auction_id=a.id WHERE b.agency_id='jyp'"),[(redundant['id'],)])


if __name__=='__main__':unittest.main()
