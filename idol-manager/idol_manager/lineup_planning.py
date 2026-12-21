"""Small deterministic beam search over this week's public fixtures only."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from math import prod
from typing import Protocol

from .config import SKILLS
from .condition_rules import projected_streak,fatigue_penalty


@dataclass(frozen=True)
class PublicFixture:
    absolute_day: int
    main_skills: tuple[str,...]
    participants: int


class WeeklyRosterPlanner(Protocol):
    """Future Monday optimizer interface; no implementation added in this stage."""
    def plan(self,public_members,public_schedule):...


def expected_success(player,main_skills,penalty,leader_id):
    base=30*sum(player.value(s) for s in main_skills)/len(main_skills)
    # Regular and postseason random trials sample all eight skills, including main skills.
    base+=30*sum(player.value(s) for s in SKILLS)/len(SKILLS)
    if player.id==leader_id:base+=2*player.value('leadership')
    return base/100*(1-penalty)


def _expected_teamwork(players,main_skills):
    """Expected bonus before fatigue, following judgments.basic_trials exactly."""
    count=sum(p.franchise for p in players)
    if len(players)<3 or not count:return 0.0
    main=sum(prod(p.value(s)/100 for p in players) for s in main_skills)/len(main_skills)
    # Each player draws their own random skill; multiply individual means.
    support=prod(sum(p.value(s) for s in SKILLS)/(100*len(SKILLS)) for p in players)
    return 30*(main+support)*min(45,count*15)/100


def expected_team_success(players,main_skills,leader_id,penalties=None):
    players=tuple(players);penalties=penalties or {}
    base=sum(expected_success(p,main_skills,penalties.get(p.id,0),leader_id) for p in players)
    bonus=_expected_teamwork(players,main_skills)*prod(1-penalties.get(p.id,0) for p in players)
    return base+bonus


class ScheduleAwareLineup:
    beam_width=32

    def select(self,players,required,main_skills,leader_id):
        players=tuple(sorted(players,key=lambda p:p.id))
        count=min(required,len(players))
        if count<3 or not any(p.franchise for p in players):
            return tuple(sorted(players,key=lambda p:(-expected_success(p,main_skills,0,leader_id),-p.health,p.id))[:required])
        def rank(selected):
            team=tuple(players[i] for i in selected)
            return (round(expected_team_success(team,main_skills,leader_id),10),
                    sum(p.health for p in team),tuple(-i for i in selected))
        selected=max(combinations(range(len(players)),count),key=rank)
        return tuple(players[i] for i in selected)

    def select_for_match(self,players,required,main_skills,leader_id,conditions,day,future,*,appearance_priority=None):
        players=tuple(sorted(players,key=lambda p:p.id))
        if not players:return ()
        last=tuple(conditions[p.id].last_day for p in players)
        streak=tuple(conditions[p.id].streak for p in players)
        # score,last_days,streaks,first_selection. No RNG, PA or opponent lineup.
        beam=[(0.0,last,streak,())]
        fixtures=(PublicFixture(day,main_skills,required),*future)
        base_scores=tuple(tuple(expected_success(p,f.main_skills,0,leader_id) for p in players) for f in fixtures)
        has_teamwork=any(p.franchise for p in players)
        @lru_cache(maxsize=8192)
        def synergy(main,selected):
            return _expected_teamwork(tuple(players[i] for i in selected),main)
        for step,fixture in enumerate(fixtures):
            count=min(fixture.participants,len(players));choices=tuple(combinations(range(len(players)),count))
            candidates={}
            for total,last_days,streaks,first in beam:
                for selected in choices:
                    days=list(last_days);runs=list(streaks);score=total;team_factor=1.0
                    for i in selected:
                        run=projected_streak(last_days[i],streaks[i],fixture.absolute_day)
                        factor=1-fatigue_penalty(run)
                        score+=base_scores[step][i]*factor;team_factor*=factor
                        if step==0 and appearance_priority:score+=appearance_priority.get(players[i].id,0)*factor
                        days[i]=fixture.absolute_day;runs[i]=run
                    if has_teamwork and len(selected)>=3:
                        score+=synergy(tuple(fixture.main_skills),selected)*team_factor
                    chosen=selected if step==0 else first
                    item=(score,tuple(days),tuple(runs),chosen)
                    key=(item[1],item[2])
                    old=candidates.get(key)
                    if old is None or self._rank(item,players)>self._rank(old,players):candidates[key]=item
            beam=sorted(candidates.values(),key=lambda x:self._rank(x,players),reverse=True)[:self.beam_width]
        return tuple(players[i] for i in beam[0][3])

    @staticmethod
    def _rank(item,players):
        return (round(item[0],10),sum(players[i].health for i in item[3]),tuple(-i for i in item[3]))
