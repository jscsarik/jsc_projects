"""Replaceable current-ability team composition policy, with no DB access."""
from itertools import combinations
from dataclasses import replace
from heapq import nlargest
from typing import Protocol, Sequence

from .squad_types import SquadMember, SquadPlan


class SquadPolicy(Protocol):
    def plan(self, members: Sequence[SquadMember]) -> SquadPlan: ...


class CoverageSquadPolicy:
    """Score quality + eight-skill coverage + health, evaluating all 16C5 teams."""
    def plan(self, members: Sequence[SquadMember]) -> SquadPlan:
        if not 5<=len(members)<=16 or len({member.id for member in members})!=len(members):
            raise ValueError("AI 최초 편성에는 중복 없는 프로 선수 5~16명이 필요합니다.")
        ordered = sorted(members,key=lambda member:member.id)

        def score(team):
            quality = sum(member.average for member in team) / 5
            coverage = sum(max(values) for values in zip(*(member.skill_values for member in team))) / 8
            health = sum(member.health for member in team) / 5
            age = sum(member.age for member in team) / 5
            return (0.60*quality + 0.35*coverage + 0.05*health,health,-age)

        first = max(combinations(ordered,5),key=score)
        ids = tuple(member.id for member in first)
        second = [member for member in ordered if member.id not in ids]
        def leader(team):
            return max(team,key=lambda member:(member.leadership,member.health,-member.age,member.id)).id if team else None
        return SquadPlan(ids,leader(first),leader(second))

    def plan_week(self,members,fixtures,conditions,*,franchises=(),appearance_priority=None):
        """Shortlist five-player squads on public fixtures, then simulate rotation.

        The broad pass scores every 16C5 squad; the final eight are evaluated
        with the same fatigue/teamwork-aware lineup policy used by matches.
        """
        from .lineup_planning import ScheduleAwareLineup,expected_success,expected_team_success
        from .match_types import MatchPlayer
        from .condition_rules import projected_streak,fatigue_penalty
        members=tuple(sorted(members,key=lambda p:p.id));fixtures=tuple(fixtures)
        if not fixtures:return self.plan(members)
        if not 5<=len(members)<=16 or len({p.id for p in members})!=len(members):
            raise ValueError('주간 AI 편성에는 중복 없는 프로 선수 5~16명이 필요합니다.')
        players=tuple(MatchPlayer(p.id,'weekly',p.name,p.health,p.skill_values,p.id in franchises) for p in members)
        def available(i,fixture):
            condition=conditions[players[i].id]
            return not condition.injured or (condition.recovery_day is not None and condition.recovery_day<=fixture.absolute_day)
        bases=tuple(tuple(expected_success(p,f.main_skills,0,None) for p in players) for f in fixtures)
        def leader(indices):
            return max(indices,key=lambda i:(members[i].leadership,members[i].health,-members[i].age,members[i].id))
        def broad(indices):
            head=leader(indices);score=0
            for f,base in zip(fixtures,bases):
                values=[base[i]+(2*members[i].leadership/100 if i==head else 0) for i in indices if available(i,f)]
                score+=sum(sorted(values,reverse=True)[:f.participants])
            score+=sum((appearance_priority or {}).get(members[i].id,0) for i in indices)
            return (score,sum(members[i].health for i in indices),tuple(-i for i in indices))
        shortlist=nlargest(8,combinations(range(len(members)),5),key=broad)
        # Keep both the general-purpose plan and the current five: a team with
        # strong chemistry can beat the raw-score shortlist.
        baselines=(set(self.plan(members).first_team_ids),{p.id for p in members if p.squad=='first_team'})
        for baseline in baselines:
            incumbent=tuple(i for i,p in enumerate(members) if p.id in baseline)
            if len(incumbent)==5 and incumbent not in shortlist:shortlist.append(incumbent)
        policy=ScheduleAwareLineup()
        def detailed(indices):
            head=players[leader(indices)].id;states=dict(conditions);total=0
            for step,f in enumerate(fixtures):
                eligible=tuple(players[i] for i in indices if available(i,f))
                chosen=policy.select_for_match(eligible,f.participants,f.main_skills,head,states,f.absolute_day,fixtures[step+1:],appearance_priority=appearance_priority)
                penalties={}
                for p in chosen:
                    old=states[p.id];run=projected_streak(old.last_day,old.streak,f.absolute_day)
                    penalties[p.id]=fatigue_penalty(run)
                    states[p.id]=replace(old,last_day=f.absolute_day,streak=run)
                total+=expected_team_success(chosen,f.main_skills,head,penalties)
            total+=sum((appearance_priority or {}).get(members[i].id,0) for i in indices)
            return (round(total,10),*broad(indices)[1:])
        first=max(shortlist,key=detailed);second=tuple(i for i in range(len(members)) if i not in first)
        return SquadPlan(tuple(members[i].id for i in first),members[leader(first)].id,
                         members[leader(second)].id if second else None)
