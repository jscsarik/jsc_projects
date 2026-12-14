"""Read-only last affiliation for canonical retired people, batched by ID."""
import json
from .game_clock import current_game_date


def retired_affiliations(c):
    retired=[dict(r) for r in c.execute('''SELECT r.person_id,k.last_agency,k.retired_day
        FROM roster_memberships r LEFT JOIN market_careers k ON k.person_id=r.person_id
        WHERE r.career_status='retired' ''')]
    if not retired:return {}
    names=dict(c.execute('SELECT id,name FROM agencies'));day=current_game_date(c)
    now=day.absolute_day if day else None
    cutoffs={r['person_id']:min(r['retired_day'],now) if r['retired_day'] is not None and now is not None else r['retired_day'] if r['retired_day'] is not None else now for r in retired}
    result={r['person_id']:dict(retired_from_agency=None,retired_from_agency_name='기록 없음',retired_affiliation_source=None,retired_day=r['retired_day']) for r in retired}
    def assign(person,agency,source):
        if result[person]['retired_from_agency'] is None and agency in names:
            result[person].update(retired_from_agency=agency,retired_from_agency_name=names[agency],retired_affiliation_source=source)
    def before_retirement(person,date):return cutoffs[person] is None or date<=cutoffs[person]
    ids=json.dumps(list(result))
    for row in c.execute('''SELECT person_id,from_agency,to_agency,absolute_day FROM market_history
        WHERE person_id IN (SELECT value FROM json_each(?)) AND (from_agency IS NOT NULL OR to_agency IS NOT NULL)
        ORDER BY person_id,absolute_day DESC,rowid DESC''',(ids,)):
        if before_retirement(row['person_id'],row['absolute_day']):assign(row['person_id'],row['to_agency'] or row['from_agency'],'market_history')
    for row in retired:assign(row['person_id'],row['last_agency'],'market_careers')
    unresolved=[p for p,r in result.items() if r['retired_from_agency'] is None]
    if unresolved:
        for row in c.execute('''SELECT person_id,agency_id,start_day FROM finance_contracts
            WHERE person_id IN (SELECT value FROM json_each(?)) AND (end_day IS NULL OR end_day>start_day)
            ORDER BY person_id,start_day DESC,rowid DESC''',(json.dumps(unresolved),)):
            if before_retirement(row['person_id'],row['start_day']):assign(row['person_id'],row['agency_id'],'finance_contracts')
    unresolved=[p for p,r in result.items() if r['retired_from_agency'] is None]
    if unresolved:
        for row in c.execute('''SELECT person_id,agency_id,absolute_day FROM development_days
            WHERE person_id IN (SELECT value FROM json_each(?)) AND agency_id IS NOT NULL
            ORDER BY person_id,absolute_day DESC''',(json.dumps(unresolved),)):
            if before_retirement(row['person_id'],row['absolute_day']):assign(row['person_id'],row['agency_id'],'development_days')
    return result
