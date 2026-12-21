"""Season-scoped trainee limits; existing worlds opt in next season only."""
from contextlib import contextmanager
from .game_clock import current_game_date,calendar_for,GameDate

LIMIT=16
MAX_AGE=26


def install(c):
    row=c.execute('SELECT absolute_day FROM game_clock WHERE game_id=1').fetchone()
    first=GameDate(row[0],calendar_for(c)).season+1 if row else 1
    c.execute('''CREATE TABLE trainee_roster_policy(game_id INTEGER PRIMARY KEY CHECK(game_id=1),
        first_season INTEGER NOT NULL CHECK(first_season>=1))''')
    c.execute('INSERT INTO trainee_roster_policy VALUES(1,?)',(first,))
    install_guards(c)


def install_guards(c):
    """DB41: only debut-eligible trainees consume the sixteen trainee slots."""
    for operation in ('INSERT','UPDATE'):
        c.execute(f'DROP TRIGGER IF EXISTS trainee_roster_{operation.lower()}')
        incoming="" if operation=='INSERT' else "AND (OLD.agency_id IS NOT NEW.agency_id OR OLD.career_status!='trainee')"
        c.execute(f'''CREATE TRIGGER trainee_roster_{operation.lower()} BEFORE {operation} ON roster_memberships
          WHEN NEW.career_status='trainee' AND NEW.agency_id IS NOT NULL {incoming}
          AND EXISTS(SELECT 1 FROM trainee_roster_policy p JOIN game_clock g ON g.game_id=p.game_id
                     WHERE season_of(g.absolute_day)>=p.first_season)
          BEGIN
            SELECT CASE WHEN (SELECT age FROM idols WHERE person_id=NEW.person_id)>=17
              AND (SELECT COUNT(*) FROM roster_memberships r JOIN idols i ON i.person_id=r.person_id
              WHERE r.agency_id=NEW.agency_id AND r.career_status='trainee' AND r.person_id!=NEW.person_id AND i.age>=17)>=16
              THEN RAISE(ABORT,'17세 이상 연습생 정원은 최대 16명입니다.') END;
            SELECT CASE WHEN (SELECT age FROM idols WHERE person_id=NEW.person_id)>=26
              THEN RAISE(ABORT,'26세 이상은 연습생으로 새로 등록할 수 없습니다.') END;
          END''')


def active(c):
    d=current_game_date(c)
    row=c.execute('SELECT first_season FROM trainee_roster_policy WHERE game_id=1').fetchone()
    return bool(d and row and d.season>=row[0])


def count(c,agency):
    return c.execute("SELECT COUNT(*) FROM roster_memberships WHERE agency_id=? AND career_status='trainee'",(agency,)).fetchone()[0]


def adult_count(c,agency):
    return c.execute("SELECT COUNT(*) FROM roster_memberships r JOIN idols i ON i.person_id=r.person_id WHERE r.agency_id=? AND r.career_status='trainee' AND i.age>=17",(agency,)).fetchone()[0]


def check_recruit(c,agency,person=None,*,number=1):
    from .market_service import MarketError
    if not active(c):return
    if person:return check_batch(c,agency,(person,))
    if adult_count(c,agency)+number>LIMIT:raise MarketError('17세 이상 연습생 정원은 최대 16명입니다. 데뷔 또는 계약 해지로 자리를 확보해 주세요.')


def check_batch(c,agency,people):
    from .market_service import MarketError
    if not active(c):return
    incoming=0
    for person in people:
        p=c.execute('''SELECT i.age,r.agency_id,r.career_status FROM idols i
            JOIN roster_memberships r ON r.person_id=i.person_id WHERE i.person_id=?''',(person,)).fetchone()
        if not p:raise MarketError('등록할 연습생 정보를 확인할 수 없습니다.')
        if p[0]>=MAX_AGE:raise MarketError('26세 이상 아이돌은 연습생으로 계약할 수 없습니다. 프로 계약을 선택해 주세요.')
        existing=p[1]==agency and p[2]=='trainee'
        if p[0]>=17 and not existing:incoming+=1
    if incoming and adult_count(c,agency)+incoming>LIMIT:raise MarketError('17세 이상 연습생 정원은 최대 16명입니다. 16세 이하는 인원 제한 없이 영입할 수 있습니다.')


def status(c,agency):
    d=current_game_date(c);policy=c.execute('SELECT first_season FROM trainee_roster_policy WHERE game_id=1').fetchone()
    members=[dict(r) for r in c.execute('''SELECT r.person_id,p.name,i.age FROM roster_memberships r
        JOIN idols i ON i.person_id=r.person_id JOIN people p ON p.id=r.person_id
        WHERE r.agency_id=? AND r.career_status='trainee' ORDER BY i.age DESC,p.name,r.person_id''',(agency,))]
    on=bool(d and policy and d.season>=policy[0])
    adults=sum(p['age']>=17 for p in members);juniors=len(members)-adults
    older=[p for p in members if p['age']>=MAX_AGE] if on else []
    excess=max(0,adults-LIMIT) if on else 0
    text=(f'연습생 총 {len(members)}명 · 17세 이상 {adults}/16명 · 16세 이하 {juniors}명 (인원 상한 없음) · 26세 이상은 즉시 데뷔 또는 계약 해지 후 날짜 진행' if on else
          f'연습생 {len(members)}명 · 17세 이상 최대 16명·26세 정리 규칙은 시즌 {policy[0]}부터 적용 · 16세 이하는 인원 상한 없음' if policy else '연습생 규칙 적용 정보 없음')
    if older:text+='\n정리 필요: '+', '.join(f'{p["name"]}({p["age"]}세)' for p in older)
    if excess:text+=f'\n17세 이상 정원 초과 {excess}명: 데뷔 또는 계약 해지를 완료해 주세요.'
    return dict(active=on,first_season=policy[0] if policy else None,count=len(members),adult_count=adults,junior_count=juniors,limit=LIMIT,
        remaining=max(0,LIMIT-adults) if on else None,overage=older,excess=excess,text=text)


def issue(c):
    if not active(c):return ''
    player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()
    for agency,name in c.execute('SELECT id,name FROM agencies ORDER BY id').fetchall():
        s=status(c,agency)
        if not s['overage'] and not s['excess']:continue
        label='우리 기획사' if player and player[0]==agency else name
        return label+' · '+s['text']+'\n정리를 완료해야 다음 날로 진행할 수 있습니다. 같은 시즌에 영입해 데뷔가 제한된 연습생은 계약 해지를 선택해 주세요.'
    return ''


def bound_market(c):
    from .market_service import MarketService
    class Bound(MarketService):
        @contextmanager
        def write(self):yield c
    return Bound(None)


def _terminate_required(c,agency,person):
    """AI-only compulsory expense. Preserve the fee, including any unpaid balance."""
    from .market_service import trainee_termination_quote,_settlement,_close,_move
    from .finance_service import obligation
    quote=trainee_termination_quote(c,agency,(person,))
    d=current_game_date(c);request=f'trainee-rule:{d.absolute_day}:{person}:{quote["contracts"][person] or "legacy"}'
    contract=c.execute('SELECT * FROM finance_contracts WHERE id=?',(quote['contracts'][person],)).fetchone()
    obligation(c,_settlement(c,agency,request),'trainee_termination_penalty',10000000,person=person)
    _close(c,contract,d.absolute_day)
    c.execute("UPDATE market_negotiations SET status='abandoned' WHERE person_id=? AND agency_id=? AND status='open'",(person,agency))
    _move(c,person,None,'unassigned','trainee_termination',contract,request,penalty=10000000)
    from .retirement_policy import retire_unaffiliated
    retire_unaffiliated(c)


def resolve_ai(c):
    """Every mandatory AI trainee gets a real pro contract or a recorded release."""
    if not active(c):return
    d=current_game_date(c)
    from .market_service import public_people
    player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()
    if not player:return
    api=bound_market(c)
    for agency, in c.execute('SELECT id FROM agencies WHERE id!=? ORDER BY id',(player[0],)).fetchall():
        if not status(c,agency)['overage'] and adult_count(c,agency)<=LIMIT:continue
        members=[p for p in public_people(c,agency=agency) if p['career_status']=='trainee']
        while members and (sum(p['age']>=17 for p in members)>LIMIT or any(p['age']>=MAX_AGE for p in members)):
            required=[p for p in members if p['age']>=MAX_AGE]
            counted=[p for p in members if p['age']>=17]
            chosen=max(required or counted,key=lambda p:(p['average'],p['id']))
            c.execute('SAVEPOINT mandatory_debut')
            try:
                if chosen.get('inherited_debut'):api.promote_contracted_trainee(agency,chosen['id'])
                else:
                    n=api.start_negotiation(agency,chosen['id'],'debut')
                    if c.execute('SELECT status FROM market_negotiations WHERE id=?',(n,)).fetchone()[0]!='accepted':
                        api.offer(n,30000000,1,request_id=f'trainee-debut:{d.season}:{chosen["id"]}')
                c.execute('RELEASE mandatory_debut')
            except ValueError:
                c.execute('ROLLBACK TO mandatory_debut');c.execute('RELEASE mandatory_debut')
                if not required:chosen=min(counted,key=lambda p:(p['average'],p['id']))
                _terminate_required(c,agency,chosen['id'])
            members=[p for p in members if p['id']!=chosen['id']]


def make_draft_room(c,agency):
    """Normal AI roster planning: pay the normal fee before replacing a trainee."""
    if not active(c) or adult_count(c,agency)<LIMIT:return
    player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()
    if not player or player[0]==agency:return
    from .market_service import _slot,public_people,trainee_termination_quote
    try:_slot(c,agency)
    except ValueError:pass
    else:return
    trainees=[p for p in public_people(c,agency=agency) if p['career_status']=='trainee' and p['age']>=17]
    if trainees:
        target=min(trainees,key=lambda p:(p['average'],p['id']))
        api=bound_market(c);quote=trainee_termination_quote(c,agency,(target['id'],))
        api.terminate_trainees(agency,(target['id'],),request_id=f'trainee-draft-room:{current_game_date(c).absolute_day}:{target["id"]}:{quote["contracts"][target["id"]]}')
