"""Bounded, presentation-only stage effects. No game service, DB or random calls."""
from collections import Counter
from PySide6.QtCore import Qt,Property,QPropertyAnimation,QEasingCurve,QRectF,QPointF,QAbstractAnimation
from PySide6.QtGui import QPainter,QColor,QPen,QFont,QLinearGradient,QPolygonF,QRegion
from PySide6.QtWidgets import QWidget,QApplication
from .battle_view import CardBattleView as BattleView,ParticipantCard

LEVELS=(('off','끔'),('low','낮음'),('normal','보통'),('high','화려함'))


def dark_mode():return getattr(getattr(QApplication.instance(),'theme_manager',None),'mode','light')=='dark'


class FestivalParticipantCard(ParticipantCard):
    effects='normal'
    def _paint_flash(self,value):
        dark=dark_mode();value=float(value) if self.effects!='off' else 0.
        self._festival_flash=value
        top,bottom=('#51465f','#40394d') if dark else ('#fffafd','#f0e6f9')
        border='#8d779f' if dark else '#d4b9e7'
        style=f'QFrame#battleCard {{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {top},stop:1 {bottom});border:2px solid {border};border-radius:14px;}}'
        if self.styleSheet()!=style:self.setStyleSheet(style)
        # Paint only the rim; never repolish CSS or redraw portraits every tick.
        self.update(QRegion(self.rect()).subtracted(QRegion(self.rect().adjusted(4,4,-4,-4))))
    def paintEvent(self,event):
        super().paintEvent(event)
        value=getattr(self,'_festival_flash',0.)
        if value>0:
            painter=QPainter(self);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            color=QColor('#d9a5ec' if self.last_success else '#c8bbd5');color.setAlphaF(value)
            painter.setPen(QPen(color,3));painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1.5,1.5,-1.5,-1.5),13,13);painter.end()
    def show_event(self,event):
        super().show_event(event)
        if self.effects=='off':self.flash.stop();self._paint_flash(0.)


class FestivalBattleView(BattleView):
    card_type=FestivalParticipantCard
    effects='normal'
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.apply_theme()
        manager=getattr(QApplication.instance(),'theme_manager',None)
        if manager:manager.changed.connect(self.apply_theme)
    def apply_theme(self,*_):
        dark=dark_mode();bg,fg,accent,log=('#353344','#f2eaf9','#dcc1ef','#40394e') if dark else ('#f4edf9','#644779','#9563b5','#fff9fd')
        self.setStyleSheet(f'''
            QWidget#battleStage {{background:{bg};border:1px solid #a88bbd;border-radius:16px;}}
            QWidget#battleStage QWidget {{background:transparent;color:{fg};}}
            QWidget#battleStage QScrollArea {{border:0;}}
            QLabel#stageHeading {{font-size:15px;font-weight:600;color:{accent};padding:3px;}}
            QLabel#stagePhase,QLabel#teamName {{font-size:15px;font-weight:bold;color:{accent};}}
            QLabel#teamTotal {{font-size:30px;font-weight:bold;color:{accent};}}
            QLabel#performerName {{font-weight:bold;color:{fg};padding:3px;}}
            QLabel#performerScore {{font-size:14px;font-weight:bold;color:{accent};}}
            QLabel#stageLog {{background:{log};border:1px solid #ad91c2;border-radius:9px;padding:6px;color:{fg};}}
            QProgressBar#stageProgress {{background:{log};border:0;min-height:5px;max-height:5px;}}
            QProgressBar#stageProgress::chunk {{background:#c7a0df;}}
        ''')
        for card in self.cards.values():card._paint_flash(0.)
    def configure(self,*args,**kwargs):
        super().configure(*args,**kwargs);self.set_effects(self.effects)
    def set_effects(self,level):
        self.effects=level
        for card in self.cards.values():
            card.effects=level
            if level=='off':card.flash.stop();card._paint_flash(0.)
    def show_segment(self,frames,counts,phase_counts):
        """Expose the caller's cumulative counts; never add an event twice."""
        events=[e for frame in frames for e in frame.events]
        self.shown_sequence=max((e.sequence for e in events),default=self.shown_sequence)
        priority={'deathmatch':3,'leader':2,'main':1,'support':0}
        for identity,card in self.cards.items():
            card.successes=counts[identity];card.phase_successes=Counter(phase_counts.get(identity,{}));card.update_score()
            own=[e for e in events if e.person_id==identity]
            event=max(own,key=lambda e:(e.success,priority.get(e.phase,0),e.sequence),default=None)
            card.flash.stop()
            if event:
                card.last_success=event.success
                label={'deathmatch':'데스매치','leader':'리더 추가','main':'주요 능력치','support':'일반 능력치'}.get(event.phase,'판정')
                card.state.setText(label+(' 성공 ✦' if event.success else ' 판정 완료'))
                if self.effects!='off':card.flash.start()
                else:card._paint_flash(0.)
        self._team_scores()
        highlight=max(events,key=lambda e:(e.success,priority.get(e.phase,0),e.sequence),default=None)
        if highlight:
            card=self.cards.get(highlight.person_id);name=card.person['name'] if card else '출전자'
            self.log.setText(name+' · 저장된 '+{'main':'주요 능력치','support':'일반 능력치','leader':'리더 추가','deathmatch':'데스매치'}.get(highlight.phase,'판정')+(' 성공' if highlight.success else ' 판정 완료'))
        if frames:
            last=frames[-1];self.progress.setValue(min(60,last.tick) if last.phase!='deathmatch' else 60)
            self.phase.setText('마지막 무대 · 데스매치' if last.phase=='deathmatch' else f'무대 진행 · {last.tick} / 60')


class PostseasonShow(QWidget):
    """Two finite property animations, drawing at most 44 decorations in a small header."""
    def __init__(self,parent=None):
        super().__init__(parent);self.setMinimumHeight(134);self.setMaximumHeight(220)
        self.level='normal';self.scene='home';self.round_number=0;self.header='포스트시즌 · 연말 스페셜 무대'
        self.subtitle='피날레를 향한 설렘, 마지막까지 빛나는 승부';self.teams=[];self.banner='';self.winner='';self._reveal=1.;self._pulse=0.;self.confetti=False
        self.intro=QPropertyAnimation(self,b'reveal',self);self.intro.setDuration(1650);self.intro.setStartValue(0.);self.intro.setEndValue(1.);self.intro.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.highlight=QPropertyAnimation(self,b'pulse',self);self.highlight.setStartValue(1.);self.highlight.setEndValue(0.);self.highlight.setDuration(480)
    def get_reveal(self):return self._reveal
    def set_reveal(self,value):self._reveal=float(value);self.update()
    reveal=Property(float,get_reveal,set_reveal)
    def get_pulse(self):return self._pulse
    def set_pulse(self,value):self._pulse=float(value);self.update()
    pulse=Property(float,get_pulse,set_pulse)
    def set_level(self,level):
        self.level=level if level in dict(LEVELS) else 'normal'
        if self.level=='off':self.stop();self.set_reveal(1.)
        self.update()
    def stop(self):
        self.intro.stop();self.highlight.stop();self._pulse=0.;self.update()
    def present(self,scene,*,header=None,subtitle=None,teams=None,round_number=None):
        self.stop();self.scene=scene;self.banner='';self.winner='';self.confetti=False
        if header is not None:self.header=header
        if subtitle is not None:self.subtitle=subtitle
        if teams is not None:self.teams=teams
        if round_number is not None:self.round_number=round_number
        self.setAccessibleName(self.header+' · '+self.subtitle+' · '+' / '.join(' '.join(t) for t in self.teams))
        self.setFixedHeight(210 if scene in ('vs','champion') else 134)
        if scene=='vs' and self.level!='off' and self.isVisible():self.intro.start()
        else:self.set_reveal(1.)
        if scene=='champion':self.celebrate('CHAMPION · 함께 만든 빛나는 우승',True)
        self.update()
    def celebrate(self,text,confetti=False):
        self.banner=text;self.confetti=confetti
        self.highlight.stop()
        if self.level!='off' and self.isVisible():
            self.highlight.setDuration((1000 if self.level=='low' else 2400) if confetti else 480);self.highlight.start()
        else:self.set_pulse(0.)
    def pause(self,paused):
        for animation in (self.intro,self.highlight):
            if paused and animation.state()==QAbstractAnimation.State.Running:animation.pause()
            elif not paused and animation.state()==QAbstractAnimation.State.Paused:animation.resume()
    def hideEvent(self,event):self.stop();super().hideEvent(event)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);dark=dark_mode();w,h=self.width(),self.height()
        bg=QLinearGradient(0,0,w,h)
        bg.setColorAt(0,QColor('#50415e' if dark else '#e9dcf9'));bg.setColorAt(.55,QColor('#423b51' if dark else '#fff0f6'));bg.setColorAt(1,QColor('#50464d' if dark else '#fff5db'))
        p.setBrush(bg);p.setPen(QPen(QColor('#b39acb' if dark else '#d0b5e5'),1));p.drawRoundedRect(QRectF(.5,.5,w-1,h-1),16,16)
        if self.level!='off':
            drift=(1-self._reveal)*24
            for i in range(3 if self.level!='low' else 1):
                p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(246,223,255,18 if dark else 70))
                x=w*(i+1)/4+drift;p.drawPolygon(QPolygonF([QPointF(x-7,0),QPointF(x+7,0),QPointF(x+105,h),QPointF(x-105,h)]))
        fg=QColor('#f3e7fc' if dark else '#71478c');p.setPen(fg);p.setFont(QFont('Malgun Gothic',12,QFont.Weight.Bold))
        p.drawText(QRectF(18,9,w-36,26),Qt.AlignmentFlag.AlignCenter,self.header)
        p.setFont(QFont('Malgun Gothic',9));p.drawText(QRectF(18,37,w-36,24),Qt.AlignmentFlag.AlignCenter,p.fontMetrics().elidedText(self.subtitle,Qt.TextElideMode.ElideRight,max(1,w-36)))
        if self.teams:
            width=max(85,min(310,(w-110)/2));y=68;height=62 if h<170 else 82;motion=(1-self._reveal)*(55 if self.level!='low' else 0)
            for i,team in enumerate(self.teams[:2]):
                x=18-motion if i==0 else w-width-18+motion;r=QRectF(x,y,width,height)
                won=team[0]==self.winner
                p.setPen(QPen(QColor('#d6ba86' if won else '#bba1ce'),2 if won else 1));p.setBrush(QColor(('#67536b' if dark else '#fff3d9') if won else '#5c4d6c' if dark else '#fffafd'));p.drawRoundedRect(r,12,12)
                p.setPen(fg);p.setFont(QFont('Malgun Gothic',12 if w>650 else 10,QFont.Weight.Bold))
                p.drawText(r.adjusted(9,4,-9,-height/2),Qt.AlignmentFlag.AlignCenter,p.fontMetrics().elidedText(team[0],Qt.TextElideMode.ElideRight,int(width-18)))
                p.setFont(QFont('Malgun Gothic',9));p.drawText(r.adjusted(8,height/2-2,-8,-3),Qt.AlignmentFlag.AlignCenter,team[1])
            p.setPen(fg);p.setFont(QFont('Malgun Gothic',14,QFont.Weight.Bold))
            center=('3' if self._reveal<.4 else '2' if self._reveal<.7 else '1' if self._reveal<.94 else '개막') if self.scene=='vs' and self.intro.state()!=QAbstractAnimation.State.Stopped else 'VS' if self.scene not in ('champion','result') else '✦'
            p.drawText(QRectF(w/2-40,y,80,height),Qt.AlignmentFlag.AlignCenter,center)
        if self.banner and h>=170:
            p.setFont(QFont('Malgun Gothic',10,QFont.Weight.Bold));p.setPen(fg);p.drawText(QRectF(15,h-39,w-30,31),Qt.AlignmentFlag.AlignCenter,self.banner)
        if self._pulse>0 and self.level!='off':
            count=(8 if self.level=='low' else 44 if self.level=='high' else 26) if self.confetti else (4 if self.level=='low' else 10)
            for i in range(count):
                t=1-self._pulse;x=14+(i*73 % max(1,w-28));y=(i*29+t*(h+50))%(h+20)-10
                c=QColor(('#dfb7f1','#ebc6d8','#e8cf95','#bfd5ef')[i%4]);c.setAlphaF(min(.85,self._pulse+.1));p.setPen(Qt.PenStyle.NoPen);p.setBrush(c)
                if self.confetti:p.drawRoundedRect(QRectF(x,y,3+i%3,7),1,1)
                else:p.drawPolygon(QPolygonF([QPointF(x,y-4),QPointF(x+3,y),QPointF(x,y+4),QPointF(x-3,y)]))
        p.end()
