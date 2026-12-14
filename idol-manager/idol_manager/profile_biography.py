"""Person-scoped, read-only contract and first professional entry projection."""
from .game_clock import game_date

ROLES={'first_team':'1군','second_team':'2군','pro_pending':'프로 편성 대기','trainee':'연습생',
       'fa':'FA','retired':'은퇴','unassigned':'미소속'}

def professional_entry_season(c,day):
    """Display debut season by regular-season boundary, not signing date."""
    date=game_date(c,day)
    return date.season+int(date.is_postseason or date.is_offseason)

def biography(c,person,identity,date,draft,annual_drafts):
    """Return the same current contract used by the detail tab, plus summary rows.

    A forward-only accounting seed is not evidence of someone's first signing.
    A paid trainee's contract may remain draft_trainee even after logged debut.
    """
    now=date.absolute_day if date else -1
    contracts=[dict(r) for r in c.execute('''SELECT x.*,a.name agency_name,t.start_season,t.end_season,
        t.source term_source FROM finance_contracts x JOIN agencies a ON a.id=x.agency_id
        LEFT JOIN market_terms t ON t.contract_id=x.id WHERE x.person_id=? ORDER BY x.start_day,x.id''',(person,))]
    history=[dict(r) for r in c.execute('''SELECT h.*,a.name to_name FROM market_history h
        LEFT JOIN agencies a ON a.id=h.to_agency WHERE h.person_id=? AND h.absolute_day<=?
        ORDER BY h.absolute_day,h.rowid''',(person,now))]
    valid=[r for r in contracts if r['start_day']<=now and (r['end_day'] is None or r['end_day']>r['start_day'])]
    current=next((r for r in reversed(valid) if r['agency_id']==identity['agency_id']
                  and (r['end_day'] is None or r['end_day']>now)),None) if identity['agency_id'] else None
    by_id={r['id']:r for r in valid}
    entries=[];unknown_before=[]
    for contract in valid:
        if contract['kind']!='pro':continue
        if contract['source']=='master_first_pro_30m_forward_only' or contract['term_source'] in ('transfer','renewal'):
            unknown_before.append(contract['start_day']);continue
        events=[r for r in history if r['contract_id']==contract['id'] and r['to_agency']==contract['agency_id']
                and r['absolute_day']==contract['start_day']]
        event=next((r for r in events if r['kind'] in ('founding_contract','founding_auto_contract','debut','fa')),None)
        entries.append((contract['start_day'],contract['agency_name'],contract,event))
    for event in history:
        if event['kind']=='debut' and event['to_agency']:
            entries.append((event['absolute_day'],event['to_name'],by_id.get(event['contract_id']),event))
    first=min(entries,key=lambda r:r[0]) if entries else None
    career=c.execute('''SELECT EXISTS(SELECT 1 FROM professional_history WHERE person_id=?),
        (SELECT debut_season FROM market_careers WHERE person_id=?)''',(person,person)).fetchone()
    # An earlier incomplete pro history prevents a later renewal/FA becoming a
    # falsely precise first entry. Same-day explicit debut is stronger evidence.
    if first and any(day<first[0] for day in unknown_before):first=None
    if first and career[1] is not None and career[1]<game_date(c,first[0]).season:first=None
    first_day=first[0] if first else None;route='확인 불가';agency=(first[1] or '기록 없음') if first else '기록 없음'
    if first:
        day,_,contract,event=first
        kind=event['kind'] if event else None
        if kind=='debut':route='연습생에서 프로 데뷔'
        elif kind in ('founding_contract','founding_auto_contract'):
            route='창단 드래프트'
            if draft and draft['agency_id']==contract['agency_id']:
                route+=f' {draft["round_number"]}라운드 · 전체 {draft["pick_number"]}순위'
        else:
            pick=next((p for p in annual_drafts if p.get('negotiation_id') and event
                       and p['negotiation_id']==event['related_id'] and p.get('registration')=='pro'),None)
            if pick:route=f'연간 드래프트 {pick["round_number"]}라운드 · 전체 {pick["pick_number"]}순위'
            elif kind=='fa':route='FA 계약'
    pro_known=bool(first or unknown_before or career[0] or career[1] is not None)
    trainee_day=None
    if not pro_known:
        trainee=next((r for r in valid if r['kind'] in ('free_trainee','draft_trainee')),None)
        if trainee:
            agency=trainee['agency_name'];trainee_day=trainee['start_day']
            events=[r for r in history if r['contract_id']==trainee['id'] and r['to_agency']==trainee['agency_id'] and r['absolute_day']==trainee_day]
            pick=next((p for p in annual_drafts if any(r['related_id'] in (p.get('pick_id'),p.get('negotiation_id')) for r in events if r['related_id'])),None)
            if pick:route=f'연간 드래프트 {pick["round_number"]}라운드 · 전체 {pick["pick_number"]}순위 · 연습생 입단'
            elif trainee['kind']=='draft_trainee' and draft and draft['agency_id']==trainee['agency_id']:
                route=f'창단 드래프트 {draft["round_number"]}라운드 · 전체 {draft["pick_number"]}순위 · 연습생 입단'
            else:route='연습생 자유계약' if trainee['kind']=='free_trainee' else '드래프트 연습생 계약 · 지명 기록 없음'
    def when(day):return str(game_date(c,day)) if day is not None else '기록 없음'
    status='계약 유효' if current else '계약 시작 전' if any(r['start_day']>now and r['agency_id']==identity['agency_id'] for r in contracts) else '계약 만료' if any(r['end_day'] is not None and r['end_day']<=now for r in valid) else '미계약'
    if current and current['kind']!='pro':status+=' · 연습생 계약' if identity['career_status']=='trainee' else ' · 데뷔 전 계약 승계'
    if not current:period='기록 없음';salary='현재 유효 계약 없음'
    else:
        start,end=current['start_season'],current['end_season']
        period=(f'시즌 {start} ~ {end} · {end-start+1}시즌' if start is not None and end is not None and end>=start
                else f'시즌 {start} ~ 만료 미정' if start is not None else '계약 기간 기록 없음')
        whole,remainder=divmod(current['annual_krw'],10000)
        salary=f'{whole:,}'+(f'.{remainder:04d}'.rstrip('0') if remainder else '')+'만원'
    first_season=professional_entry_season(c,first_day) if first_day is not None else None
    first_label=(f'시즌 {first_season} · 프로 데뷔' if first_season!=game_date(c,first_day).season else when(first_day)) if first_day is not None else None
    rows=[('프로 입단',first_label if first else '확인 불가 · 최초 계약 기록 부족' if pro_known else '미데뷔' if identity['career_status']=='trainee' else '기록 없음'),
          ('입단 경로',route if pro_known or trainee_day is not None else '기록 없음'),('최초 소속',agency),
          ('현재 소속',identity['agency_name'] or '소속 없음'),('선수단 구분',ROLES.get(identity['career_status'],'드래프트 후보')),
          ('계약 기간',period),('연봉',salary),('계약 상태',status)]
    return current,dict(contracts=[{k:r[k] for k in ('id','agency_id','agency_name','kind','annual_krw','start_day','end_day','start_season','end_season','source','term_source')} for r in contracts],history=[{k:r[k] for k in ('absolute_day','kind','from_agency','to_agency','contract_id','annual','related_id')} for r in history],rows=rows,first_day=first_day,first_season=first_season,first_label=first_label,first_agency=agency,route=route,status=status,trainee_day=trainee_day)
