from .game_clock import game_date,regular_day_for,season_start,season_end
"""Franchise eligibility from consecutive same-club contract/renewal seasons.

The old appearance-credit ledger remains intact for save compatibility only.
"""
import json,sqlite3
from .game_clock import current_game_date,DAYS_PER_SEASON,regular_day

V26_STATEMENTS=(
'''CREATE TABLE franchise_stints(id INTEGER PRIMARY KEY,game_id INTEGER NOT NULL DEFAULT 1 REFERENCES game(id) ON DELETE CASCADE,
 person_id TEXT NOT NULL REFERENCES idols(person_id) ON DELETE CASCADE,agency_id TEXT NOT NULL REFERENCES agencies(id),
 started_day INTEGER NOT NULL,ended_day INTEGER,source TEXT NOT NULL)''',
'''CREATE UNIQUE INDEX franchise_current ON franchise_stints(person_id) WHERE ended_day IS NULL''',
'''CREATE TABLE franchise_seasons(stint_id INTEGER NOT NULL REFERENCES franchise_stints(id) ON DELETE CASCADE,
 season INTEGER NOT NULL,units INTEGER NOT NULL CHECK(units IN(0,1,2)),first_appearance INTEGER NOT NULL,
 completed_day INTEGER NOT NULL,PRIMARY KEY(stint_id,season))''',
'''CREATE TRIGGER franchise_join AFTER INSERT ON roster_memberships WHEN NEW.agency_id IS NOT NULL BEGIN
 INSERT INTO franchise_stints(person_id,agency_id,started_day,source)
 VALUES(NEW.person_id,NEW.agency_id,COALESCE((SELECT absolute_day FROM game_clock WHERE game_id=1),0),'observed'); END''',
'''CREATE TRIGGER franchise_move AFTER UPDATE OF agency_id ON roster_memberships WHEN OLD.agency_id IS NOT NEW.agency_id BEGIN
 UPDATE franchise_stints SET ended_day=COALESCE((SELECT absolute_day FROM game_clock WHERE game_id=1),0)
 WHERE person_id=NEW.person_id AND ended_day IS NULL;
 INSERT INTO franchise_stints(person_id,agency_id,started_day,source)
 SELECT NEW.person_id,NEW.agency_id,COALESCE((SELECT absolute_day FROM game_clock WHERE game_id=1),0),'observed' WHERE NEW.agency_id IS NOT NULL; END''',
)

def first_appearances(c,season):
    """Only actual first-team starts, including the frozen special-event squad."""
    result=set()
    for p,a in c.execute('''SELECT p.person_id,p.agency_id FROM match_player_stats p JOIN scheduled_matches m ON m.id=p.match_id
        WHERE m.season=?''',(season,)):result.add((p,a))
    for row in c.execute("SELECT kind,input_json,result_json FROM final_contests WHERE season=? AND kind='post' AND status='completed'",(season,)):
        for p in json.loads(row['result_json']).get('players',()):
            if p['base_attempts']:result.add((p['person_id'],p['agency_id']))
    for row in c.execute('''SELECT r.input_json,r.result_json FROM special_rounds r JOIN special_events e ON e.id=r.event_id
        WHERE e.season=? AND r.status='completed' ''',(season,)):
        squads=json.loads(row['input_json']).get('conditions',{}).get('squads',{})
        for p in json.loads(row['result_json']).get('players',()):
            if p['base_attempts'] and squads.get(p['person_id'])=='first_team':result.add((p['person_id'],p['agency_id']))
    return result

def settle(c,season):
    end=season_end(c,season)-1;start=season_start(c,season)
    played=first_appearances(c,season)
    for r in c.execute('SELECT * FROM franchise_stints WHERE started_day<=? AND (ended_day IS NULL OR ended_day>?)',(end,start)).fetchall():
        # A current stint earns at most one credit. Partial no-appearance seasons
        # are not assumed to have been spent entirely in a reserve/trainee role.
        appeared=(r['person_id'],r['agency_id']) in played
        if appeared:
            # A stint beginning mid-season must prove an appearance after joining.
            days=appearance_days(c,r['person_id'],r['agency_id'],season)
            appeared=any(r['started_day']<=d<(r['ended_day'] if r['ended_day'] is not None else end+1) for d in days)
        full=r['started_day']<=start and (r['ended_day'] is None or r['ended_day']>end)
        units=2 if appeared else 1 if full else 0
        c.execute('INSERT OR IGNORE INTO franchise_seasons VALUES (?,?,?,?,?)',(r['id'],season,units,int(appeared),end))

def appearance_days(c,person,agency,season):
    days=[regular_day_for(c,season,w,d) for w,d in c.execute('''SELECT m.week,m.weekday FROM match_player_stats p JOIN scheduled_matches m ON m.id=p.match_id
        WHERE p.person_id=? AND p.agency_id=? AND m.season=?''',(person,agency,season))]
    for day,raw in c.execute("SELECT absolute_day,result_json FROM final_contests WHERE season=? AND kind='post' AND status='completed'",(season,)):
        if any(p['person_id']==person and p['agency_id']==agency and p['base_attempts'] for p in json.loads(raw).get('players',())):days.append(day)
    for week,raw,summary in c.execute('''SELECT e.week,r.input_json,r.result_json FROM special_rounds r JOIN special_events e ON e.id=r.event_id
        WHERE e.season=? AND r.status='completed' ''',(season,)):
        if json.loads(raw).get('conditions',{}).get('squads',{}).get(person)=='first_team' and any(p['person_id']==person and p['agency_id']==agency and p['base_attempts'] for p in json.loads(summary).get('players',())):days.append(regular_day_for(c,season,week,6))
    return days

def _regular_counts(c,scopes,now):
    """One row per actual completed regular match, within the current chain."""
    if not scopes:return {}
    sql='''WITH scope AS (
        SELECT json_extract(value,'$.person') person,json_extract(value,'$.agency') agency,
        json_extract(value,'$.since') since,json_extract(value,'$.first') first,
        json_extract(value,'$.last') last FROM json_each(?)
    ) SELECT p.person_id,m.season,COUNT(DISTINCT m.id)
      FROM scope s JOIN match_player_stats p ON p.person_id=s.person AND p.agency_id=s.agency
      JOIN scheduled_matches m ON m.id=p.match_id JOIN match_results r ON r.match_id=m.id
      WHERE m.status='completed' AND p.base_attempts>0 AND m.season BETWEEN s.first AND s.last
        AND regular_day(m.season,m.week,m.weekday)>=s.since
        AND regular_day(m.season,m.week,m.weekday)<=?
      GROUP BY p.person_id,m.season'''
    return {(person,season):count for person,season,count in c.execute(sql,(json.dumps(scopes),now))}


def contract_service(c,agency=None):
    """Read-only contract evidence; future seasons and old point totals do not count.

    A signed/drafted/transferred contract starts a new chain. Only an explicit
    renewal can join the preceding same-agency contract. This also supports the
    existing former-club renewal after a compressed offseason expiry.
    """
    day=current_game_date(c)
    if day is None:return {}
    sql='SELECT person_id,agency_id FROM roster_memberships WHERE agency_id IS NOT NULL'
    args=()
    if agency is not None:sql+=' AND agency_id=?';args=(agency,)
    owners=dict(c.execute(sql,args));histories={p:[] for p in owners}
    sql='''SELECT x.person_id,x.agency_id,x.start_day,x.end_day,t.start_season,t.end_season,t.source
        FROM finance_contracts x LEFT JOIN market_terms t ON t.contract_id=x.id
        JOIN roster_memberships r ON r.person_id=x.person_id WHERE r.agency_id IS NOT NULL AND x.start_day<=?'''
    args=(day.absolute_day,)
    if agency is not None:sql+=' AND r.agency_id=?';args+=(agency,)
    for person,club,start,end,first,last,source in c.execute(sql+' ORDER BY x.person_id,x.start_day,x.rowid',args):
        histories[person].append(dict(agency=club,start=start,end=end,first=first,last=last,source=source))
    result={};scopes=[];seasons_by_person={}
    for person,club in owners.items():
        rows=histories[person]
        index=next((i for i in range(len(rows)-1,-1,-1) if rows[i]['end'] is None or rows[i]['end']>day.absolute_day),None)
        if index is None or rows[index]['agency']!=club:continue
        chain=[rows[index]]
        while index>0 and chain[-1]['source']=='renewal':
            child=chain[-1];prior=rows[index-1]
            # A missing/overlapping predecessor or a different club is not
            # proof of uninterrupted renewal. Never merge a fresh re-draft.
            if prior['agency']!=club or prior['end'] is None or prior['end']>child['start']:break
            first=child['first'];last=prior['last']
            if first is None:break
            if last is None:last=game_date(c,prior['end']-1).season
            if first>last+1:break
            chain.append(prior);index-=1
        chain.reverse();covered=set()
        for i,row in enumerate(chain):
            first=row['first']
            if first is None:continue
            if row['source']=='transfer':first=max(first,game_date(c,row['start']).season)
            last=row['last']
            if last is None:last=game_date(c,row['end']-1).season if row['end'] is not None else day.season
            if i+1<len(chain) and chain[i+1]['first'] is not None:last=min(last,chain[i+1]['first']-1)
            covered.update(range(max(1,first),min(last,day.season)+1))
        count=0
        while day.season-count in covered:count+=1
        renewals=len(chain)-1
        result[person]=dict(agency_id=club,seasons=count,first_season=day.season-count+1 if count else None,
            renewal_count=renewals,eligible=False)
        seasons_by_person[person]=covered
        if covered:scopes.append(dict(person=person,agency=club,since=chain[0]['start'],first=min(covered),last=max(covered)))
    counts=_regular_counts(c,scopes,day.absolute_day)
    for person,facts in result.items():
        covered=seasons_by_person[person]
        appearances={season:counts.get((person,season),0) for season in sorted(covered)}
        earned=next((season for season in sorted(covered) if all(s in covered and appearances.get(s,0)>=10 for s in range(season-2,season+1))),None)
        facts.update(regular_appearances=appearances,earned_season=earned if facts['renewal_count']>=1 else None,
            eligible=earned is not None and facts['renewal_count']>=1)
        # Once earned, later low-appearance seasons do not remove the status
        # while the same renewal chain remains intact. A new signing resets it.
    return result


def eligible(c,agency=None):return {person for person,facts in contract_service(c,agency).items() if facts['eligible']}

def display_name(name,is_franchise):return name+' ♥' if is_franchise else name

def restore(c):
    original=c.row_factory;c.row_factory=sqlite3.Row
    try:_restore(c)
    finally:c.row_factory=original

def _restore(c):
    day=current_game_date(c)
    if day is None:return
    # Daily facts prove only the uninterrupted suffix. Never infer missing years.
    for person,agency in c.execute('SELECT person_id,agency_id FROM roster_memberships WHERE agency_id IS NOT NULL').fetchall():
        since=day.absolute_day
        facts=c.execute('SELECT absolute_day,agency_id FROM development_days WHERE person_id=? AND absolute_day<? ORDER BY absolute_day DESC',(person,since)).fetchall()
        for d,a in facts:
            if d!=since-1 or a!=agency:break
            since=d
        changed=c.execute('SELECT MAX(absolute_day) FROM market_history WHERE person_id=? AND from_agency IS NOT to_agency',(person,)).fetchone()[0]
        if changed is not None:since=max(since,changed)
        c.execute("INSERT INTO franchise_stints(person_id,agency_id,started_day,source) VALUES (?,?,?,'proven_daily_suffix')",(person,agency,since))
    for season in range(1,day.season):settle(c,season)
