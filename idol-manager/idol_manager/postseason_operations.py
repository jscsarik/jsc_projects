"""Temporary postseason eligibility and permanent title receipts, keyed by IDs.

Reads never install schemas, change squads, or recreate historical results.
"""
import json
from collections import Counter
from .game_clock import postseason_start, current_game_date,game_date,season_start
from .match_types import MatchError

PRO=('first_team','second_team')
V32_STATEMENTS=(
    '''CREATE TABLE postseason_policy(game_id INTEGER PRIMARY KEY REFERENCES game(id) ON DELETE CASCADE,
        adopted_day INTEGER NOT NULL CHECK(adopted_day>=0))''',
    '''CREATE TABLE championship_ring_awards(season INTEGER PRIMARY KEY REFERENCES season_finals(season) ON DELETE RESTRICT,
        agency_id TEXT NOT NULL REFERENCES agencies(id),confirmed_day INTEGER,
        status TEXT NOT NULL CHECK(status IN ('awarded','legacy_unknown')),recipient_count INTEGER NOT NULL CHECK(recipient_count>=0),
        match_id TEXT REFERENCES final_contests(id),created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CHECK((status='awarded' AND confirmed_day IS NOT NULL AND match_id IS NOT NULL) OR (status='legacy_unknown' AND recipient_count=0)))''',
    '''CREATE TABLE championship_rings(person_id TEXT NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
        season INTEGER NOT NULL REFERENCES championship_ring_awards(season) ON DELETE RESTRICT,
        PRIMARY KEY(person_id,season))''',
    '''CREATE TRIGGER championship_ring_receipt_guard BEFORE INSERT ON championship_rings BEGIN
        SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM championship_ring_awards a JOIN season_finals f USING(season)
            JOIN roster_memberships r ON r.person_id=NEW.person_id JOIN game_clock g ON g.game_id=1
            WHERE a.season=NEW.season AND a.status='awarded' AND a.agency_id=f.champion_id
            AND r.agency_id=a.agency_id AND r.career_status IN ('first_team','second_team') AND g.absolute_day=a.confirmed_day)
            THEN RAISE(ABORT,'Ring requires the confirmed championship roster') END;
    END''',
    '''CREATE TRIGGER championship_ring_award_guard BEFORE INSERT ON championship_ring_awards WHEN NEW.status='awarded' BEGIN
        SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM season_finals f JOIN final_contests m ON m.id=NEW.match_id
            JOIN game_clock g ON g.game_id=1 JOIN postseason_policy p ON p.game_id=1
            WHERE f.season=NEW.season AND f.status='completed' AND f.champion_id=NEW.agency_id
            AND m.season=f.season AND m.kind='post' AND m.round_number=3 AND m.status='completed'
            AND json_extract(m.result_json,'$.order[0]')=NEW.agency_id AND m.absolute_day=NEW.confirmed_day
            AND g.absolute_day=NEW.confirmed_day AND NEW.confirmed_day>=p.adopted_day)
            THEN RAISE(ABORT,'Ring award requires an actual championship confirmation') END;
    END''',
)+tuple(f'''CREATE TRIGGER {table}_{op.lower()}_immutable BEFORE {op} ON {table}
    BEGIN SELECT RAISE(ABORT,'Championship records are permanent'); END'''
    for table in ('championship_ring_awards','championship_rings') for op in ('UPDATE','DELETE'))+(
    '''CREATE TRIGGER championship_ring_award_replace_guard BEFORE INSERT ON championship_ring_awards
        WHEN EXISTS(SELECT 1 FROM championship_ring_awards WHERE season=NEW.season)
        BEGIN SELECT RAISE(ABORT,'Championship award already exists'); END''',
    '''CREATE TRIGGER championship_ring_replace_guard BEFORE INSERT ON championship_rings
        WHEN EXISTS(SELECT 1 FROM championship_rings WHERE person_id=NEW.person_id AND season=NEW.season)
        BEGIN SELECT RAISE(ABORT,'Championship ring already exists'); END''',
)


def adopt(c):
    day=current_game_date(c)
    if not day:return
    c.execute('INSERT OR IGNORE INTO postseason_policy VALUES (1,?)',(day.absolute_day,))
    # A historical champion alone cannot prove its entire professional roster.
    # Preserve the fact and explicitly prevent later accidental roster backfill.
    for season,champion in c.execute('SELECT season,champion_id FROM season_finals WHERE champion_id IS NOT NULL').fetchall():
        if not c.execute('SELECT 1 FROM championship_ring_awards WHERE season=?',(season,)).fetchone():
            c.execute("INSERT INTO championship_ring_awards(season,agency_id,status,recipient_count) VALUES (?,?,'legacy_unknown',0)",(season,champion))


def adoption_day(c):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='postseason_policy'").fetchone():return None
    row=c.execute('SELECT adopted_day FROM postseason_policy WHERE game_id=1').fetchone()
    return row[0] if row else None


def active(c,day):
    adopted=adoption_day(c)
    return adopted is not None and day>=adopted


def status_at(c,season,agency,day):
    """Historical status using actual clinching dates, never a future winner."""
    row=c.execute('SELECT final_order_json FROM season_finals WHERE season=?',(season,)).fetchone()
    if not row or not row[0]:return dict(status='unconfirmed',since=None)
    ranks=json.loads(row[0]);start=postseason_start(c,season)
    if day<start:return dict(status='before',since=None)
    if agency not in ranks[:4]:return dict(status='nonqualified',since=start)
    wins=Counter()
    for r in c.execute("SELECT round_number,absolute_day,agencies_json,result_json FROM final_contests WHERE season=? AND kind='post' AND status='completed' AND absolute_day<=? ORDER BY absolute_day,game_number",(season,day)):
        winner=json.loads(r['result_json'])['order'][0];wins[(r['round_number'],winner)]+=1
        if wins[(r['round_number'],winner)]>=2 and agency in json.loads(r['agencies_json']) and agency!=winner:
            return dict(status='eliminated',since=r['absolute_day'])
    return dict(status='alive',since=start)


def training_status(c,agency,day):
    date=game_date(c,day)
    if not agency or not date.is_postseason or not active(c,day):return None
    return status_at(c,date.season,agency,day)


def appearance_history(c,person,*,season=None,agency=None,before_day=None):
    where=["kind='post'","status='completed'"];args=[]
    if season is not None:where.append('season=?');args.append(season)
    if before_day is not None:where.append('absolute_day<?');args.append(before_day)
    if agency:where.append('EXISTS(SELECT 1 FROM json_each(agencies_json) WHERE value=?)');args.append(agency)
    result=[];streaks={};indices=Counter();last_index={}
    for row in c.execute('SELECT id,season,round_number,game_number,absolute_day,agencies_json,result_json FROM final_contests WHERE '+' AND '.join(where)+' ORDER BY absolute_day,round_number,game_number,id',args):
        data=json.loads(row['result_json']);players={p['person_id']:p for p in data.get('players',[]) if p.get('base_attempts',0)>0}
        for team_id in json.loads(row['agencies_json']):indices[(row['season'],team_id)]+=1
        participant=players.get(person)
        team=agency or (participant['agency_id'] if participant else None)
        if team is None:
            # Include a proven nonappearance only for a team we can identify.
            continue
        if team not in json.loads(row['agencies_json']):continue
        key=(row['season'],team);played=bool(participant and participant['agency_id']==team)
        streaks[key]=(streaks.get(key,0)+1 if last_index.get(key)==indices[key]-1 else 1) if played else 0
        last_index[key]=indices[key]
        result.append(dict(match_id=row['id'],season=row['season'],round_number=row['round_number'],game_number=row['game_number'],day=row['absolute_day'],agency_id=team,appeared=played,streak=streaks[key]))
    return result


def consecutive_appearances(c,season,agency,day):
    """Only the last two actual team contests matter; byes never reset runs."""
    rows=c.execute("""SELECT result_json FROM final_contests WHERE season=? AND kind='post' AND status='completed'
        AND absolute_day<? AND EXISTS(SELECT 1 FROM json_each(agencies_json) WHERE value=?)
        ORDER BY absolute_day DESC,round_number DESC,game_number DESC LIMIT 2""",(season,day,agency)).fetchall()
    counts=Counter()
    for i,row in enumerate(rows):
        people={p['person_id'] for p in json.loads(row[0]).get('players',[]) if p.get('agency_id')==agency and p.get('base_attempts',0)>0}
        for person in people:
            if i==0 or counts[person]==i:counts[person]+=1
    return counts


def public_pros(c,agency):
    from .match_types import MatchPlayer
    from .config import SKILLS
    people={}
    for r in c.execute('''SELECT p.id,p.name,i.health,a.skill,a.value FROM roster_memberships r
        JOIN people p ON p.id=r.person_id JOIN idols i ON i.person_id=p.id JOIN abilities a ON a.person_id=p.id
        WHERE r.agency_id=? AND r.career_status IN ('first_team','second_team') ORDER BY p.id,a.skill''',(agency,)):
        item=people.setdefault(r['id'],dict(name=r['name'],health=r['health'],skills={}))
        item['skills'][r['skill']]=r['value']
    if any(set(p['skills'])!=set(SKILLS) for p in people.values()):raise MatchError('프로 선수의 현재 능력치 기록을 확인해 주세요.')
    from .franchise import eligible
    franchises=eligible(c,agency)
    return tuple(MatchPlayer(person,agency,p['name'],p['health'],tuple(p['skills'][s] for s in SKILLS),person in franchises) for person,p in people.items())


def availability(c,row,agency):
    from .conditions import public_condition
    players=public_pros(c,agency);runs=consecutive_appearances(c,row['season'],agency,row['absolute_day']);reasons={}
    for p in players:
        condition=public_condition(c,p.id,row['absolute_day'])
        if condition.injured:reasons[p.id]='부상 · 출전 불가'
        elif runs[p.id]>=2:reasons[p.id]='포스트시즌 2경기 연속 출전 · 이번 기획사 경기 휴식 필요'
    return players,runs,reasons


def shortage(c,row):
    if row['kind']!='post' or row['input_json'] or not active(c,row['absolute_day']):return ''
    names=dict(c.execute('SELECT id,name FROM agencies'))
    for agency in json.loads(row['agencies_json']):
        players,runs,reasons=availability(c,row,agency);eligible=len(players)-len(reasons)
        # Keep the existing under-strength (1..required) exception. Zero would
        # produce a new forfeit, so stop without inventing a result.
        if eligible==0:
            return f'{names[agency]}: 출전 가능 프로 {eligible}명 / 필요 {row["required"]}명. 부상·2경기 연속 출전 제한으로 인원이 부족합니다. 제한 완화나 자동 몰수 처리 없이 선수단 운영 확인이 필요합니다.'
    return ''


def award_rings(c,season,agency,day,match_id):
    existing=c.execute('SELECT agency_id,status,recipient_count FROM championship_ring_awards WHERE season=?',(season,)).fetchone()
    if existing:
        if existing[0]!=agency:raise MatchError('기존 우승 반지 기록과 우승 기획사가 다릅니다.')
        return existing[2]
    if not active(c,day):return 0
    recipients=[r[0] for r in c.execute("SELECT person_id FROM roster_memberships WHERE agency_id=? AND career_status IN ('first_team','second_team') ORDER BY person_id",(agency,))]
    c.execute("INSERT INTO championship_ring_awards(season,agency_id,confirmed_day,status,recipient_count,match_id) VALUES (?,?,?,'awarded',?,?)",(season,agency,day,len(recipients),match_id))
    c.executemany('INSERT INTO championship_rings VALUES (?,?)',[(person,season) for person in recipients])
    if c.execute('SELECT COUNT(*) FROM championship_rings WHERE season=?',(season,)).fetchone()[0]!=len(recipients):raise MatchError('우승 반지 지급 명단을 확인해 주세요.')
    return len(recipients)


def ring_history(c,person):
    return [dict(r) for r in c.execute('''SELECT r.season,a.agency_id,g.name agency_name,a.confirmed_day,a.match_id
        FROM championship_rings r JOIN championship_ring_awards a USING(season) JOIN agencies g ON g.id=a.agency_id
        WHERE r.person_id=? ORDER BY r.season''',(person,))]
