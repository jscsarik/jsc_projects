"""Monday AI roster changes based only on the already published regular week."""
import json

from .game_clock import current_game_date,regular_day_for
from .lineup_planning import PublicFixture


def public_week(c,agency):
    day=current_game_date(c)
    if not day or not day.is_regular:return ()
    from .match_service import ABILITY_NAMES
    rows=c.execute('''SELECT m.weekday,m.main_abilities_json,m.participants_min,m.participants_max
        FROM scheduled_matches m JOIN match_participants p ON p.match_id=m.id
        WHERE p.agency_id=? AND m.season=? AND m.week=? AND m.status!='completed'
        AND m.weekday>=? ORDER BY m.weekday,m.day_order''',(agency,day.season,day.week,day.weekday())).fetchall()
    # Future headcounts have not been drawn publicly: use the published range.
    return tuple(PublicFixture(regular_day_for(c,day.season,day.week,r[0]),
        tuple(ABILITY_NAMES[s] for s in json.loads(r[1])),(r[2]+r[3]+1)//2) for r in rows)


def replan(c,agency):
    from .conditions import promotion_allowed,public_condition,sync_rosters
    from .franchise import eligible
    from .squads import SquadService
    day=current_game_date(c)
    if not day or not day.is_regular or day.weekday()!=0:return False
    player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()
    if not player or agency==player[0]:return False
    from .finals_service import roster_change_reason
    if roster_change_reason(c,agency):return False
    if c.execute("""SELECT 1 FROM match_runs WHERE status!='completed'
        UNION ALL SELECT 1 FROM special_rounds WHERE status='prepared'
        UNION ALL SELECT 1 FROM final_contests WHERE status='prepared' LIMIT 1""").fetchone():return False
    if not c.execute('SELECT 1 FROM squad_formations WHERE agency_id=?',(agency,)).fetchone():return False
    fixtures=public_week(c,agency)
    if not fixtures:return False
    members=tuple(p for p in SquadService._members(c,agency) if p.squad in ('first_team','second_team'))
    candidates=tuple(p for p in members if p.squad=='first_team' or promotion_allowed(c,p.id,day.absolute_day))
    if len(candidates)<5:return False
    conditions={p.id:public_condition(c,p.id,day.absolute_day) for p in candidates}
    from .midseason_market import core_priorities
    plan=SquadService(None).policy.plan_week(candidates,fixtures,conditions,franchises=eligible(c,agency),appearance_priority=core_priorities(c,agency,members))
    before={p.id for p in members if p.squad=='first_team'};after=set(plan.first_team_ids)
    leaders=dict(c.execute('SELECT squad,person_id FROM squad_leaders WHERE agency_id=?',(agency,)))
    # Return-restricted reserves remain valid candidates for second-team leader.
    second=[p for p in members if p.id not in after]
    second_head=max(second,key=lambda p:(p.leadership,p.health,-p.age,p.id)).id if second else None
    if before==after and leaders.get('first_team')==plan.first_leader_id and leaders.get('second_team')==second_head:return False
    c.executemany("UPDATE roster_memberships SET career_status='pro_pending' WHERE person_id=?",[(p,) for p in sorted(before-after)])
    c.executemany("UPDATE roster_memberships SET career_status='first_team' WHERE person_id=?",[(p,) for p in sorted(after-before)])
    c.executemany("UPDATE roster_memberships SET career_status='second_team' WHERE person_id=?",[(p,) for p in sorted(before-after)])
    SquadService._validate_counts(c,agency)
    SquadService._set_leader(c,agency,'first_team',plan.first_leader_id)
    SquadService._set_leader(c,agency,'second_team',second_head)
    SquadService._bump(c,agency)
    sync_rosters(c,day.absolute_day,'ai_weekly_schedule')
    return True


def run(c):
    day=current_game_date(c)
    if not day or not day.is_regular or day.weekday()!=0:return
    for agency, in c.execute('''SELECT id FROM agencies WHERE id NOT IN
        (SELECT agency_id FROM player_settings WHERE game_id=1) ORDER BY id''').fetchall():
        replan(c,agency)
