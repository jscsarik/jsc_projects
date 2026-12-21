"""Cutoff-based transfer listings. Auction bids are annual salaries, not fees.

All mutation is explicit, transactional and separate from the ordinary FA market.
Existing saves first participate at a future authentic first-half cutoff.
Listed players stay with their club unless another agency applies to recruit them.
"""
import json
from contextlib import closing
from .game_clock import current_game_date, season_start


def install(c):
    c.execute('CREATE TABLE midseason_policy(game_id INTEGER PRIMARY KEY CHECK(game_id=1), first_season INTEGER NOT NULL)')
    # Migration connections do not yet have the new calendar bound; use its data.
    from .game_clock import calendar_for, GameDate
    row=c.execute('SELECT absolute_day FROM game_clock WHERE game_id=1').fetchone()
    day=GameDate(row[0],calendar_for(c)) if row else None
    first=day.season+int(day.day_in_season>=day.maintenance_start) if day else 1
    c.execute('INSERT INTO midseason_policy VALUES(1,?)',(first,))
    c.execute('''CREATE TABLE midseason_windows(season INTEGER PRIMARY KEY,cutoff_day INTEGER NOT NULL,
        monday INTEGER NOT NULL UNIQUE,closed INTEGER NOT NULL DEFAULT 0 CHECK(closed IN(0,1)),
        game_id INTEGER NOT NULL DEFAULT 1 REFERENCES game(id) ON DELETE CASCADE)''')
    c.execute('''CREATE TABLE midseason_players(season INTEGER REFERENCES midseason_windows(season) ON DELETE CASCADE,
        person_id TEXT REFERENCES people(id),agency_id TEXT REFERENCES agencies(id),contract_id TEXT REFERENCES finance_contracts(id),
        age INTEGER NOT NULL,appearances INTEGER NOT NULL,annual INTEGER NOT NULL,reason TEXT NOT NULL,
        injured INTEGER NOT NULL CHECK(injured IN(0,1)),
        PRIMARY KEY(season,person_id))''')
    c.execute('''CREATE TABLE midseason_protection(season INTEGER REFERENCES midseason_windows(season) ON DELETE CASCADE,
        agency_id TEXT REFERENCES agencies(id),person_id TEXT REFERENCES people(id),PRIMARY KEY(season,agency_id))''')
    c.execute('''CREATE TABLE midseason_applications(season INTEGER,person_id TEXT,agency_id TEXT REFERENCES agencies(id),
        duration INTEGER NOT NULL CHECK(duration IN(1,2)),PRIMARY KEY(season,person_id,agency_id),
        FOREIGN KEY(season,person_id) REFERENCES midseason_players(season,person_id) ON DELETE CASCADE)''')
    c.execute('''CREATE TABLE midseason_auctions(season INTEGER,person_id TEXT,winner TEXT REFERENCES agencies(id),
        annual INTEGER NOT NULL,duration INTEGER NOT NULL CHECK(duration IN(1,2)),turn TEXT REFERENCES agencies(id),
        version INTEGER NOT NULL DEFAULT 0,status TEXT NOT NULL CHECK(status IN('open','decided','transferred','void')),
        reason TEXT NOT NULL DEFAULT '',PRIMARY KEY(season,person_id),
        FOREIGN KEY(season,person_id) REFERENCES midseason_players(season,person_id) ON DELETE CASCADE)''')
    c.execute('''CREATE TABLE midseason_passes(season INTEGER,person_id TEXT,agency_id TEXT REFERENCES agencies(id),
        PRIMARY KEY(season,person_id,agency_id),FOREIGN KEY(season,person_id) REFERENCES midseason_auctions(season,person_id) ON DELETE CASCADE)''')
    c.execute('''CREATE TABLE midseason_actions(request_id TEXT PRIMARY KEY,payload TEXT NOT NULL)''')
    c.execute('''CREATE TABLE midseason_formations(season INTEGER REFERENCES midseason_windows(season) ON DELETE CASCADE,
        agency_id TEXT REFERENCES agencies(id),ids_json TEXT NOT NULL,PRIMARY KEY(season,agency_id))''')
    for operation in ('UPDATE','DELETE'):
        c.execute(f'''CREATE TRIGGER midseason_snapshot_{operation.lower()} BEFORE {operation} ON midseason_players
            WHEN EXISTS(SELECT 1 FROM game WHERE id=1)
            BEGIN SELECT RAISE(ABORT,'전반기 마감 명단은 변경할 수 없습니다.'); END''')
    c.execute('''CREATE TRIGGER midseason_snapshot_replace BEFORE INSERT ON midseason_players
        WHEN EXISTS(SELECT 1 FROM midseason_players WHERE season=NEW.season AND person_id=NEW.person_id)
        BEGIN SELECT RAISE(ABORT,'전반기 마감 명단은 교체할 수 없습니다.'); END''')


def counts(c,season):
    return dict(c.execute('''SELECT p.person_id,COUNT(DISTINCT p.match_id) FROM match_player_stats p
        JOIN scheduled_matches m ON m.id=p.match_id WHERE m.season=? AND m.week<=12 GROUP BY p.person_id''',(season,)))


def core_priorities(c,agency,members=None):
    """Protect valuable, exposed AI players by actually selecting them in matches.

    Selection preference only: no extra appearances are written and no dice change.
    Injured players still pass through the normal availability/fatigue policy.
    """
    d=current_game_date(c)
    if not d or not d.is_regular or d.week>12:return {}
    player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()
    if not player or player[0]==agency:return {}
    from .squads import SquadService
    if members is None:members=SquadService._members(c,agency)
    core=sorted((p for p in members if p.squad in ('first_team','second_team')),
        key=lambda p:(p.average,max(p.skill_values),p.leadership,p.id),reverse=True)[:8]
    appearances=counts(c,d.season);target=min(5,(d.week*5+11)//12)
    return {p.id:min(12.0,(target-appearances.get(p.id,0))*4.0) for p in core
        if p.age>18 and appearances.get(p.id,0)<target and not acquisition(c,p.id,agency,d.season)}


def acquisition(c,person,agency,season):
    if season==1 and c.execute('SELECT 1 FROM draft_picks WHERE person_id=?',(person,)).fetchone():return True
    return bool(c.execute('''SELECT 1 FROM market_history WHERE person_id=? AND to_agency=?
        AND from_agency IS NOT to_agency AND absolute_day>=? AND season_of(absolute_day)=? LIMIT 1''',
        (person,agency,season_start(c,season),season)).fetchone() or c.execute('''SELECT 1 FROM annual_turns
        WHERE person_id=? AND picked_day>=? AND season_of(picked_day)=? LIMIT 1''',(person,season_start(c,season),season)).fetchone())


def open_window(c,cutoff):
    """Called before age, injury, finance or AI updates on entry to maintenance."""
    from .market_service import active_contract,PRO
    d=current_game_date(c)
    policy=c.execute('SELECT first_season FROM midseason_policy WHERE game_id=1').fetchone()
    if not d or not policy or d.season<policy[0] or c.execute('SELECT 1 FROM midseason_windows WHERE season=?',(d.season,)).fetchone():return
    if d.day_in_season!=d.maintenance_start-1 or d.weekday()!=6:return
    c.execute('INSERT INTO midseason_windows(season,cutoff_day,monday) VALUES(?,?,?)',(d.season,cutoff,cutoff+1))
    appearances=counts(c,d.season)
    for p in c.execute('''SELECT r.person_id,r.agency_id,r.career_status,i.age FROM roster_memberships r
        JOIN idols i ON i.person_id=r.person_id WHERE r.agency_id IS NOT NULL''').fetchall():
        contract=active_contract(c,p['person_id']);n=appearances.get(p['person_id'],0)
        reason=('연습생 또는 미편성' if p['career_status'] not in PRO else '18세 이하' if p['age']<=18 else
                '정규 5경기 이상' if n>=5 else '이번 시즌 영입·지명' if acquisition(c,p['person_id'],p['agency_id'],d.season) else
                '유효한 프로 계약 없음' if not contract or contract['kind']!='pro' else '')
        from .conditions import public_condition
        injured=int(public_condition(c,p['person_id'],cutoff).injured)
        c.execute('INSERT INTO midseason_players VALUES(?,?,?,?,?,?,?,?,?)',(d.season,p['person_id'],p['agency_id'],
            contract['id'] if contract else None,p['age'],n,contract['annual_krw'] if contract else 0,reason,injured))


def window(c):
    d=current_game_date(c)
    return c.execute('SELECT * FROM midseason_windows WHERE season=?',(d.season,)).fetchone() if d and d.is_maintenance else None


def minimum(annual):
    return annual+max(1000000,((annual*5+999999)//1000000)*10000)


def eligible(c,season,person):
    from .market_service import MarketError,active_contract,PRO
    p=c.execute('SELECT * FROM midseason_players WHERE season=? AND person_id=?',(season,person)).fetchone()
    if not p or p['reason']:raise MarketError(p['reason'] if p else '전반기 마감 명단에 없는 선수입니다.')
    if c.execute('SELECT 1 FROM midseason_protection WHERE season=? AND person_id=?',(season,person)).fetchone():raise MarketError('원소속 보호 선수입니다.')
    r=c.execute('SELECT agency_id,career_status FROM roster_memberships WHERE person_id=?',(person,)).fetchone()
    contract=active_contract(c,person)
    if not r or r[0]!=p['agency_id'] or r[1] not in PRO or not contract or contract['kind']!='pro' or contract['agency_id']!=p['agency_id']:
        raise MarketError('전반기 마감 이후 소속이나 계약이 변경되어 영입할 수 없습니다.')
    return p


def commitments(c,agency,season,excluding=None):
    values=reservations(c,agency,season,excluding)
    return sum(r[0] for r in values),len(values)


def reservations(c,agency,season,excluding=None):
    return c.execute('''SELECT a.annual,p.annual FROM midseason_auctions a JOIN midseason_players p USING(season,person_id)
        WHERE a.season=? AND a.winner=? AND a.status IN('open','decided') AND a.person_id!=?
        UNION ALL SELECT p.annual,p.annual FROM midseason_applications x JOIN midseason_players p USING(season,person_id)
        WHERE x.season=? AND x.agency_id=? AND x.person_id!=? AND NOT EXISTS(
        SELECT 1 FROM midseason_auctions a WHERE a.season=x.season AND a.person_id=x.person_id)''',
        (season,agency,excluding or '',season,agency,excluding or '')).fetchall()


def budget(c,agency,p,annual):
    from .market_service import _slot,_budget,MarketError
    from .finance_service import cash
    from .finance_service import round_10000
    _slot(c,agency)
    promised,n=commitments(c,agency,p['season'],p['person_id'])
    pros=c.execute("SELECT COUNT(*) FROM roster_memberships WHERE agency_id=? AND career_status IN('first_team','second_team','pro_pending')",(agency,)).fetchone()[0]
    seconds=c.execute("SELECT COUNT(*) FROM roster_memberships WHERE agency_id=? AND career_status='second_team'",(agency,)).fetchone()[0]
    fa_held=c.execute("SELECT COUNT(DISTINCT a.id) FROM market_auctions a JOIN market_bids b ON b.auction_id=a.id WHERE a.status='open' AND b.agency_id=?",(agency,)).fetchone()[0]
    if pros+n+fa_held>=16 or (not window(c) and seconds+n+fa_held>=11):raise MarketError('다른 중간 이적·FA 약정까지 포함하면 선수단 자리가 부족합니다.')
    compensation=round_10000(p['annual'],3)
    reserved=sum(round_10000(r[1],3) for r in reservations(c,agency,p['season'],p['person_id']))
    _budget(c,agency,annual+promised+(compensation+reserved)*6)
    if cash(c,agency)<compensation+reserved:raise MarketError('원소속 보상금 지급 자금이 부족합니다.')


def _next(c,a):
    remaining=[r[0] for r in c.execute('''SELECT agency_id FROM midseason_applications x
        WHERE season=? AND person_id=? AND agency_id IS NOT ? AND NOT EXISTS(
          SELECT 1 FROM midseason_passes p WHERE p.season=x.season AND p.person_id=x.person_id AND p.agency_id=x.agency_id)
        ORDER BY agency_id''',(a['season'],a['person_id'],a['winner']))]
    nxt=next((x for x in remaining if a['turn'] is None or x>a['turn']),remaining[0] if remaining else None)
    c.execute('UPDATE midseason_auctions SET turn=?,status=?,version=version+1 WHERE season=? AND person_id=?',
        (nxt,'open' if nxt else 'decided',a['season'],a['person_id']))


def _ai_wants(person,own):
    """Use public professional coverage to fill one of the weakest two skills."""
    from .trade_policy import coverage
    pros=[p for p in own if p['career_status'] in ('first_team','second_team','pro_pending')]
    if not pros:return True
    values=coverage(pros)
    weakest=[i for i in sorted(range(8),key=lambda i:values[i]) if values[i]<=min(values)+5][:2]
    return any(person['skills'][i]>=values[i]+5 for i in weakest)


def process(c):
    """Daily idempotent initialization; AI uses the same affordability checks."""
    from .market_service import public_people,MarketError
    d=current_game_date(c);w=window(c)
    if not w:return
    player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()[0]
    all_people=None
    if d.weekday()==0:
        public={p['id']:p for p in public_people(c)}
        for agency, in c.execute('SELECT id FROM agencies WHERE id!=? ORDER BY id',(player,)).fetchall():
            if c.execute('SELECT 1 FROM midseason_protection WHERE season=? AND agency_id=?',(d.season,agency)).fetchone():continue
            own=c.execute("SELECT * FROM midseason_players WHERE season=? AND agency_id=? AND reason=''",(d.season,agency)).fetchall()
            if own:
                chosen=max(own,key=lambda p:(p['injured'],public[p['person_id']]['average'],p['person_id']))
                c.execute('INSERT INTO midseason_protection VALUES(?,?,?)',(d.season,agency,chosen['person_id']))
    if d.weekday()==1:
        # Public ability, current vacancy and budget only. No automatic protection of stars.
        all_people={p['id']:p for p in public_people(c)}
        for agency, in c.execute('SELECT id FROM agencies WHERE id!=? ORDER BY id',(player,)).fetchall():
            from .market_service import _slot
            try:_slot(c,agency)
            except ValueError:continue
            from .recruitment_policy import rank_recruits
            from .recruitment_philosophy import identity
            from .ai_finance import affordable
            records={p['person_id']:p for p in c.execute("SELECT * FROM midseason_players WHERE season=? AND agency_id!=? AND reason=''",(d.season,agency))}
            own=list(public_people(c,agency=agency))
            order=rank_recruits([all_people[p] for p in records],own,identity(c,agency))
            candidates=[records[p['id']] for p in order]
            for p in candidates:
                if not _ai_wants(all_people[p['person_id']],own):continue
                try:
                    eligible(c,d.season,p['person_id']);budget(c,agency,p,p['annual'])
                    from .finance_service import round_10000
                    if not affordable(c,agency,p['annual'],round_10000(p['annual'],3),exclude_midseason=p['person_id']):continue
                    c.execute('INSERT OR IGNORE INTO midseason_applications VALUES(?,?,?,1)',(d.season,p['person_id'],agency))
                    own.append(dict(all_people[p['person_id']],career_status='second_team'))
                    # Applications reserve a potential slot too; avoid speculative overcommitment.
                    if c.execute('SELECT COUNT(*) FROM midseason_applications WHERE season=? AND agency_id=?',(d.season,agency)).fetchone()[0]>=max(0,16-sum(x['career_status'] in ('first_team','second_team','pro_pending') for x in public_people(c,agency=agency))):break
                except ValueError:continue
    if d.weekday()>=2:
        for p in c.execute('SELECT DISTINCT person_id FROM midseason_applications WHERE season=?',(d.season,)).fetchall():
            if c.execute('SELECT 1 FROM midseason_auctions WHERE season=? AND person_id=?',(d.season,p[0])).fetchone():continue
            apps=c.execute('SELECT * FROM midseason_applications WHERE season=? AND person_id=? ORDER BY agency_id',(d.season,p[0])).fetchall()
            base=c.execute('SELECT annual FROM midseason_players WHERE season=? AND person_id=?',(d.season,p[0])).fetchone()[0]
            c.execute('INSERT INTO midseason_auctions(season,person_id,winner,annual,duration,turn,status) VALUES(?,?,?,?,?,?,?)',
                (d.season,p[0],apps[0]['agency_id'],base,apps[0]['duration'],apps[1]['agency_id'] if len(apps)>1 else None,'open' if len(apps)>1 else 'decided'))
        if d.weekday()==2:
            for a in c.execute("SELECT * FROM midseason_auctions WHERE season=? AND status='open'",(d.season,)).fetchall():
                _ai_turns(c,a['person_id'])
    if d.weekday()==3:
        for a in c.execute("SELECT * FROM midseason_auctions WHERE season=? AND status='decided' ORDER BY person_id",(d.season,)).fetchall():
            c.execute('SAVEPOINT mid_transfer')
            try:
                _transfer(c,a)
                c.execute('RELEASE mid_transfer')
            except ValueError as error:
                c.execute('ROLLBACK TO mid_transfer');c.execute('RELEASE mid_transfer')
                c.execute("UPDATE midseason_auctions SET status='void',reason=? WHERE season=? AND person_id=?",(str(error),d.season,a['person_id']))


def _ai_turns(c,person):
    from .market_service import public_people
    player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()[0]
    d=current_game_date(c)
    p=dict(c.execute('SELECT * FROM midseason_players WHERE season=? AND person_id=?',(d.season,person)).fetchone())
    public=public_people(c,person_ids=(person,))[0]
    # Existing public salary valuation; bounded competition always terminates.
    limit=max(p['annual'],public['market'])
    while True:
        a=c.execute('SELECT * FROM midseason_auctions WHERE season=? AND person_id=?',(d.season,person)).fetchone()
        if a['status']!='open' or a['turn']==player:return
        amount=minimum(a['annual']);can=amount<=limit
        if can:can=_ai_wants(public,public_people(c,agency=a['turn']))
        if can:
            try:budget(c,a['turn'],p,amount)
            except ValueError:can=False
        if can:
            from .ai_finance import affordable
            from .finance_service import round_10000
            can=affordable(c,a['turn'],amount,round_10000(p['annual'],3),exclude_midseason=person)
        if can:
            dur=c.execute('SELECT duration FROM midseason_applications WHERE season=? AND person_id=? AND agency_id=?',(d.season,person,a['turn'])).fetchone()[0]
            c.execute('UPDATE midseason_auctions SET winner=?,annual=?,duration=? WHERE season=? AND person_id=?',(a['turn'],amount,dur,d.season,person))
        else:c.execute('INSERT OR IGNORE INTO midseason_passes VALUES(?,?,?)',(d.season,person,a['turn']))
        _next(c,c.execute('SELECT * FROM midseason_auctions WHERE season=? AND person_id=?',(d.season,person)).fetchone())


def _transfer(c,a):
    from .market_service import _new_contract,_move,_settlement
    from .finance_service import journal,income
    from .finance_service import round_10000
    p=eligible(c,a['season'],a['person_id']);budget(c,a['winner'],p,a['annual'])
    fee=round_10000(p['annual'],3)
    journal(c,_settlement(c,a['winner'],f'mid-buy:{a["season"]}:{a["person_id"]}'),'midseason_compensation',fee,
        cash_delta=-fee,person=a['person_id'],description='중간 이적 원소속 보상금 · 기존 연봉의 1/3')
    income(c,_settlement(c,p['agency_id'],f'mid-sell:{a["season"]}:{a["person_id"]}'),'midseason_compensation',fee)
    # Fresh 1/2-season term: this partial current season counts as year one.
    contract=_new_contract(c,a['person_id'],a['winner'],a['annual'],a['duration'],'pro')
    _move(c,a['person_id'],a['winner'],'second_team','midseason_transfer',contract,
        related=f'mid:{a["season"]}:{a["person_id"]}',cash_amount=fee)
    c.execute("UPDATE midseason_auctions SET status='transferred',turn=NULL WHERE season=? AND person_id=?",(a['season'],a['person_id']))


def before_advance(c):
    from .market_service import MarketError
    d=current_game_date(c);w=window(c)
    if not w:return
    if d.weekday()==2 and c.execute("SELECT 1 FROM midseason_auctions WHERE season=? AND status='open'",(d.season,)).fetchone():
        raise MarketError('중간 이적시장의 남은 경매 차례를 완료해 주세요.')
    if d.weekday()==6:
        player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()[0]
        if not c.execute('SELECT 1 FROM midseason_formations WHERE season=? AND agency_id=?',(d.season,player)).fetchone():
            raise MarketError('중간 정비 일요일: 통합 명단에서 후반기 1군 5명을 확정해 주세요.')
        from .squads import SquadService
        for agency, in c.execute('SELECT id FROM agencies WHERE id!=? ORDER BY id',(player,)).fetchall():
            members=tuple(p for p in SquadService._members(c,agency) if p.squad in ('first_team','second_team','pro_pending'))
            if len(members)<5:raise MarketError('AI 기획사 프로 인원이 부족합니다. 금~토요일 영입 결과를 확인해 주세요.')
            if not c.execute('SELECT 1 FROM midseason_formations WHERE season=? AND agency_id=?',(d.season,agency)).fetchone():
                _form(c,agency,SquadService(None).policy.plan(members).first_team_ids)
        c.execute('UPDATE midseason_windows SET closed=1 WHERE season=?',(d.season,))


def _form(c,agency,ids):
    from .market_service import MarketError
    from .squads import SquadService
    from .conditions import sync_rosters
    members=tuple(p for p in SquadService._members(c,agency) if p.squad in ('first_team','second_team','pro_pending'))
    if len(ids)!=5 or len(set(ids))!=5 or not set(ids)<={p.id for p in members} or len(members)>16:
        raise MarketError('현재 소속 프로 중 중복 없이 1군 5명을 선택해 주세요.')
    old=dict(c.execute('SELECT squad,person_id FROM squad_leaders WHERE agency_id=?',(agency,)))
    c.execute('DELETE FROM squad_leaders WHERE agency_id=?',(agency,))
    c.execute("UPDATE roster_memberships SET career_status='pro_pending' WHERE agency_id=? AND career_status IN('first_team','second_team')",(agency,))
    for p in members:c.execute('UPDATE roster_memberships SET career_status=? WHERE person_id=?',('first_team' if p.id in ids else 'second_team',p.id))
    for role in ('first_team','second_team'):
        pool=[p for p in members if (p.id in ids)==(role=='first_team')]
        if pool:SquadService._set_leader(c,agency,role,old.get(role) if old.get(role) in {p.id for p in pool} else max(pool,key=lambda p:(p.leadership,p.health,p.id)).id)
    SquadService._validate_counts(c,agency,initial=True);SquadService._bump(c,agency)
    d=current_game_date(c);sync_rosters(c,d.absolute_day,'midseason_formation')
    c.execute('INSERT INTO midseason_formations VALUES(?,?,?) ON CONFLICT(season,agency_id) DO UPDATE SET ids_json=excluded.ids_json',
        (d.season,agency,json.dumps(sorted(ids))))


class MidseasonMarket:
    def __init__(self,database):self.database=database
    def form(self,ids,*,expected_revision):
        from .market_service import MarketError
        with closing(self.database.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE');d=current_game_date(c)
            if not window(c) or d.weekday()!=6:raise MarketError('후반기 명단은 중간 정비 일요일에 확정합니다.')
            agency=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()[0]
            revision=c.execute('SELECT revision FROM squad_formations WHERE agency_id=?',(agency,)).fetchone()
            if not revision or revision[0]!=expected_revision:raise MarketError('선수단이 변경되었습니다. 새로고침해 주세요.')
            _form(c,agency,ids)
    def state(self):
        with closing(self.database.connect()) as c:
            d=current_game_date(c);w=window(c)
            if not w:return dict(active=False,day=d,players=[],auctions=[],applications=[],protected=[])
            return dict(active=True,day=d,players=[dict(r) for r in c.execute('SELECT * FROM midseason_players WHERE season=?',(d.season,))],
                auctions=[dict(r) for r in c.execute('SELECT * FROM midseason_auctions WHERE season=?',(d.season,))],
                applications=[dict(r) for r in c.execute('SELECT * FROM midseason_applications WHERE season=?',(d.season,))],
                protected=[dict(r) for r in c.execute('SELECT * FROM midseason_protection WHERE season=?',(d.season,))])
    def act(self,agency,person,action,*,annual=0,duration=1,version=None,request_id):
        from .market_service import MarketError
        if type(duration) is not int or duration not in (1,2):raise MarketError('계약 기간은 1년 또는 2년입니다. 현재 시즌을 첫해로 계산합니다.')
        if type(annual) is not int or annual<0 or annual%10000:raise MarketError('연봉은 만 원 단위로 입력해 주세요.')
        payload=json.dumps((agency,person,action,annual,duration,version),ensure_ascii=False)
        with closing(self.database.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            old=c.execute('SELECT payload FROM midseason_actions WHERE request_id=?',(request_id,)).fetchone()
            if old:
                if old[0]!=payload:raise MarketError('동일 요청으로 다른 내용을 저장할 수 없습니다.')
                return
            player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()
            if not player or agency!=player[0]:raise MarketError('플레이어 기획사의 신청만 처리할 수 있습니다.')
            d=current_game_date(c);w=window(c)
            if not w:raise MarketError('새 중간 이적시장이 열려 있지 않습니다. 다음 전반기 마감부터 적용됩니다.')
            if action=='protect':
                if d.weekday()!=0:raise MarketError('보호 선수는 월요일에만 변경할 수 있습니다.')
                p=c.execute('SELECT * FROM midseason_players WHERE season=? AND person_id=? AND agency_id=?',(d.season,person,agency)).fetchone()
                if not p:raise MarketError('우리 기획사의 마감 명단에서 선택해 주세요.')
                r=c.execute('SELECT agency_id,career_status FROM roster_memberships WHERE person_id=?',(person,)).fetchone()
                if not r or r[0]!=agency or r[1] not in ('first_team','second_team','pro_pending'):raise MarketError('현재 소속 프로 선수만 보호할 수 있습니다.')
                c.execute('INSERT INTO midseason_protection VALUES(?,?,?) ON CONFLICT(season,agency_id) DO UPDATE SET person_id=excluded.person_id',(d.season,agency,person))
            elif action in ('apply','cancel'):
                if d.weekday()!=1:raise MarketError('영입 신청과 취소는 화요일 하루만 가능합니다.')
                if action=='cancel':c.execute('DELETE FROM midseason_applications WHERE season=? AND person_id=? AND agency_id=?',(d.season,person,agency))
                else:
                    p=eligible(c,d.season,person)
                    if p['agency_id']==agency:raise MarketError('자기 소속 선수에게 영입 신청할 수 없습니다.')
                    budget(c,agency,p,p['annual'])
                    c.execute('INSERT INTO midseason_applications VALUES(?,?,?,?) ON CONFLICT(season,person_id,agency_id) DO UPDATE SET duration=excluded.duration',(d.season,person,agency,duration))
            elif action in ('bid','pass'):
                if d.weekday()!=2:raise MarketError('중간 이적 경매는 수요일에 진행합니다.')
                a=c.execute('SELECT * FROM midseason_auctions WHERE season=? AND person_id=?',(d.season,person)).fetchone()
                if not a or a['status']!='open' or a['turn']!=agency or a['version']!=version:raise MarketError('경매 차례나 내용이 변경되었습니다. 새로고침해 주세요.')
                if action=='bid':
                    required=minimum(a['annual'])
                    if annual<required:raise MarketError(f'다음 최소 연봉은 {required//10000:,}만원입니다.')
                    budget(c,agency,eligible(c,d.season,person),annual)
                    c.execute('UPDATE midseason_auctions SET winner=?,annual=?,duration=? WHERE season=? AND person_id=?',(agency,annual,duration,d.season,person))
                else:c.execute('INSERT INTO midseason_passes VALUES(?,?,?)',(d.season,person,agency))
                _next(c,c.execute('SELECT * FROM midseason_auctions WHERE season=? AND person_id=?',(d.season,person)).fetchone());_ai_turns(c,person)
            else:raise MarketError('지원하지 않는 중간 이적 처리입니다.')
            c.execute('INSERT INTO midseason_actions VALUES(?,?)',(request_id,payload))
