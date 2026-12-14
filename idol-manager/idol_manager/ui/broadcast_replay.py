"""Read-only adapter of saved judgments. Never rolls, saves or calls services."""
from collections import Counter
from dataclasses import dataclass
from .battle_view import SKILL_LABELS

@dataclass(frozen=True)
class BroadcastActor:
    person_id:str
    name:str
    agency_id:str
    photo_path:str=''

@dataclass(frozen=True)
class BroadcastFrame:
    index:int
    source:object
    score_a:int
    score_b:int

@dataclass(frozen=True)
class BroadcastRecording:
    title:str
    agencies:tuple
    actors:tuple
    frames:tuple
    final_scores:tuple
    winner_id:object
    resolution:str
    def team_actors(self,index):
        return tuple(a for a in self.actors if a.agency_id==self.agencies[index]['id'])

@dataclass(frozen=True)
class BroadcastShot:
    kind:str
    actor_id:str
    other_id:str
    caption:str
    tag:str
    important:bool=False

def adapt_recording(content,agencies,people,result,frames):
    """Snapshot cumulative *display* totals, including leader/DM/teamwork."""
    actors=tuple(BroadcastActor(p['id'],p['name'],p['agency_id'],p.get('photo_path','')) for p in people)
    totals=Counter();timeline=[];shown=0;bonus_seen=set()
    for i,frame in enumerate(frames,1):
        for event in frame.events:
            totals[event.agency_id]+=int(event.success)
            shown=max(shown,event.sequence)
        for bi,bonus in enumerate(result.teamwork):
            if bi not in bonus_seen and bonus['after_sequence']<=shown:
                totals[bonus['agency_id']]+=int(bonus['success']);bonus_seen.add(bi)
        timeline.append(BroadcastFrame(i,frame,totals[agencies[0][0]],totals[agencies[1][0]]))
    final={t['agency_id']:t['total_score'] for t in result.teams}
    # Do not replace authoritative final scores or invent a winner on forfeits.
    expected=tuple(final[a] for a,_ in agencies)
    if timeline and (timeline[-1].score_a,timeline[-1].score_b)!=expected:
        raise ValueError('저장된 최종 점수와 재생 이벤트가 일치하지 않아 기존 화면을 사용합니다.')
    return BroadcastRecording(content,tuple(dict(id=a,name=n) for a,n in agencies),actors,tuple(timeline),
                              expected,result.winner_id,result.resolution)

class BroadcastDirector:
    def __init__(self,recording):
        self.recording=recording;self.streak=Counter();self.leader=0;self.previous_kind='';self.previous_caption=''
        self.people={a.person_id:a for a in recording.actors}
        self.shots=tuple(self._frame(f) for f in recording.frames)
    def intro(self):
        r=self.recording
        if not r.actors:return None
        a=r.team_actors(0);b=r.team_actors(1)
        hero=(a or b)[0];other=(b or a)[0]
        return BroadcastShot('intro',hero.person_id,other.person_id,'두 기획사의 무대, 지금 시작합니다.','OPENING STAGE',True)
    def _frame(self,f):
        r=self.recording;events=f.source.events
        for e in events:self.streak[e.person_id]=self.streak[e.person_id]+1 if e.success else 0
        team=(f.index//3)%2
        candidates=[e for e in events if self.people.get(e.person_id) and self.people[e.person_id].agency_id==r.agencies[team]['id']]
        hero=candidates[(f.index-1)%len(candidates)] if candidates else events[-1] if events else None
        if hero is None:
            shot=self.intro()
            return BroadcastShot('versus',shot.actor_id,shot.other_id,'저장된 무대 진행 정보를 확인합니다.','SCORE CHECK')
        a=self.people[hero.person_id]
        other_team=1-next(i for i,t in enumerate(r.agencies) if t['id']==a.agency_id)
        opponents=r.team_actors(other_team)
        other=opponents[(f.index-1)%len(opponents)] if opponents else a
        diff=f.score_a-f.score_b;lead=(diff>0)-(diff<0);gap=abs(diff)
        reversal=lead and self.leader and lead!=self.leader
        if lead:self.leader=lead
        remaining=len(r.frames)-f.index
        phase={'main':'주요','support':'일반','leader':'리더 추가','deathmatch':'데스매치'}.get(hero.phase,hero.phase)
        skill=SKILL_LABELS.get(hero.skill,hero.skill)
        important=False
        if reversal:
            kind,tag,caption,important='turnover','LEAD CHANGE','승부가 뒤집혔습니다!',True
        elif hero.phase=='deathmatch':
            kind,tag,caption,important='climax','SUDDEN DEATH',f'데스매치 {f.source.round_number}차 · {a.name}, {skill} '+('성공!' if hero.success else '실패, 다음 판정을 기다립니다.'),True
        elif 0<remaining<=5 and gap<=5:
            # Potential remaining attempts, not their future success values.
            trailing=r.agencies[1 if diff>0 else 0]['id']
            possible=sum(sum(e.agency_id==trailing for e in future.source.events) for future in r.frames[f.index:])
            if gap<=possible:
                kind,tag,caption,important='climax','FINAL STAGE',f'남은 {remaining}틱 · '+('동점, 마지막 무대에 시선이 모입니다.' if gap==0 else f'{gap}점 차, 마지막 무대를 지켜봅니다.'),True
            else:kind,tag,caption='versus','SCORE CHECK',f'{gap}점 차 · 마지막까지 무대를 이어갑니다.'
        elif diff==0 and f.index>1:
            kind,tag,caption,important='versus','TIED SCORE','양 팀 동점! 다시 원점입니다!',True
        elif hero.success and self.streak[a.person_id]>=4:
            kind,tag,caption='highlight','ON A ROLL',f'{a.name}, {self.streak[a.person_id]}회 연속 성공!'
        elif f.index%8==0:
            kind,tag,caption='versus','SCORE CHECK',f'현재 {gap}점 차 · 두 팀의 무대를 함께 봅니다.'
        elif f.index%7==1:
            kind,tag,caption='intro','ARTIST FOCUS',f'이번 무대의 주인공은 {a.name}!'
        elif hero.success and f.index%3==0:
            kind,tag,caption='highlight','STAGE HIGHLIGHT',f'{a.name} · {phase} {skill} 성공!'
        else:
            kind,tag,caption='focus','ABILITY CHECK',f'{a.name} · {phase} {skill} '+('성공, 무대를 이어갑니다.' if hero.success else '실패, 다음 무대를 준비합니다.')
        if kind==self.previous_kind and not important:kind='versus' if kind=='focus' else 'focus'
        if caption==self.previous_caption:caption+=f' · {f.index}번째 무대'
        self.previous_kind,self.previous_caption=kind,caption
        return BroadcastShot(kind,a.person_id,other.person_id,caption,tag,important)
    def result(self):
        r=self.recording
        if not r.actors:return None
        counts=Counter(e.person_id for f in r.frames for e in f.source.events if e.success)
        contenders=[a for a in r.actors if a.agency_id==r.winner_id] or list(r.actors)
        hero=max(contenders,key=lambda a:counts[a.person_id])
        others=[a for a in r.actors if a.agency_id!=hero.agency_id]
        other=others[0] if others else hero
        name=next((a['name'] for a in r.agencies if a['id']==r.winner_id),None)
        caption=name+' 승리!' if name else '양측 몰수 · 저장된 결과 확인' if r.resolution=='double_forfeit' else '저장된 경기 결과'
        return BroadcastShot('result',hero.person_id,other.person_id,caption,'FINAL RESULT',True)
