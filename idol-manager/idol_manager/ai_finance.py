"""One read-only cash reserve policy for optional AI spending, not contract rules."""
from collections import Counter
import json
from .game_clock import current_game_date,regular_day_for
from .finance_policy import RESERVE_WEEKS
from .finance_service import cash,debt,load_rules,salary_parts,round_10000
from .market_payroll import projected_salary

def salary_reserve(annual):
    return max(salary_parts(max(0,annual),i,3,0)[3] for i in range(1,7))

def trade_cost(c,agency,agency_a,terms):
    day=current_game_date(c);side_a=agency==agency_a
    def payroll_reserve(pro,trainees):
        total=0
        for person in [pro,*trainees]:
            row=c.execute('SELECT annual_krw FROM finance_contracts WHERE person_id=? AND start_day<=? AND (end_day IS NULL OR end_day>?) ORDER BY start_day DESC LIMIT 1',(person,day.absolute_day,day.absolute_day)).fetchone()
            if row:total+=salary_reserve(row[0])
        return total
    outgoing=payroll_reserve(terms.get('pro_a' if side_a else 'pro_b'),terms.get('trainees_a' if side_a else 'trainees_b',[]))
    incoming=payroll_reserve(terms.get('pro_b' if side_a else 'pro_a'),terms.get('trainees_b' if side_a else 'trainees_a',[]))
    return max(0,incoming-outgoing),max(0,terms.get('cash',0)*(1 if side_a else -1))

def trade_affordable(c,agency,agency_a,terms,*,exclude_trade=None):
    from .annual_policy import style_for
    from .config import ROOT
    extra_payroll,fee=trade_cost(c,agency,agency_a,terms)
    return extra_payroll+fee<=available_budget(c,agency,style=style_for(ROOT,agency),exclude_trade=exclude_trade)

def budget_details(c,agency,day=None,style='balanced',*,exclude_auction=None,exclude_midseason=None,exclude_trade=None):
    day=day or current_game_date(c)
    if not day:return dict(available=0)
    runtime=c.execute('SELECT * FROM finance_runtime WHERE game_id=1').fetchone()
    rules=json.loads(runtime['rules_json']) if runtime else load_rules()
    counts=Counter(r[0] for r in c.execute('SELECT career_status FROM roster_memberships WHERE agency_id=?',(agency,)))
    weekly=counts['second_team']*rules['second_weekly_krw']+counts['trainee']*rules['trainee_weekly_krw']
    settled={(r[0],r[1]) for r in c.execute("SELECT season,week FROM finance_settlements WHERE agency_id=? AND kind='weekly' AND season>=?",(agency,day.season))}
    cycles=[(regular_day_for(c,s,w,6),s,w) for s in (day.season,day.season+1) for w in rules['pay_weeks']
            if regular_day_for(c,s,w,6)>=day.absolute_day and (s,w) not in settled]
    due,season,week=min(cycles)
    payroll=projected_salary(c,agency,season,week,include_max_bonus=True)
    weeks=sum(day.absolute_day<=regular_day_for(c,s,w,6)<=due and (s,w) not in settled
              for s in (day.season,day.season+1) for w in range(1,25))
    operating=weekly*max(RESERVE_WEEKS.get(style,2),weeks)
    if day.is_regular and (day.season,day.week) not in settled:
        incurred=0
        for role,key in (('second_team','second_weekly_krw'),('trainee','trainee_weekly_krw')):
            ids={r[0] for r in c.execute('SELECT person_id FROM development_days WHERE agency_id=? AND role=? AND absolute_day BETWEEN ? AND ?',(agency,role,day.absolute_day-day.weekday(),day.absolute_day))}
            ids.update(r[0] for r in c.execute('SELECT person_id FROM roster_memberships WHERE agency_id=? AND career_status=?',(agency,role)))
            incurred+=len(ids)*rules[key]
        operating+=max(0,incurred-weekly)
    promises=sum(salary_reserve(r[0]) for r in c.execute('''SELECT MAX(b.annual) FROM market_bids b JOIN market_auctions a ON a.id=b.auction_id
        WHERE b.agency_id=? AND a.status='open' AND a.id!=? GROUP BY a.id''',(agency,exclude_auction or '')))
    for r in c.execute('''SELECT p.person_id,p.annual,a.annual offered,a.status,a.winner FROM midseason_applications b
        JOIN midseason_players p USING(season,person_id) LEFT JOIN midseason_auctions a USING(season,person_id)
        WHERE b.agency_id=? AND b.season=? AND p.person_id!=?''',(agency,day.season,exclude_midseason or '')):
        if r['status'] in ('transferred','void') or (r['status']=='decided' and r['winner']!=agency):continue
        if c.execute('SELECT 1 FROM midseason_passes WHERE season=? AND person_id=? AND agency_id=?',(day.season,r['person_id'],agency)).fetchone():continue
        promises+=salary_reserve(r['offered'] or r['annual'])+round_10000(r['annual'],3)
    trade_cash=0
    for r in c.execute('''SELECT t.id,t.agency_a,v.terms_json FROM market_trades t JOIN market_trade_versions v ON v.trade_id=t.id AND v.version=t.version
        WHERE t.status='accepted_pending' AND (t.agency_a=? OR t.agency_b=?) AND t.id!=?''',(agency,agency,exclude_trade or '')):
        terms=json.loads(r['terms_json']);extra,fee=trade_cost(c,agency,r['agency_a'],terms)
        trade_cash+=fee;promises+=extra
    installments=0
    horizon=max(due,day.absolute_day+7*RESERVE_WEEKS.get(style,2))
    for p in c.execute("""SELECT p.* FROM market_release_plans p WHERE p.agency_id=? AND p.method='installments'
        AND NOT EXISTS(SELECT 1 FROM finance_settlements WHERE id='market:release-prepay:'||p.id||':'||p.agency_id)""",(agency,)):
        paid=c.execute('SELECT COALESCE(SUM(amount),0) FROM market_installments WHERE plan_id=?',(p['id'],)).fetchone()[0]
        count=max(0,min(10-p['paid_count'],(horizon-p['next_day'])//7+1))
        regular=round_10000(p['total'],10)
        scheduled=sum(regular if ordinal<10 else p['total']-9*regular for ordinal in range(p['paid_count']+1,p['paid_count']+count+1))
        installments+=min(max(0,p['total']-paid),max(0,scheduled))
    owed=debt(c,agency);balance=cash(c,agency)
    return dict(cash=balance,debt=owed,payroll=payroll,pay_season=season,pay_week=week,operating=operating,
                promises=promises,trade_cash=trade_cash,installments=installments,
                available=0 if owed else max(0,balance-payroll-operating-promises-trade_cash-installments))

def available_budget(c,agency,day=None,style='balanced',**kwargs):
    return budget_details(c,agency,day,style,**kwargs)['available']

def affordable(c,agency,annual=0,fee=0,*,exclude_auction=None,exclude_midseason=None,exclude_trade=None):
    from .annual_policy import style_for
    from .config import ROOT
    return salary_reserve(annual)+fee<=available_budget(c,agency,style=style_for(ROOT,agency),exclude_auction=exclude_auction,
        exclude_midseason=exclude_midseason,exclude_trade=exclude_trade)
