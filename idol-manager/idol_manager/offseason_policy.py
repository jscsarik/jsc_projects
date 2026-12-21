"""Versioned seven-day offseason policy; reads never install or settle data."""
from .game_clock import current_game_date,calendar_for,season_start

V35_STATEMENTS=("""CREATE TABLE offseason_policy(game_id INTEGER PRIMARY KEY REFERENCES game(id) ON DELETE CASCADE,
    first_season INTEGER NOT NULL CHECK(first_season>=1),rollout_day INTEGER NOT NULL)""",)

def adopt(c):
    day=current_game_date(c)
    if day is None or c.execute('SELECT 1 FROM offseason_policy WHERE game_id=1').fetchone():return
    first=max(day.season,calendar_for(c).legacy_seasons+1)
    if day.compressed and day.recruitment_period and day.weekday()>0:first=day.season+1
    columns={r[1] for r in c.execute('PRAGMA table_info(offseason_policy)')}
    if 'schedule_first_season' in columns:c.execute('INSERT INTO offseason_policy VALUES(1,?,?,?)',(first,day.absolute_day,first))
    else:c.execute('INSERT INTO offseason_policy VALUES(1,?,?)',(first,day.absolute_day))

def active(c,day=None):
    day=day or current_game_date(c)
    if not day or not day.compressed:return False
    if day.two_week_preparation:return day.season>1
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='offseason_policy'").fetchone():return False
    row=c.execute('SELECT first_season FROM offseason_policy WHERE game_id=1').fetchone()
    return bool(row and day.season>=row[0])

def renewal_open(c,day):
    return day.recruitment_period and day.weekday()==(1 if day.revised_offseason else 0) if active(c,day) else day.renewal_open

def description(c,day):
    if day.two_week_preparation:return '시즌 준비 2주: 1주 월 신규 70명·나이 증가 · 화 원소속 재계약 · 수 3R 지명·계약 · 목 FA·연습생 신청 · 금 입찰 마감 · 토~일 정산 / 2주 개막 선수단 편성'
    if day.revised_offseason:return '비시즌 1주: 월 신규 70명 · 화 원소속 우선 재계약·데뷔·방출 · 수 통합 3R 지명·계약 · 목 FA 개장·미지명 연습생 신청 · 금 입찰 마감 · 토~일 낙찰·선수단 정리'
    return ('비시즌 1주: 월 신규 70명·원소속 우선 재계약 · 화 신규·FA 통합 3R 지명·계약 · 수 FA 시장·선수단 관리 · 금 입찰 마감 · 토~일 낙찰·선수단 정리'
            if active(c,day) else '비시즌 1주: 월 신규 70명 · 화 3R 지명·계약 · 수~일 FA·계약·재계약·연습생 관리')

def context(day):return f'priority-renewal:{day.recruitment_season}'

def targets(c,agency=None):
    day=current_game_date(c)
    if not active(c,day) or not day.recruitment_period:return []
    query="""SELECT x.person_id,x.agency_id,x.id contract_id,p.name,
        (SELECT n.status FROM market_negotiations n WHERE n.agency_id=x.agency_id
         AND n.person_id=x.person_id AND n.purpose='renew' AND n.context=? LIMIT 1) status
        FROM finance_contracts x JOIN market_terms t ON t.contract_id=x.id
        JOIN roster_memberships r ON r.person_id=x.person_id AND r.agency_id=x.agency_id
        JOIN people p ON p.id=x.person_id
        WHERE r.career_status IN('first_team','second_team','pro_pending')
        AND t.end_season=? AND x.start_day<=? AND (x.end_day IS NULL OR x.end_day>?)
        AND NOT EXISTS(SELECT 1 FROM finance_contracts later WHERE later.person_id=x.person_id
                       AND later.start_day>x.start_day AND later.start_day<=?)"""
    # The exclusive round belongs to Monday's contracts. A later trade must
    # not invent an unprocessed Monday renewal for its new owner.
    monday=season_start(c,day.season)+(1 if day.two_week_preparation else 204 if day.revised_offseason else 203)
    args=[context(day),day.recruitment_season,monday,day.absolute_day,day.absolute_day]
    if agency:query+=' AND x.agency_id=?';args.append(agency)
    return [dict(r) for r in c.execute(query+' ORDER BY x.agency_id,p.name',args)]

def pending(c,agency=None):return [p for p in targets(c,agency) if p['status'] not in ('accepted','failed','abandoned')]

def prepare_monday(c):
    day=current_game_date(c)
    if active(c,day) and day.recruitment_period and day.weekday()==0:
        # Existing deals still execute on their original Monday. Resolve them
        # before choosing the actual owner for the exclusive renewal round.
        from .ai_trades import close_due
        close_due(c)

def issue(c,*,all_agencies=False):
    day=current_game_date(c)
    if not active(c,day) or not day.recruitment_period or day.weekday()!=(1 if day.revised_offseason else 0):return ''
    player=c.execute('SELECT agency_id FROM player_settings').fetchone()
    if not all_agencies and not player:return ''
    remaining=pending(c,None if all_agencies else player[0])
    return f'{"화요일" if day.revised_offseason else "월요일"} 원소속 우선 재계약 {len(remaining)}명이 남았습니다. 계약 확정·3회 거절·재계약 포기 중 하나로 마쳐 주세요.' if remaining else ''

def expire_declined(c,day):
    if not active(c,day) or not day.recruitment_period or day.weekday() not in ((2,3) if day.revised_offseason else (1,2)):return
    from .market_service import active_contract,_close,_move
    for person in targets(c):
        if person['status'] not in ('failed','abandoned'):
            raise ValueError(f'{"화요일" if day.revised_offseason else "월요일"} 우선 재계약 처리가 누락되었습니다: {person["agency_id"]} / {person["name"]} / {person["status"]}. 기존 계약은 보존했습니다.')
        contract=active_contract(c,person['person_id'])
        age=c.execute('SELECT age FROM idols WHERE person_id=?',(person['person_id'],)).fetchone()[0]
        _close(c,contract,day.absolute_day)
        _move(c,person['person_id'],None,'retired' if age>=33 else 'fa','expiry',contract,context(day))

def finish_ai(c):
    """Same three offers and budget guards; no guaranteed renewals or new RNG."""
    day=current_game_date(c)
    if not active(c,day) or not day.recruitment_period or day.weekday()!=(1 if day.revised_offseason else 0):return
    from contextlib import contextmanager
    from .market_service import MarketService,public_people
    from .market_rules import raised_offer
    class Bound(MarketService):
        @contextmanager
        def write(self):yield c
    api=Bound(None);player=c.execute('SELECT agency_id FROM player_settings').fetchone()
    for person in pending(c):
        agency=person['agency_id'];identity=person['person_id']
        if player and agency==player[0]:continue
        try:
            n=api.start_negotiation(agency,identity,'renew')
            for _ in range(3):
                if c.execute('SELECT status FROM market_negotiations WHERE id=?',(n,)).fetchone()[0]!='open':break
                prior=c.execute('SELECT annual FROM market_offers WHERE negotiation_id=? ORDER BY ordinal DESC LIMIT 1',(n,)).fetchone()
                salary=raised_offer(prior[0]) if prior else public_people(c,person_ids=[identity])[0]['market']
                count=c.execute('SELECT COUNT(*) FROM market_offers WHERE negotiation_id=?',(n,)).fetchone()[0]
                api.offer(n,salary,1,request_id=f'priority-ai:{n}:{count+1}')
        except ValueError:
            api.decline_renewal(agency,identity)


def install_week_schedule(c):
    """DB36: preserve an already-started offseason; no date/contract rewrite."""
    c.execute('ALTER TABLE offseason_policy ADD COLUMN schedule_first_season INTEGER NOT NULL DEFAULT 1 CHECK(schedule_first_season>=1)')
    day=current_game_date(c)
    if day is None:return
    first=max(day.season,calendar_for(c).legacy_seasons+1)
    if day.recruitment_period and day.weekday()>0:first=max(first,day.season+1)
    row=c.execute('SELECT first_season FROM offseason_policy WHERE game_id=1').fetchone()
    if row:first=max(first,row[0])
    c.execute('UPDATE offseason_policy SET schedule_first_season=? WHERE game_id=1',(first,))
