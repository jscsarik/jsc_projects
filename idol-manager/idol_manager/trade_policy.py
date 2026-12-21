from .game_clock import game_date,regular_day_for,season_start,season_end
"""Public roster fit, season limits and durable one-shot trade decisions."""
import hashlib,json,random,secrets
from .market_rules import market_salary
from .game_clock import GameDate,current_game_date

V21_STATEMENTS=(
'''CREATE TABLE trade_rng(game_id INTEGER PRIMARY KEY REFERENCES game(id) ON DELETE CASCADE,state_json TEXT NOT NULL)''',
'''CREATE TABLE trade_decisions(game_id INTEGER NOT NULL REFERENCES game(id) ON DELETE CASCADE,
 decision_key TEXT NOT NULL,probability REAL NOT NULL,roll REAL NOT NULL,accepted INTEGER NOT NULL,
 PRIMARY KEY(game_id,decision_key))''',
"CREATE INDEX trade_season_lookup ON market_trades(status,executed_day,agency_a,agency_b)",
)
ACTIVE=('proposed','countered','accepted_pending')
PRO=('first_team','second_team','pro_pending')

def acceptance_probability(ratio):
    r=ratio-1
    return max(0.,min(1.,.7*(1+(4 if r<0 else 1.5)*r)))

def decision(c,key,probability):
    row=c.execute('SELECT accepted FROM trade_decisions WHERE game_id=1 AND decision_key=?',(key,)).fetchone()
    if row:return bool(row[0])
    if not c.in_transaction:c.execute('BEGIN IMMEDIATE')
    # Recheck after acquiring the writer lock (also covers independent callers).
    row=c.execute('SELECT accepted FROM trade_decisions WHERE game_id=1 AND decision_key=?',(key,)).fetchone()
    if row:return bool(row[0])
    row=c.execute('SELECT state_json FROM trade_rng WHERE game_id=1').fetchone()
    rng=random.Random()
    if row:
        def tuples(v):return tuple(map(tuples,v)) if isinstance(v,list) else v
        rng.setstate(tuples(json.loads(row[0])))
    else:rng.seed(secrets.randbits(256))
    roll=rng.random();accepted=roll<probability
    c.execute('INSERT OR REPLACE INTO trade_rng VALUES (1,?)',(json.dumps(rng.getstate()),))
    c.execute('INSERT INTO trade_decisions VALUES (1,?,?,?,?)',(key,probability,roll,int(accepted)))
    return accepted

def season_slots(c,agency,excluding=None):
    """Count completed trades in the current half plus pending reservations."""
    current=current_game_date(c)
    def period(day):return day.season,day.day_in_season>=day.maintenance_start+7
    count=0
    for t in c.execute("SELECT id,status,executed_day FROM market_trades WHERE (agency_a=? OR agency_b=?) AND status IN ('completed','accepted_pending')",(agency,agency)):
        if t['id']==excluding:continue
        if t['status']=='accepted_pending' or (t['executed_day'] is not None and period(game_date(c,t['executed_day']))==period(current)):count+=1
    return count

def validate_slots(c,a,b,excluding=None):
    for agency in (a,b):
        if season_slots(c,agency,excluding)>=2:raise ValueError('기획사당 전반기·후반기 트레이드는 각각 최대 2회입니다. 예약된 거래도 포함합니다.')

def busy(c,agency):
    return c.execute("SELECT 1 FROM market_trades WHERE (agency_a=? OR agency_b=?) AND status IN ('proposed','countered','accepted_pending')",(agency,agency)).fetchone() is not None

def weekly_proposed(c,agency,day):
    return c.execute('SELECT 1 FROM market_trades WHERE agency_a=? AND created_day=?',(agency,day)).fetchone() is not None

def coverage(members):
    if not members:return [0.]*8
    result=[]
    for i in range(8):
        values=sorted((p['skills'][i] for p in members),reverse=True)
        result.append(.4*values[0]+.35*sum(values[:2])/2+.25*sum(values[:5])/5)
    return result

def quality(members):
    def score(group):
        values=coverage(group)
        return .65*sum(values)/8+.35*sum(sorted(values)[:2])/2
    first=[p for p in members if p['career_status']=='first_team']
    return .6*score(members)+.4*score(first)

def trade_value(person):
    """Public ability value, independent of contract salary and hidden potential."""
    from .finance_service import round_10000
    skills=person['skills'];top=sum(sorted(skills)[-2:])
    return max(10000,round_10000(market_salary(skills,person['age'])*(65*sum(skills)+140*top),48000))

def exchange(members,outgoing,incoming):
    remaining=[p for p in members if p['id']!=outgoing['id']]
    replacement=dict(incoming,career_status=outgoing['career_status'])
    before=quality(members);without=quality(remaining);after=quality(remaining+[replacement])
    # Unique specialists cost more to lose; redundant roles have a smaller loss.
    give=trade_value(outgoing)+max(0,before-without)*1500000
    receive=trade_value(incoming)+max(0,after-without)*1500000
    return give,receive,after-before

def useful(members,outgoing,incoming):
    values=coverage(members);weak=min(range(8),key=lambda i:values[i])
    return (max(values)-min(values)>=8 and min(values)<75
        and incoming['skills'][weak]>=outgoing['skills'][weak]+8
        and exchange(members,outgoing,incoming)[2]>=.5)

def assess(members,outgoing,incoming,extras_out=(),extras_in=(),payment=0):
    give,receive,gain=exchange(members,outgoing,incoming)
    give+=sum(trade_value(p)*.5 for p in extras_out)+max(0,payment)
    receive+=sum(trade_value(p)*.5 for p in extras_in)+max(0,-payment)
    return dict(give=give,receive=receive,composition_gain=gain,ratio=receive/max(1,give))


def balanced_offer(c,a,b,outgoing,incoming,people):
    """Balance public asset values before inviting either a human or an AI."""
    from .market_service import _trade_validate
    from .ai_finance import trade_affordable
    players={p['id']:p for p in people}
    teams={agency:[p for p in people if p['agency_id']==agency and p['career_status'] in PRO] for agency in (a,b)}
    terms=dict(pro_a=outgoing['id'],pro_b=incoming['id'],cash=0,trainees_a=[],trainees_b=[])
    va,vb=trade_value(outgoing),trade_value(incoming)
    weaker=a if va<vb else b
    candidates=sorted((p for p in people if p['agency_id']==weaker and p['career_status']=='trainee' and p['age']<26),key=lambda p:(-trade_value(p),p['id']))
    def check(cash):
        given,received=va+max(0,cash),vb+max(0,-cash)
        if min(given,received)<.9*max(given,received):return None
        proposal=dict(terms,cash=cash)
        extras_a=[players[p] for p in terms['trainees_a']];extras_b=[players[p] for p in terms['trainees_b']]
        for agency,own,other,given,received,payment in ((a,outgoing,incoming,extras_a,extras_b,cash),(b,incoming,outgoing,extras_b,extras_a,-cash)):
            value=assess(teams[agency],own,other,given,received,payment)
            if value['ratio']<.9 or value['composition_gain']<-.5:return None
        if not trade_affordable(c,a,a,proposal) or not trade_affordable(c,b,a,proposal):return None
        try:_trade_validate(c,a,b,proposal)
        except ValueError:return None
        return proposal
    # Similar assets need no token compensation. Otherwise close the whole gap.
    if min(va,vb)>=.9*max(va,vb):
        offer=check(0)
        if offer:return offer
    for count in range(4):
        from .finance_service import round_10000
        offer=check(round_10000(int(vb-va)))
        if offer:return offer
        if count==3:break
        remaining=abs(vb-va)
        candidate=next((p for p in candidates if trade_value(p)*.5<=remaining),None)
        if candidate is None:break
        candidates.remove(candidate)
        key='trainees_a' if weaker==a else 'trainees_b'
        terms[key].append(candidate['id'])
        if weaker==a:va+=trade_value(candidate)*.5
        else:vb+=trade_value(candidate)*.5
    return None


def evaluate(c,trade,agency,terms,people):
    a=agency==trade['agency_a'];players={p['id']:p for p in people}
    own=terms['pro_a' if a else 'pro_b'];incoming=terms['pro_b' if a else 'pro_a']
    members=[p for p in people if p['agency_id']==agency and p['career_status'] in PRO]
    payment=terms.get('cash',0)*(1 if a else -1)
    value=assess(members,players[own],players[incoming],
        [players[p] for p in terms.get('trainees_a' if a else 'trainees_b',())],
        [players[p] for p in terms.get('trainees_b' if a else 'trainees_a',())],payment)
    gain=value['composition_gain'];probability=acceptance_probability(value['ratio']) if gain>=-.5 else 0.
    key='accept:'+trade['id']+':'+agency+':'+hashlib.sha256(json.dumps(terms,sort_keys=True).encode()).hexdigest()
    accepted=decision(c,key,probability) if gain>=-.5 else False
    return dict(value,probability=probability,action='accept' if accepted else 'reject')
