"""Retire visible, unaffiliated age-33+ people; preserve all historical facts."""
from .game_clock import current_game_date

RETIREMENT_AGE=33

def retire_unaffiliated(c):
    day=current_game_date(c)
    if day is None:return 0
    rows=c.execute("""SELECT r.person_id FROM roster_memberships r JOIN idols i USING(person_id)
        WHERE r.agency_id IS NULL AND r.career_status IN ('fa','unassigned') AND i.age>=?
        AND (r.career_status='fa' OR i.status='candidate'
             OR EXISTS(SELECT 1 FROM market_history h WHERE h.person_id=r.person_id))
        AND NOT EXISTS(SELECT 1 FROM finance_contracts x WHERE x.person_id=r.person_id
                       AND (x.end_day IS NULL OR x.end_day>?) AND (x.end_day IS NULL OR x.end_day>x.start_day))
        ORDER BY r.person_id""",(RETIREMENT_AGE,day.absolute_day)).fetchall()
    if not rows:return 0
    from .market_service import _move,dump
    affected=set()
    for row in rows:
        person=row[0]
        affected.update(r[0] for r in c.execute("SELECT season FROM annual_turns WHERE person_id=? AND status='negotiating' AND season=?",(person,day.season)))
        c.execute("UPDATE market_negotiations SET status='abandoned' WHERE person_id=? AND status='open'",(person,))
        c.execute("UPDATE market_auctions SET status='closed',result_json=? WHERE person_id=? AND status='open'",(dump(dict(reason='age_unaffiliated_retirement',winner=None)),person))
        c.execute('UPDATE market_draft_rights SET consumed=1 WHERE person_id=? AND season=? AND consumed=0',(person,day.season))
        _move(c,person,None,'retired','age_unaffiliated_retirement')
    if affected:
        from .annual_draft import sync_session
        for season in sorted(affected):sync_session(c,season)
    return len(rows)
