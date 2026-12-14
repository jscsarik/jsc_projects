"""A single pastel stage with contribution-driven influence, using saved events."""
import math,time
from collections import OrderedDict
from PySide6.QtCore import Qt,QRectF,QPointF,QAbstractAnimation
from PySide6.QtGui import QPainter,QColor,QFont,QFontMetrics,QPen,QLinearGradient,QPainterPath,QImage
from PySide6.QtWidgets import QApplication,QToolTip
from .collage_view import CollageBattleView,PURPLE,MINT
from .influence_layout import anchors,cells,area,target_shares,fit_bias
from .photo_influence import BackgroundColors,SoftInfluenceField


def marked_name(person):
    name=person['name'].strip()
    # Some older display DTOs already carry their franchise badge.
    has_heart=name.endswith(' ♥') or name.endswith(' (프차)')
    if has_heart:name=name.rsplit(' ',1)[0]
    return ('★ ' if person.get('leader') else '')+('♥ ' if person.get('franchise') or has_heart else '')+name

def success_caption(card):
    return f'주요 성공 {card.phase_successes["main"]} · 일반 성공 {card.phase_successes["support"]}'


class TerritoryBattleView(CollageBattleView):
    """Shares replay clock, counts, photo cache and the single existing tween."""
    def __init__(self,*args,**kwargs):
        self._points={};self._bias={};self._bias_start={};self._bias_goal={};self._regions={};self._territory_key=None
        self._score_effects={};self._last_frame_events=();self._effect_progress=1.;self._bias_velocity={};self.target_influence_areas={}
        self._player_colors={};self._background_colors=BackgroundColors();self._field=SoftInfluenceField();self._last_field_update=0.
        self._field_previous=QImage();self._field_display=QImage();self._field_mix=1.;self._display_photos=OrderedDict()
        super().__init__(*args,**kwargs)
        self.setAccessibleName('아이돌 영향권 대결 무대 · 리더 ★ · 프랜차이즈 ♥')

    def configure(self,*args,**kwargs):
        self._points={};self._bias={};self._bias_start={};self._bias_goal={};self._regions={};self._territory_key=None
        self._score_effects={};self._last_frame_events=();self._bias_velocity={};self.target_influence_areas={}
        self._player_colors={};self._field.key=None
        self._field_previous=QImage();self._field_display=QImage();self._field_mix=1.;self._display_photos.clear()
        super().configure(*args,**kwargs)

    def _refresh_sprites(self):
        if self._closed:return
        super()._refresh_sprites()
        for identity,card in self.cards.items():
            source=self._photo_cache.get(card.person.get('photo_path','')) if self._photo_cache else None
            self._player_colors[identity]=self._background_colors.get(source) if source is not None and not source.isNull() else QColor('#b7b1bd')
        self._prepare_field(force=True)
        self.update()

    def _prepare_field(self,force=False):
        now=time.perf_counter()
        if not force and now-self._last_field_update<1/(12 if self.effects=='low' or self.adaptive_low else 20):return
        self._last_field_update=now
        previous=self._field_display
        # Rebuild only when the score's TARGET changes, never every motion tick.
        changed=self._field.prepare(self._points,self._bias_goal,{i:self._color(i) for i in self._points},
                            low=True,high=False)
        if changed:
            self._field_previous=previous
            self._field_mix=1. if previous.isNull() or self.effects=='off' else 0.
        if force and self.animation.state()==QAbstractAnimation.State.Stopped:self._field_mix=1.
        if changed or force:self._blend_field()

    def _blend_field(self):
        if self._field_previous.isNull() or self._field_mix>=1:
            self._field_display=self._field.image;return
        image=QImage(self._field.image.size(),QImage.Format.Format_ARGB32_Premultiplied);image.fill(Qt.GlobalColor.transparent)
        painter=QPainter(image);painter.setOpacity(1-self._field_mix);painter.drawImage(image.rect(),self._field_previous)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        painter.setOpacity(self._field_mix);painter.drawImage(image.rect(),self._field.image);painter.end()
        self._field_display=image

    @property
    def influence_areas(self):return {i:area(p) for i,p in self._regions.items()}

    def _team_scores(self,animate=True):
        super()._team_scores(animate)
        groups=[[c.person['id'] for c in t.cards] for t in self.teams[:2]]
        while len(groups)<2:groups.append([])
        points={i:p for side,ids in enumerate(groups) for i,p in zip(ids,anchors(len(ids),side))}
        scores={i:c.successes for i,c in self.cards.items()}
        key=(tuple(points),tuple(scores.items()),self._scores)
        if key!=self._territory_key:
            self._territory_key=key;self._points=points
            self.target_influence_areas=target_shares(groups,scores,self._scores)
            self._bias_goal=fit_bias(points,self.target_influence_areas,self._bias_goal)
        if not animate or self.effects=='off' or not self._bias:
            self._bias=dict(self._bias_goal)
            self._bias_velocity.clear()
        elif self._bias!=self._bias_goal and self.animation.state()==QAbstractAnimation.State.Stopped:
            self._motion_time=time.perf_counter();self.animation.start()
        self._regions=cells(self._points,self._bias)
        self._prepare_field(force=not animate or self.effects=='off')
        self.update()

    def show_frame(self,frame):
        # Take effects only from newly revealed saved events; repeats do not score.
        fresh=[e for e in frame.events if e.sequence not in self._seen and
               (self._restored_sequence is None or e.sequence>self._restored_sequence)] if not self.finished else []
        self._last_frame_events=tuple(fresh)
        if any(e.success for e in fresh):self._score_effects={}
        for e in fresh:
            if e.success and e.person_id in self.cards:
                count,label=self._score_effects.get(e.person_id,(0,''))
                from .collage_view import SKILLS
                self._score_effects[e.person_id]=(count+1,{'leader':'리더 추가','deathmatch':'데스매치'}.get(e.phase,SKILLS.get(e.skill,e.skill)))
        super().show_frame(frame)
        if fresh:
            e=next((e for e in reversed(fresh) if e.success),fresh[-1]);card=self.cards.get(e.person_id)
            if card:
                from .collage_view import SKILLS
                label={'leader':'리더 추가','deathmatch':'데스매치'}.get(e.phase,SKILLS.get(e.skill,e.skill))
                self._latest=marked_name(card.person)+' · '+label+(' 성공 +1' if e.success else ' 판정 완료');self.log.setText(self._latest)

    def _advance_territories(self,dt):
        super()._advance_territories(dt)
        decay=math.exp(-3.*dt)
        for identity,goal in self._bias_goal.items():
            velocity=self._bias_velocity.get(identity,0.);error=self._bias.get(identity,goal)-goal
            c=velocity+3.*error
            self._bias[identity]=goal+(error+c*dt)*decay
            self._bias_velocity[identity]=(velocity-3.*c*dt)*decay
        if self.animation.state()==QAbstractAnimation.State.Stopped:
            self._bias=dict(self._bias_goal);self._bias_velocity.clear()
        self._regions=cells(self._points,self._bias)
        self._field_mix=1-(1-self._field_mix)*math.exp(-3.*dt)
        if self._field_mix>.995:self._field_mix=1.
        self._prepare_field(force=self.animation.state()==QAbstractAnimation.State.Stopped)
        self._blend_field()

    def _pulse_tick(self,value):
        self._effect_progress=float(value)
        super()._pulse_tick(value)

    def clear_animations(self):
        super().clear_animations()
        self._bias=dict(self._bias_goal);self._regions=cells(self._points,self._bias)
        self._bias_velocity.clear()
        self._effect_progress=1.;self._score_effects={}
        self._field_mix=1.
        self._prepare_field(force=True)

    def _portrait_rect(self,identity,cell,sprite):
        arena=self._arena();x,y=self._points.get(identity,(.5,.5))
        n=max((len(t.cards) for t in self.teams),default=1)
        aspect=sprite.width()/max(1,sprite.height()) if sprite else .72
        # Immutable stage anchors and baseline size: only the surrounding mist
        # responds to contribution. Face, caption and click target never drift.
        h=min(arena.height()*(.62 if n==1 else .35 if n<=3 else .20 if arena.height()<520 else .245),
              arena.width()*(.27 if n==1 else .18 if n<=3 else .13)/aspect)
        w=h*aspect
        cx=arena.left()+x*arena.width();cy=arena.top()+y*arena.height()
        cy=max(arena.top()+h/2+4,min(arena.bottom()-h/2-31,cy))
        return QRectF(cx-w/2,cy-h/2,w,h)

    def _path(self,poly):
        r=self._arena();path=QPainterPath()
        if poly:
            path.moveTo(r.left()+poly[0][0]*r.width(),r.top()+poly[0][1]*r.height())
            for x,y in poly[1:]:path.lineTo(r.left()+x*r.width(),r.top()+y*r.height())
            path.closeSubpath()
        return path

    def _color(self,identity):
        return QColor(self._player_colors.get(identity,'#b7b1bd'))

    def _ink_color(self,identity,dark=False):
        color=self._color(identity);h,s,l,_=color.getHslF()
        return QColor.fromHslF(max(0,h),min(s,.65),.78 if dark else .36)

    def _draw_regions(self,p,dark):
        if not self._field_display.isNull():
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,True)
            p.drawImage(self._arena(),self._field_display)

    def _draw_portrait(self,p,identity,dark):
        card=self.cards[identity];sprite=self._sprites.get(self._sprite_ids.get(identity));cell=self._current[identity]
        rect=self._portrait_rect(identity,cell,sprite);color=self._color(identity)
        if sprite:
            # Native smooth scaling once per photo/size, not ten large photos
            # resampled on every background/pulse repaint.
            scale=max(2.,self.devicePixelRatioF())
            key=(sprite.cacheKey(),min(sprite.width(),round(rect.width()*scale)),min(sprite.height(),round(rect.height()*scale)))
            if key not in self._display_photos:
                self._display_photos[key]=sprite.scaled(max(1,key[1]),max(1,key[2]),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
                while len(self._display_photos)>32 or sum(p.width()*p.height()*4 for p in self._display_photos.values())>12*1024*1024:
                    self._display_photos.popitem(last=False)
            self._display_photos.move_to_end(key);display=self._display_photos[key]
            p.drawPixmap(rect,display,QRectF(display.rect()))
        else:
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(color.red(),color.green(),color.blue(),35));p.drawRoundedRect(rect,18,18)
            self._text(p,rect,'♪',22,color,False,Qt.AlignmentFlag.AlignCenter)
        width=max(128,min(self._arena().width()*.20,rect.width()+38))
        chip=QRectF(rect.center().x()-width/2,rect.bottom()-3,width,36)
        p.setPen(QPen(QColor(color.red(),color.green(),color.blue(),100),1));p.setBrush(QColor('#40374d' if dark else '#fffafd'));p.drawRoundedRect(chip,12,12)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(color);p.drawEllipse(QPointF(chip.left()+8,chip.top()+9),3,3)
        p.setFont(QFont('Malgun Gothic',9,QFont.Weight.Bold))
        name=QFontMetrics(p.font()).elidedText(marked_name(card.person),Qt.TextElideMode.ElideRight,max(1,int(width-39)))
        self._text(p,QRectF(chip.x()+5,chip.y(),width-39,19),name,9,'#f6ebff' if dark else '#5e426e',True,Qt.AlignmentFlag.AlignCenter)
        self._text(p,QRectF(chip.right()-34,chip.y(),31,19),f'{round(self.influence_areas.get(identity,0)*100):02d}%',8,self._ink_color(identity,dark),False,Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
        self._text(p,QRectF(chip.x()+3,chip.y()+17,width-6,17),success_caption(card),8,self._ink_color(identity,dark),False,Qt.AlignmentFlag.AlignCenter)
        return rect

    def _draw_effects(self,p,rectangles,dark=False):
        if self.effects=='off' or self._effect_progress>=.99:return
        t=self._effect_progress;r=self._arena()
        for identity,(count,label) in self._score_effects.items():
            rect=rectangles.get(identity)
            if rect is None:continue
            # An unfilled water ring, never a luminous wash over the photo.
            color=self._ink_color(identity,dark);color.setAlpha(round(110*(1-t)))
            radius=min(96,max(22,rect.width()*.60))*(.30+.70*t)
            center=QPointF(rect.center().x(),rect.top()+rect.height()*.78)
            p.save();p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(color,1.2))
            p.drawEllipse(center,radius,radius*.40)
            box=QRectF(max(r.left(),min(r.right()-60,rect.center().x()-30)),max(r.top(),rect.top()-25),60,24)
            color=self._ink_color(identity,dark);color.setAlpha(round(230*(1-t)))
            self._text(p,box,f'+{count}',11,color,True,Qt.AlignmentFlag.AlignCenter);p.restore()

    def paintEvent(self,event):
        start=time.perf_counter();p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark=getattr(getattr(QApplication.instance(),'theme_manager',None),'mode','light')=='dark'
        fg='#f3e7fc' if dark else '#60456f';muted='#c8b5d6' if dark else '#8b729a'
        bg=QLinearGradient(0,0,self.width(),self.height())
        bg.setColorAt(0,QColor('#393641' if dark else '#f7f3f8'));bg.setColorAt(1,QColor('#37353e' if dark else '#faf7fa'));p.fillRect(self.rect(),bg)
        self._text(p,QRectF(14,3,self.width()-28,20),self.content.text(),9,muted)
        self._text(p,QRectF(14,25,self.width()-28,30),'',15,fg)
        w=self.width()/2
        for side,team in enumerate(self.teams[:2]):
            team_color=(PURPLE if side==0 else MINT).lighter(155 if dark else 100)
            self._text(p,QRectF(16 if side==0 else w,25,w-24,30),f'{team.name}   {self._scores[side]}',15,team_color,True,
                       (Qt.AlignmentFlag.AlignLeft if side==0 else Qt.AlignmentFlag.AlignRight)|Qt.AlignmentFlag.AlignVCenter)
        p.save();p.setClipRect(self._arena())
        self._draw_regions(p,dark)
        # Small fixed stage glints: no timers, assets or per-frame particle objects.
        p.setPen(QPen(QColor(255,255,255,100),1.2))
        for i in range(9):
            x=self._arena().left()+self._arena().width()*((i*.137+.06)%1);y=self._arena().top()+self._arena().height()*((i*.223+.10)%1)
            p.drawLine(QPointF(x-3,y),QPointF(x+3,y));p.drawLine(QPointF(x,y-3),QPointF(x,y+3))
        rectangles={}
        for identity in self._current:
            rectangles[identity]=self._draw_portrait(p,identity,dark)
        self._draw_effects(p,rectangles,dark);p.restore()
        text=QFontMetrics(QFont('Malgun Gothic',10)).elidedText(self._latest,Qt.TextElideMode.ElideRight,max(1,self.width()-32))
        self._text(p,QRectF(16,self.height()-45,self.width()-32,24),text,10,fg,True)
        self._text(p,QRectF(16,self.height()-22,self.width()-32,18),self.phase.text()+(' · 경량 연출' if self.adaptive_low else ''),8,muted)
        if not self.cards:self._text(p,self._arena(),'출전 가능 선수 없음 · 저장된 결과를 확인해 주세요',12,fg,False,Qt.AlignmentFlag.AlignCenter)
        p.end();cost=(time.perf_counter()-start)*1000;self.paint_ms.append(cost);self._recent_costs.append(cost)
        if len(self._recent_costs)==24 and sum(self._recent_costs)/24>16:self.adaptive_low=True

    def _hit(self,pos):
        for identity in reversed(self._current):
            sprite=self._sprites.get(self._sprite_ids.get(identity));rect=self._portrait_rect(identity,self._current[identity],sprite)
            if rect.adjusted(-12,0,12,34).contains(pos):return identity
        return next((i for i,poly in self._regions.items() if self._path(poly).contains(pos)),None)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            identity=self._hit(event.position())
            if identity:self.profile_requested.emit(identity)

    def mouseMoveEvent(self,event):
        hit=self._hit(event.position())
        if hit!=self._hover:
            self._hover=hit
            if hit:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                QToolTip.showText(event.globalPosition().toPoint(),marked_name(self.cards[hit].person)+' · '+success_caption(self.cards[hit])+'\n★ 리더 · ♥ 프랜차이즈',self)
            else:self.unsetCursor();QToolTip.hideText()

    def shutdown(self):
        super().shutdown()
        self._display_photos.clear();self._field_previous=QImage();self._field_display=QImage()
