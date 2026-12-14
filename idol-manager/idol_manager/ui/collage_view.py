"""One soft-edged photo ensemble. Reads saved trials; never calculates a match."""
import math,time
from collections import Counter,OrderedDict,deque
from dataclasses import dataclass,field
from PySide6.QtCore import Qt,QSize,QRectF,QPointF,QVariantAnimation,QAbstractAnimation,QEasingCurve,Signal
from PySide6.QtGui import QColor,QFont,QFontMetrics,QImage,QPixmap,QPainter,QPen,QLinearGradient,QRadialGradient,QPainterPath
from PySide6.QtWidgets import QWidget,QLabel,QProgressBar,QToolTip
from .collage_layout import partition,shares,team_fraction,Cell
from .broadcast_photos import BroadcastPhotos

SKILLS=dict(zip(('vocal','dance','rap','entertainment','appearance','physique','intelligence','leadership'),
                ('보컬','댄스','랩','예능','외모','신체','지성','리더십')))
PURPLE=QColor('#9562bb');MINT=QColor('#439f9e')

class TextValue:
    """Compatibility for the existing stage's display-only score adapter."""
    def __init__(self,text=''):self.value=text
    def setText(self,text):self.value=str(text)
    def text(self):return self.value
    def setToolTip(self,text):pass

@dataclass
class Participant:
    person:dict
    successes:int=0
    phase_successes:Counter=field(default_factory=Counter)
    last_success:object=None
    state:TextValue=field(default_factory=TextValue)
    score:TextValue=field(default_factory=TextValue)
    def update_score(self):self.score.setText(str(self.successes))

@dataclass
class Team:
    identity:str
    name:str
    cards:list
    total:TextValue=field(default_factory=TextValue)

def feather_mask():
    image=QImage(128,160,QImage.Format.Format_ARGB32_Premultiplied);image.fill(Qt.GlobalColor.transparent)
    p=QPainter(image);p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen);p.setBrush(Qt.GlobalColor.white);p.drawRoundedRect(QRectF(0,0,128,160),15,15)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    for rect,start,end in (
        (QRectF(0,0,13,160),QPointF(0,0),QPointF(13,0)),
        (QRectF(115,0,13,160),QPointF(128,0),QPointF(115,0)),
        (QRectF(0,0,128,12),QPointF(0,0),QPointF(0,12)),
        (QRectF(0,144,128,16),QPointF(0,160),QPointF(0,144))):
        gradient=QLinearGradient(start,end);gradient.setColorAt(0,QColor(255,255,255,0));gradient.setColorAt(1,QColor(255,255,255,255))
        p.fillRect(rect,gradient)
    p.end()
    return image

class CollageBattleView(QWidget):
    """Same public replay interface as BattleView; one painter and one tween."""
    profile_requested=Signal(str)
    is_photo_collage=True
    def __init__(self,photos,parent=None):
        super().__init__(parent)
        self.photos=photos;self.cards={};self.teams=[];self.logs=deque(maxlen=5)
        self.setObjectName('battleStage');self.setAccessibleName('활약도 포토 콜라주 무대')
        self.setMinimumSize(0,0);self.setMouseTracking(True)
        self.content=QLabel('',self);self.phase=QLabel('',self);self.log=QLabel('',self)
        self.progress=QProgressBar(self);self.progress.setRange(0,60)
        for w in (self.content,self.phase,self.log,self.progress):w.hide()
        self.animation=QVariantAnimation(self);self.animation.setStartValue(0.);self.animation.setEndValue(1.)
        # A continuous clock, not a tween restarted on every point. The motion
        # integrator keeps its position AND velocity when a new goal arrives.
        self.animation.setDuration(2000);self.animation.setLoopCount(-1)
        self.animation.setEasingCurve(QEasingCurve.Type.Linear);self.animation.valueChanged.connect(self._tween)
        self.pulse_animation=QVariantAnimation(self);self.pulse_animation.setStartValue(0.);self.pulse_animation.setEndValue(1.)
        self.pulse_animation.setDuration(420);self.pulse_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.pulse_animation.valueChanged.connect(self._pulse_tick)
        self._motion_time=0.;self._velocity={};self._anchors={}
        self._start={};self._target={};self._current={};self._planned={};self._weights={}
        self._fraction=.5;self._layout_fraction=.5;self._scores=(0,0);self._seen=set();self._restored_sequence=None;self.shown_sequence=0;self.teamwork=()
        self.effects='normal';self.adaptive_low=False;self.finished=False;self._closed=False
        self._pulse=1.;self._successful=set();self._latest='무대를 준비하고 있습니다.'
        self._last_update=0.;self._hover=None
        self._sprites=OrderedDict();self._sprite_ids={};self._mask=feather_mask();self._photo_cache=None
        self.layout_recalculations=0;self.sprite_builds=0;self.paint_ms=deque(maxlen=1200)
        self._recent_costs=deque(maxlen=24)
    @property
    def layout_rects(self):return dict(self._current)
    @property
    def target_rects(self):return dict(self._target)
    @property
    def weights(self):return dict(self._weights)
    def minimumSizeHint(self):return QSize(0,0)
    def sizeHint(self):return QSize(900,600)
    def configure(self,content,agencies,people,teamwork=()):
        self.clear_animations();self._seen.clear();self._restored_sequence=None;self.shown_sequence=0;self.teamwork=teamwork
        self.content.setText(content);self.phase.setText('무대 준비');self.progress.setValue(0)
        self.cards={p['id']:Participant(dict(p)) for p in people}
        self.teams=[Team(a,name,[self.cards[p['id']] for p in people if p['agency_id']==a]) for a,name in agencies]
        # Regular games have two teams. No game-format decisions are made here.
        self.logs.clear();self.finished=False;self._successful=set();self._latest='함께 빛날 무대를 시작합니다.'
        self.log.setText(self._latest);self._planned={};self._current={};self._start={};self._target={}
        self._sprite_ids={};self._anchors={};self._velocity={};self.adaptive_low=False;self._recent_costs.clear()
        self._ensure_photos();self._team_scores(animate=False)
        self._anchors=dict(self._target)
        self._refresh_sprites();self.update()
    def _ensure_photos(self):
        if not self.cards:return
        if self._photo_cache is None:
            self._photo_cache=BroadcastPhotos(self.photos.root,self.photos.cache_dir.parent/'collage_thumbnails',self.photos.database,self)
            self._photo_cache.changed.connect(self._refresh_sprites)
        paths=[c.person.get('photo_path','') for c in self.cards.values()]
        # Pixel sources remain stored exactly as they were, but are not rendered
        # or replaced with invented photographs by this photo-only view.
        self._photo_cache.preload([p for p in paths if p and not p.startswith('pixel:')],self.effects)
    def _refresh_sprites(self):
        if self._closed or not self._photo_cache:return
        for identity,card in self.cards.items():
            path=card.person.get('photo_path','')
            source=self._photo_cache.get(path) if path and not path.startswith('pixel:') else None
            if source is None or source.isNull():
                self._sprite_ids.pop(identity,None);continue
            key=source.cacheKey()
            self._sprite_ids[identity]=key
            if key in self._sprites:
                self._sprites.move_to_end(key);continue
            image=QImage(source.size(),QImage.Format.Format_ARGB32_Premultiplied);image.fill(Qt.GlobalColor.transparent)
            local=QPixmap(source);local.setDevicePixelRatio(1.)
            p=QPainter(image);p.drawPixmap(image.rect(),local)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            p.drawImage(QRectF(image.rect()),self._mask,QRectF(self._mask.rect()));p.end()
            self._sprites[key]=QPixmap.fromImage(image);self.sprite_builds+=1
            while len(self._sprites)>24 or self.sprite_bytes()>48*1024*1024:self._sprites.popitem(last=False)
        self.update()
    def sprite_bytes(self):return sum(p.width()*p.height()*4 for p in self._sprites.values())
    def set_effects(self,level):
        level=level if level in ('off','low','normal','high') else 'normal'
        if level==self.effects:return
        self.effects=level
        self.clear_animations();self._ensure_photos();self.update()
    def show_frame(self,frame):
        if self._closed or self.finished:return
        successful=set();new=[]
        for event in frame.events:
            if event.sequence in self._seen or (self._restored_sequence is not None and event.sequence<=self._restored_sequence):continue
            self._seen.add(event.sequence);self.shown_sequence=max(self.shown_sequence,event.sequence)
            card=self.cards.get(event.person_id)
            if card is None:continue
            card.successes+=int(event.success);card.phase_successes[event.phase]+=int(event.success)
            card.last_success=event.success;card.update_score();card.state.setText('성공 +1' if event.success else '실패')
            if event.success:successful.add(event.person_id)
            label={'leader':'리더 추가','deathmatch':'데스매치'}.get(event.phase,SKILLS.get(event.skill,event.skill))
            text=card.person['name']+' · '+label+(' 성공 +1' if event.success else ' 실패')
            self.logs.append(text);new.append((event.success,text))
        if new:
            self._latest=next((text for success,text in reversed(new) if success),new[-1][1])
            self.log.setText(self._latest)
        self.phase.setText(f'데스매치 {frame.round_number}차 · {frame.tick}틱' if frame.phase=='deathmatch' else f'무대 진행 · {frame.tick} / 60')
        self.progress.setValue(60 if frame.phase=='deathmatch' else min(60,frame.tick))
        if successful and self.effects!='off':
            self._successful=successful;self.pulse_animation.stop();self._pulse=0.;self.pulse_animation.start()
        self._team_scores()
    def _team_scores(self,animate=True):
        for team in self.teams:
            bonus=sum(int(b['success']) for b in self.teamwork if b['agency_id']==team.identity and b['after_sequence']<=self.shown_sequence)
            team.total.setText(str(sum(c.successes for c in team.cards)+bonus))
        self._scores=tuple(int(t.total.text()) for t in self.teams[:2])
        if len(self._scores)<2:self._scores=self._scores+(0,)*(2-len(self._scores))
        ids=[[c.person['id'] for c in t.cards] for t in self.teams[:2]]
        while len(ids)<2:ids.append([])
        contributions={p:c.successes for p,c in self.cards.items()}
        fraction=team_fraction(*self._scores);weights={};areas={}
        for team,people in enumerate(ids):
            local=shares([contributions[p] for p in people])
            weights.update(zip(people,local))
            areas.update((p,w*(fraction if team==0 else 1-fraction)) for p,w in zip(people,local))
        # Always retain the exact target. Buffering belongs to displayed motion,
        # not to the score or target shares (no dropped small contributions).
        changed=(not animate or self._planned.keys()!=areas.keys() or
                 abs(fraction-self._layout_fraction)>1e-10 or
                 any(abs(areas[p]-self._planned[p].area)>1e-10 for p in areas))
        self._weights=weights;self._fraction=fraction
        if changed:
            cells,_,_=partition(ids,contributions,self._scores)
            self._planned=cells;self._layout_fraction=fraction;self.layout_recalculations+=1
        goal=self._planned
        if not self._current or not animate or self.effects=='off':
            self.animation.stop();self._current=dict(goal);self._target=dict(goal);self._start=dict(goal);self._pulse=1.
            self.update();return
        if changed:
            self._target=dict(goal)
            if self.animation.state()==QAbstractAnimation.State.Stopped:
                self._motion_time=time.perf_counter();self.animation.start()
        self.update()
    def _tween(self,value):
        now=time.perf_counter();dt=min(.08,max(0.,now-self._motion_time));self._motion_time=now
        self._advance_territories(dt)
        fps=20 if self.effects=='low' or self.adaptive_low else 30
        if now-self._last_update>=1/fps:
            self._last_update=now;self.update()
    def _advance_territories(self,dt):
        # Analytic critically damped spring: ~95% in 1.6s, ~99% in 2.2s.
        # No overshoot from rest; persistent velocity cushions rapid
        # alternation and avoids a fresh ease-in after every scoring event.
        omega=3.;decay=math.exp(-omega*dt);settled=True;current={}
        for identity,goal in self._target.items():
            old=self._current.get(identity,goal);velocity=self._velocity.get(identity,0.)
            error=old.area-goal.area;c=velocity+omega*error
            area=goal.area+(error+c*dt)*decay
            velocity=(velocity-omega*c*dt)*decay
            self._velocity[identity]=velocity
            # Only area is rendered. Keep harmless valid geometry for adapters.
            current[identity]=Cell(goal.x,goal.y,goal.width,max(0.,area)/max(goal.width,1e-12))
            if abs(area-goal.area)>1e-5 or abs(velocity)>1e-5:settled=False
        self._current=current
        if settled:
            self._current=dict(self._target);self._velocity.clear();self.animation.stop();self.update()
    def _pulse_tick(self,value):
        self._pulse=float(value);self.update()
    def final_counts(self,counts,phase_counts=None):
        self.shown_sequence=float('inf');self.finished=True;self._successful=set()
        for identity,card in self.cards.items():
            card.successes=counts[identity];card.phase_successes=Counter((phase_counts or {}).get(identity,{}));card.update_score();card.state.setText('경기 종료')
        self.phase.setText('무대 완료 · 최종 기록');self.progress.setValue(60)
        self._latest='끝까지 빛난 모든 출연자에게 박수를!';self.log.setText(self._latest)
        self._team_scores(animate=False)
    def restore_progress(self,counts,phase_counts,sequence,frame,finished=False):
        for identity,card in self.cards.items():
            card.successes=counts[identity];card.phase_successes=Counter(phase_counts.get(identity,{}));card.update_score()
        self._seen.clear();self._restored_sequence=sequence if sequence else None
        self.shown_sequence=float('inf') if finished else sequence;self.finished=finished;self._successful=set()
        self.progress.setValue(60 if finished or (frame and frame.phase=='deathmatch') else min(60,frame.tick) if frame else 0)
        self.phase.setText('무대 완료' if finished else f'무대 진행 · {self.progress.value()} / 60')
        self._latest='저장된 같은 무대를 이어서 봅니다.';self.log.setText(self._latest)
        self._team_scores(animate=False)
    def pause(self,paused):
        for animation in (self.animation,self.pulse_animation):
            if paused and animation.state()==QAbstractAnimation.State.Running:animation.pause()
            elif not paused and animation.state()==QAbstractAnimation.State.Paused:
                self._motion_time=time.perf_counter();animation.resume()
    def clear_animations(self):
        self.animation.stop();self.pulse_animation.stop();self._velocity.clear()
        if self._target:self._current=dict(self._target)
        self._pulse=1.;self._successful=set();self.update()
    def refresh_photos(self):self._refresh_sprites()
    def shutdown(self):
        self._closed=True;self.clear_animations()
        if self._photo_cache:self._photo_cache.close()
        self._sprites.clear();self._sprite_ids.clear()
    def closeEvent(self,event):
        self.shutdown();super().closeEvent(event)
    def _arena(self):return QRectF(14,68,max(1,self.width()-28),max(1,self.height()-148))
    def _cell_rect(self,cell):
        r=self._arena()
        return QRectF(r.x()+cell.x*r.width(),r.y()+cell.y*r.height(),cell.width*r.width(),cell.height*r.height())
    def _portrait_rect(self,identity,cell,sprite):
        cell=self._anchors.get(identity,cell)
        box=self._cell_rect(cell).adjusted(3,3,-3,-3)
        aspect=sprite.width()/max(1,sprite.height()) if sprite else .72
        # Preserve the entire source photograph, including off-center faces.
        # Keep the initial portrait allocation throughout the match, independent
        # of the changing territory. Resizing the window still scales the stage.
        arena=self._arena()
        desired=max(1,cell.area*arena.width()*arena.height()*.70)
        width=math.sqrt(desired*aspect);height=width/aspect
        cx=box.center().x();cy=box.center().y()
        if len(self.cards)>2:
            ordinal=list(self.cards).index(identity)
            cy+=(1 if ordinal%2 else -1)*min(9,box.height()*.025)
        team=next((t for t in self.teams if self.cards[identity] in t.cards),None)
        members=[self._anchors[p.person['id']] for p in team.cards if p.person['id'] in self._anchors] if team else [cell]
        left=arena.x()+min((c.x for c in members),default=0)*arena.width()
        right=arena.x()+max((c.x+c.width for c in members),default=1)*arena.width()
        max_width=max(1,2*min(cx-left,right-cx)*1.06)
        max_height=max(1,2*min(cy-arena.top(),arena.bottom()-cy)*1.06)
        if team and len(team.cards)==2:max_width=min(max_width,box.width()*1.06)
        fit=min(1,max_width/width,max_height/height)
        width*=fit;height*=fit
        return QRectF(cx-width/2,cy-height/2,width,height)
    def _text(self,p,rect,text,size,color,bold=False,align=Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter):
        p.setFont(QFont('Malgun Gothic',size,QFont.Weight.Bold if bold else QFont.Weight.Normal));p.setPen(QColor(color))
        p.drawText(rect,align,text)
    def _draw_photo(self,p,identity,cell):
        card=self.cards[identity];team=next((i for i,t in enumerate(self.teams) if card in t.cards),0)
        color=PURPLE if team==0 else MINT
        sprite=self._sprites.get(self._sprite_ids.get(identity))
        rect=self._portrait_rect(identity,cell,sprite)
        strength=(1-self._pulse) if identity in self._successful else 0.
        if self.effects!='off' and strength>0:
            radius=max(rect.width(),rect.height())*.56+10
            glow=QRadialGradient(rect.center(),radius)
            a=QColor(color);a.setAlpha(18+int(42*strength));glow.setColorAt(0,a);glow.setColorAt(1,QColor(color.red(),color.green(),color.blue(),0))
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(glow);p.drawEllipse(rect.center(),radius,radius)
        p.save()
        # Shared stage, without hard per-cell clipping: cached feather margins
        # blend where neighboring portraits overlap. Stable centers and bounded
        # extents keep faces separate; contributors are painted last.
        if sprite:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,True)
            p.drawPixmap(rect,sprite,QRectF(sprite.rect()))
        else:
            radius=min(rect.width(),rect.height())*.52
            gradient=QRadialGradient(rect.center(),radius)
            a=QColor(color);a.setAlpha(28);gradient.setColorAt(0,a);gradient.setColorAt(1,QColor(color.red(),color.green(),color.blue(),0))
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(gradient);p.drawEllipse(rect.center(),radius,radius)
            self._text(p,rect,'♪',max(14,min(38,int(rect.width()/4))),color,False,Qt.AlignmentFlag.AlignCenter)
        p.restore()
        width=min(self._cell_rect(self._anchors.get(identity,cell)).width()-8,max(52,rect.width()+14))
        chip=QRectF(rect.center().x()-width/2,min(self._arena().bottom()-20,rect.bottom()-23),width,23)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(255,255,255,220));p.drawRoundedRect(chip,11,11)
        p.setFont(QFont('Malgun Gothic',9,QFont.Weight.Bold))
        text=QFontMetrics(p.font()).elidedText(card.person['name']+' · '+str(card.successes),Qt.TextElideMode.ElideRight,max(1,int(width-10)))
        self._text(p,chip,text,9,color,True,Qt.AlignmentFlag.AlignCenter)
        if strength>.02 and self.effects!='off':
            self._text(p,QRectF(rect.center().x()-22,rect.top()+10,44,28),'+1',14,
                       QColor(color.red(),color.green(),color.blue(),int(230*strength)),True,Qt.AlignmentFlag.AlignCenter)
    def paintEvent(self,event):
        start=time.perf_counter()
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg=QLinearGradient(0,0,self.width(),self.height())
        bg.setColorAt(0,QColor('#f0e4fa'));bg.setColorAt(.48,QColor('#fff6fb'));bg.setColorAt(1,QColor('#e1f4f2'))
        p.fillRect(self.rect(),bg)
        p.setPen(Qt.PenStyle.NoPen)
        for x,y,r in ((.18,.23,.27),(.78,.24,.28),(.5,.72,.32)):
            g=QRadialGradient(QPointF(self.width()*x,self.height()*y),self.width()*r)
            g.setColorAt(0,QColor(255,255,255,145));g.setColorAt(1,QColor(255,255,255,0));p.setBrush(g)
            p.drawEllipse(QPointF(self.width()*x,self.height()*y),self.width()*r,self.width()*r)
        p.setFont(QFont('Malgun Gothic',9))
        title=QFontMetrics(p.font()).elidedText(self.content.text(),Qt.TextElideMode.ElideRight,max(1,self.width()-28))
        self._text(p,QRectF(14,3,self.width()-28,20),title,9,'#977da9')
        if self.teams:
            w=self.width()/2
            self._text(p,QRectF(16,25,w-28,32),self.teams[0].name+'  '+str(self._scores[0]),15,PURPLE,True)
            if len(self.teams)>1:self._text(p,QRectF(w+10,25,w-26,32),str(self._scores[1])+'  '+self.teams[1].name,15,MINT,True,Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
        if not self.cards:
            self._text(p,self._arena(),'출전 가능 선수 없음 · 저장된 결과를 확인해 주세요',13,'#987ba5',False,Qt.AlignmentFlag.AlignCenter)
        p.save();p.setClipRect(self._arena().adjusted(0,-10,0,8))
        # Both portraits and overlap order stay fixed throughout the match.
        for identity in self._current:
            self._draw_photo(p,identity,self._current[identity])
        p.restore()
        top=sorted(self.cards.values(),key=lambda c:(-c.successes,c.person['id']))[:2]
        text='현재 활약  '+ '  /  '.join(c.person['name']+' '+str(c.successes)+'회' for c in top) if any(c.successes for c in top) else '아직 첫 성공을 기다리고 있어요.'
        p.setFont(QFont('Malgun Gothic',10))
        recent=QFontMetrics(p.font()).elidedText(self._latest,Qt.TextElideMode.ElideRight,max(1,self.width()-32))
        self._text(p,QRectF(16,self.height()-70,self.width()-32,25),recent,10,'#715480',True)
        p.setFont(QFont('Malgun Gothic',9));text=QFontMetrics(p.font()).elidedText(text,Qt.TextElideMode.ElideRight,max(1,self.width()-32))
        self._text(p,QRectF(16,self.height()-44,self.width()-32,22),text,9,'#8d7b97')
        self._text(p,QRectF(16,self.height()-23,self.width()-32,18),self.phase.text()+(' · 경량 연출' if self.adaptive_low else ''),8,'#a08ba9')
        p.end()
        cost=(time.perf_counter()-start)*1000;self.paint_ms.append(cost);self._recent_costs.append(cost)
        if len(self._recent_costs)==24 and sum(self._recent_costs)/24>16:self.adaptive_low=True
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            pos=event.position()
            order=list(reversed(self._anchors))
            for identity in order:
                sprite=self._sprites.get(self._sprite_ids.get(identity))
                if self._portrait_rect(identity,self._anchors[identity],sprite).contains(pos):
                    self.profile_requested.emit(identity);break
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        hit=next((i for i in reversed(self._anchors) if self._portrait_rect(i,self._anchors[i],
                  self._sprites.get(self._sprite_ids.get(i))).contains(event.position())),None)
        if hit!=self._hover:
            self._hover=hit
            if hit:
                card=self.cards[hit];self.setCursor(Qt.CursorShape.PointingHandCursor)
                QToolTip.showText(event.globalPosition().toPoint(),card.person['name']+f' · 누적 성공 {card.successes}회',self)
            else:self.unsetCursor();QToolTip.hideText()
        super().mouseMoveEvent(event)
