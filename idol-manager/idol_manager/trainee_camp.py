"""Optional maintenance camp, with atomic payment and durable once-only results."""
from contextlib import closing
import hashlib,json,random
from .config import SKILLS
from .game_clock import current_game_date
from .finance_service import FinanceService,journal,cash,debt

COST=2000000
LIMIT=5

def camp_roll(rng,gap):
    if gap<=0:return 0
    return rng.randint(1,2) if gap>=20 else rng.randint(0,1 if gap<=10 else 2)

V42_STATEMENTS=(
    '''CREATE TABLE trainee_camps(game_id INTEGER NOT NULL DEFAULT 1 REFERENCES game(id) ON DELETE CASCADE,
       season INTEGER NOT NULL,agency_id TEXT NOT NULL REFERENCES agencies(id),
       absolute_day INTEGER NOT NULL,cost INTEGER NOT NULL CHECK(cost>=0),
       participants_json TEXT NOT NULL,results_json TEXT NOT NULL,
       PRIMARY KEY(game_id,season,agency_id))''',
    '''CREATE TRIGGER trainee_camps_no_update BEFORE UPDATE ON trainee_camps
       BEGIN SELECT RAISE(ABORT,'Camp results are permanent'); END''',
    '''CREATE TRIGGER trainee_camps_no_replace BEFORE INSERT ON trainee_camps
       WHEN EXISTS(SELECT 1 FROM trainee_camps WHERE game_id=NEW.game_id AND season=NEW.season AND agency_id=NEW.agency_id)
       BEGIN SELECT RAISE(ABORT,'Camp results are permanent'); END''',
    '''CREATE TRIGGER trainee_camps_no_delete BEFORE DELETE ON trainee_camps
       WHEN EXISTS(SELECT 1 FROM game WHERE id=OLD.game_id)
       BEGIN SELECT RAISE(ABORT,'Camp results are permanent'); END''',
)

def run(c,agency,participants):
    day=current_game_date(c)
    if not day or not day.is_maintenance:raise ValueError('훈련소는 중간 정비 주간에만 참가할 수 있습니다.')
    ids=tuple(sorted(participants))
    if len(ids)>LIMIT or len(set(ids))!=len(ids):raise ValueError('서로 다른 연습생을 최대 5명까지 선택해 주세요.')
    saved=c.execute('SELECT * FROM trainee_camps WHERE season=? AND agency_id=?',(day.season,agency)).fetchone()
    if saved:
        if json.loads(saved['participants_json'])!=list(ids):raise ValueError('이번 시즌 훈련소는 이미 확정되었습니다.')
        return json.loads(saved['results_json'])
    if not ids:return []  # Skipping never prevents a later decision in this week.
    players=[]
    for person in ids:
        member=c.execute("SELECT 1 FROM roster_memberships WHERE person_id=? AND agency_id=? AND career_status='trainee'",(person,agency)).fetchone()
        if not member:raise ValueError('현재 소속 연습생만 훈련소에 보낼 수 있습니다.')
        skills={r['skill']:r for r in c.execute('SELECT skill,value,potential FROM abilities WHERE person_id=?',(person,))}
        if set(skills)!=set(SKILLS):raise ValueError('연습생 능력치 기록이 불완전합니다.')
        players.append((person,skills))
    total=len(ids)*COST
    FinanceService(None).validate_spend(agency,total,connection=c)
    seed=c.execute('SELECT seed FROM development_runtime WHERE game_id=1').fetchone()[0]
    settlement=f'trainee-camp:{day.season}:{agency}'
    c.execute("INSERT INTO finance_settlements VALUES (?,1,?,?,? ,?,'market')",(settlement,agency,day.season,day.week,day.absolute_day))
    ledger=dict(id=settlement,agency=agency,day=day.absolute_day,season=day.season,week=day.week)
    results=[]
    for person,skills in players:
        rng=random.Random(int.from_bytes(hashlib.sha256(f'{seed}:camp:{day.season}:{agency}:{person}'.encode()).digest(),'big'))
        before=[skills[s]['value'] for s in SKILLS]
        rolls=[camp_roll(rng,skills[s]['potential']-v) for s,v in zip(SKILLS,before)]
        after=[min(skills[s]['potential'],v+n) for s,v,n in zip(SKILLS,before,rolls)]
        c.executemany('UPDATE abilities SET value=? WHERE person_id=? AND skill=?',[(v,person,s) for s,v in zip(SKILLS,after)])
        c.execute('UPDATE idols SET average=? WHERE person_id=?',(round(sum(after)/len(SKILLS),2),person))
        journal(c,ledger,'trainee_camp',COST,cash_delta=-COST,person=person,description='중간 정비 연습생 훈련소 · 각 능력치의 잠재력 격차별 무작위 상승')
        results.append(dict(person_id=person,before=before,after=after,deltas=[b-a for a,b in zip(before,after)],rolls=rolls))
    c.execute('INSERT INTO trainee_camps VALUES (1,?,?,?,?,?,?)',(day.season,agency,day.absolute_day,total,json.dumps(ids),json.dumps(results)))
    return results

def plan_ai(c,root=None):
    day=current_game_date(c)
    if not day or not day.is_maintenance:return
    player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()
    if not player:return
    from .ai_finance import available_budget
    from .ai_development import camp_candidates
    from .annual_policy import style_for
    from .config import ROOT
    for agency, in c.execute('SELECT id FROM agencies WHERE id!=? ORDER BY id',(player[0],)).fetchall():
        if debt(c,agency) or c.execute('SELECT 1 FROM trainee_camps WHERE season=? AND agency_id=?',(day.season,agency)).fetchone():continue
        count=min(LIMIT,available_budget(c,agency,day,style_for(root or ROOT,agency))//COST)
        if not count:continue
        people=[p['id'] for p in camp_candidates(c,agency)[:count]]
        run(c,agency,people)

class TraineeCampService:
    def __init__(self,database):self.database=database
    def state(self,agency):
        with closing(self.database.connect()) as c:
            day=current_game_date(c)
            saved=c.execute('SELECT * FROM trainee_camps WHERE season=? AND agency_id=?',(day.season,agency)).fetchone() if day else None
            players=[]
            for row in c.execute("SELECT p.id,p.name,p.photo_path FROM people p JOIN roster_memberships r ON r.person_id=p.id WHERE r.agency_id=? AND r.career_status='trainee' ORDER BY p.name,p.id",(agency,)):
                values=dict(c.execute('SELECT skill,value FROM abilities WHERE person_id=?',(row['id'],)))
                players.append(dict(row,skills=[values[s] for s in SKILLS]))
            return dict(day=day,players=players,confirmed=bool(saved),results=json.loads(saved['results_json']) if saved else [],cash=cash(c,agency) if agency else 0)
    def send(self,agency,participants):
        with closing(self.database.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()
            if not player or player[0]!=agency:raise ValueError('플레이어 소속 연습생만 선택할 수 있습니다.')
            return run(c,agency,participants)
