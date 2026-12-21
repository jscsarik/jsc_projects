"""Camp selection from current public skills and observed growth, never PA."""
import json
from .config import SKILLS
from .game_clock import current_game_date,season_start
from .recruitment_policy import quality,fit,coverage_gain
from .recruitment_philosophy import identity

def rank_camp(players,own,philosophy):
    def key(p):
        history=p.get('camp_gains',[])
        stagnant=len(history)>=2 and not any(history[-2:])
        gain=min(20,max(0,p.get('observed_growth',0)))
        score=.30*quality(p)+.30*fit(p,philosophy)+.8*coverage_gain(p,own)+.6*gain-4*len(history)
        return (stagnant,-score,p['age'],p['id'])
    return sorted(players,key=key)

def camp_candidates(c,agency):
    day=current_game_date(c);players={};own=[]
    rows=c.execute('''SELECT r.person_id,r.career_status,i.age,a.skill,a.value FROM roster_memberships r
        JOIN idols i ON i.person_id=r.person_id JOIN abilities a ON a.person_id=r.person_id
        WHERE r.agency_id=? ORDER BY r.person_id''',(agency,)).fetchall()
    grouped={}
    for r in rows:
        p=grouped.setdefault(r['person_id'],dict(id=r['person_id'],age=r['age'],role=r['career_status'],values={}))
        p['values'][r['skill']]=r['value']
    for p in grouped.values():
        public=dict(id=p['id'],age=p['age'],skills=[p['values'][s] for s in SKILLS])
        if p['role']=='trainee':players[p['id']]=dict(public,observed_growth=0,camp_gains=[])
        else:own.append(public)
    seen={}
    for r in c.execute('''SELECT r.person_id,r.deltas_json FROM development_results r JOIN development_settlements s ON s.id=r.settlement_id
        WHERE r.agency_id=? AND r.role='trainee' AND s.kind='growth' AND s.absolute_day>=?
        ORDER BY s.absolute_day DESC,r.rowid DESC''',(agency,season_start(c,max(1,day.season-1)))):
        p=players.get(r['person_id'])
        if p and seen.get(p['id'],0)<12:
            seen[p['id']]=seen.get(p['id'],0)+1;p['observed_growth']+=sum(max(0,v) for v in json.loads(r['deltas_json']))
    for row in c.execute('SELECT results_json FROM trainee_camps WHERE agency_id=? AND season>=? ORDER BY season',(agency,max(1,day.season-2))):
        for result in json.loads(row[0]):
            if result['person_id'] in players:players[result['person_id']]['camp_gains'].append(sum(result['deltas']))
    return rank_camp(list(players.values()),own,identity(c,agency))
