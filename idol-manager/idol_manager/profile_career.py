"""Read-only person-scoped historical roles and career presentation."""
from collections import defaultdict
from .profile_biography import professional_entry_season
from .game_clock import current_game_date,game_date,season_start,season_end

PRO={'first_team','second_team','pro_pending','pro'}
EVENTS={'age_unaffiliated_retirement':'33세 이상 미소속 은퇴','founding_auto_contract':'창단 드래프트 계약','founding_contract':'창단 드래프트 계약','draft_trainee':'드래프트 연습생 계약','trainee':'연습생 영입','debut':'프로 데뷔','renew':'재계약','fa':'FA 계약','trade':'트레이드','release':'프로 방출','expiry':'계약 만료','trainee_termination':'연습생 계약 해지','forced_sale':'이적','renewal_declined':'재계약 포기','negotiation_failed':'계약 협상 결렬','draft_contract_failed':'드래프트 계약 결렬','draft_contract_abandoned':'드래프트 계약 포기','founding_contract_failed':'창단 계약 결렬','two_drafts_unselected':'은퇴','release_prepayment':'방출 위약금 상환'}

EVENTS['midseason_transfer']='중간 이적시장 계약'

def season_roles(c,person):
    """Intervals are evidence of membership, never inferred from zero games.

    Financial expiry alone does not end a waiting trainee's affiliation.
    Offseason contracts effective next season cannot create past team rows.
    """
    now=current_game_date(c)
    if now is None:return {}
    today=now.absolute_day;result=defaultdict(lambda:dict(roles=set(),debut=False))
    contracts=[dict(r) for r in c.execute('SELECT x.*,t.start_season FROM finance_contracts x LEFT JOIN market_terms t ON t.contract_id=x.id WHERE x.person_id=? ORDER BY x.start_day,x.id',(person,))]
    events=[dict(r) for r in c.execute('SELECT absolute_day,kind,from_agency,to_agency,contract_id FROM market_history WHERE person_id=? AND absolute_day<=? ORDER BY absolute_day,rowid',(person,today))]
    debut=next((r['absolute_day'] for r in events if r['kind']=='debut'),None)
    debut_effective=max(debut,season_start(c,professional_entry_season(c,debut))) if debut is not None else None
    def add(start,stop,agency,role):
        stop=min(stop,today+1)
        if not agency or start>=stop:return
        for year in range(game_date(c,start).season,game_date(c,stop-1).season+1):
            lo=max(start,season_start(c,year));hi=min(stop,season_end(c,year))
            if lo<hi:result[(year,agency)]['roles'].add(role)
    for x in contracts:
        start=max(x['start_day'],season_start(c,x['start_season']) if x['start_season'] is not None else x['start_day'])
        exits=[e['absolute_day'] for e in events if e['absolute_day']>=x['start_day'] and e['from_agency']==x['agency_id'] and e['to_agency']!=x['agency_id']]
        end=min(exits,default=today+1)
        if x['kind']=='pro':
            if debut is not None and x['start_day']>=debut:start=max(start,debut_effective)
            add(start,min(end,x['end_day'] if x['end_day'] is not None else today+1),x['agency_id'],'pro')
        elif x['kind'] in ('draft_trainee','free_trainee'):
            promoted=debut_effective if debut is not None else today+1
            next_pro=min((p['start_day'] for p in contracts if p['kind']=='pro' and p['start_day']>=x['start_day']),default=today+1)
            add(start,min(end,promoted,next_pro),x['agency_id'],'trainee')
            if debut is not None and debut<end:add(max(start,debut_effective),min(end,x['end_day'] if x['end_day'] is not None else today+1),x['agency_id'],'pro')
    # Daily snapshots resolve squad changes and older saves lacking contracts.
    for r in c.execute('SELECT absolute_day,agency_id,role FROM development_days WHERE person_id=? AND absolute_day<=?',(person,today)):
        year=game_date(c,r['absolute_day']).season;key=(year,r['agency_id'])
        if debut is not None and debut<=r['absolute_day']<debut_effective and r['role'] in PRO:continue
        if game_date(c,r['absolute_day']).is_offseason and key not in result:continue
        if r['agency_id'] and r['role'] in PRO|{'trainee'}:result[key]['roles'].add(r['role'])
    for e in events:
        if e['kind']!='debut' or not e['to_agency']:continue
        year=professional_entry_season(c,e['absolute_day']);key=(year,e['to_agency'])
        if key in result and year==game_date(c,e['absolute_day']).season and (not game_date(c,e['absolute_day']).is_preparation or 'trainee' in result[key]['roles']):result[key]['debut']=True
    if debut is None:
        known=c.execute('SELECT debut_season FROM market_careers WHERE person_id=?',(person,)).fetchone()
        if known and known[0] is not None:
            for (year,agency),data in result.items():
                if year>=known[0] and 'trainee' in data['roles'] and not data['roles']&PRO:data['roles'].add('unknown')
    return dict(result)

def role_status(roles,appearances=0,debut=False):
    professional=bool(set(roles)&PRO or appearances)
    if not professional and set(roles)=={'trainee'}:return 'trainee','연습생 · 경기 기록 해당 없음'
    if professional:
        return 'pro',('시즌 중 데뷔 · ' if debut or 'trainee' in roles else '')+(f'{appearances}경기' if appearances else '0경기 · 미출전')
    return 'unknown','신분 기록 없음'

def project_career(c,person,identity,entry,awards,rings,date):
    names=dict(c.execute('SELECT id,name FROM agencies'))
    contracts=entry.get('contracts',[]);by_id={x['id']:x for x in contracts}
    history=entry.get('history',[]);events=[];seen=set()
    for h in history:
        contract=by_id.get(h['contract_id']);related=h.get('related_id')
        title=EVENTS.get(h['kind'],'기타 경력 이벤트')
        if h['kind']=='debut':title+=f' · 시즌 {professional_entry_season(c,h["absolute_day"])}'
        if h['kind']=='fa' and related:
            pick=c.execute('SELECT round_number,pick_number,registration FROM annual_turns WHERE negotiation_id=?',(related,)).fetchone()
            if pick:title=f'연간 드래프트 {pick[0]}라운드 · 전체 {pick[1]}순위'+(' · 연습생 계약' if pick[2]=='trainee' else ' 계약')
        if h['kind'] in ('founding_auto_contract','founding_contract'):
            pick=c.execute('SELECT t.round_number,p.pick_number FROM draft_picks p JOIN draft_turns t USING(pick_number) WHERE p.person_id=?',(person,)).fetchone()
            if pick:title+=f' · {pick[0]}라운드 {pick[1]}순위'
        key=(h['absolute_day'],title,h['from_agency'],h['to_agency'],h['contract_id'],related if not h['contract_id'] else None)
        if key in seen:continue
        seen.add(key)
        events.append(dict(day=h['absolute_day'],title=title,agency=' → '.join(names.get(h[k],'미소속') for k in ('from_agency','to_agency')),
            annual=h['annual'] if h['annual'] is not None else contract['annual_krw'] if contract else None,
            start_season=contract.get('start_season') if contract else None,end_season=contract.get('end_season') if contract else None))
    covered={h['contract_id'] for h in history if h['kind'] in ('founding_auto_contract','founding_contract','draft_trainee','trainee','fa','renew','trade')}
    for x in contracts:
        if x['id'] not in covered and x['start_day']<=date.absolute_day and (x['end_day'] is None or x['end_day']>x['start_day']):
            events.append(dict(day=x['start_day'],title='계약 기록 · 경로 기록 없음',agency=x['agency_name'],annual=x['annual_krw'],start_season=x['start_season'],end_season=x['end_season']))
    events.sort(key=lambda e:e['day'])
    payroll=defaultdict(list)
    for r in c.execute('SELECT * FROM finance_payroll WHERE contract_id IN (SELECT id FROM finance_contracts WHERE person_id=?) AND person_id=? ORDER BY season DESC,cycle,agency_id,id',(person,person)):
        payroll[r['season']].append(dict({key:r[key] for key in ('season','cycle','base_krw','paid_krw','due_krw','annual_krw','agency_id')},agency_name=names.get(r['agency_id'],'기록 없음')))
    grouped=[]
    for year,rows in sorted(payroll.items(),reverse=True):
        grouped.append(dict(season=year,rows=rows,base=sum(r['base_krw'] for r in rows),paid=sum(r['paid_krw'] for r in rows),unpaid=sum(r['due_krw']-r['paid_krw'] for r in rows)))
    milestones=[]
    if entry.get('first_day') is not None:milestones.append(dict(season=entry['first_season'],agency=entry['first_agency'],title='최초 프로 데뷔 · '+entry['route']))
    for h in history:
        if h['from_agency']!=h['to_agency'] and (h['from_agency'] or h['to_agency']):
            milestones.append(dict(season=professional_entry_season(c,h['absolute_day']) if h['kind']=='debut' else game_date(c,h['absolute_day']).season,agency=names.get(h['to_agency'],'미소속'),title=EVENTS.get(h['kind'],'소속 변경')+' · '+names.get(h['from_agency'],'미소속')+' → '+names.get(h['to_agency'],'미소속')))
    for r in rings:milestones.append(dict(season=r['season'],agency=r['agency_name'],title='포스트시즌 우승 · 우승 반지 1개'))
    for a in awards:milestones.append(dict(season=a['season'],agency=names.get(a['awarded_agency_id'],'기록 없음'),title=a['label']))
    role_data=season_roles(c,person)
    for (year,agency),data in role_data.items():
        if data['roles']=={'trainee'}:milestones.append(dict(season=year,agency=names.get(agency,'기록 없음'),title='연습생 활동'))
    return dict(role_seasons=[dict(season=key[0],agency_id=key[1],roles=sorted(value['roles']),debut=value['debut']) for key,value in role_data.items()],today=date.absolute_day if date else -1,events=events,salary_payments=grouped,milestones=sorted(milestones,key=lambda r:r['season']))
