"""One QPainter broadcast surface. Camera transforms never alter source pixels."""
import math
import time
from collections import deque
from PySide6.QtCore import Qt, QRectF, QPointF, Property, QPropertyAnimation, QEasingCurve, QAbstractAnimation, QSize
from PySide6.QtGui import QColor, QPainter, QFont, QLinearGradient, QPen, QPainterPath
from PySide6.QtWidgets import QWidget, QSizePolicy

CUTS = {'intro':'01 / ARTIST INTRO','versus':'02 / SPLIT CAM','focus':'03 / CLOSE-UP',
        'highlight':'04 / HIGHLIGHT','turnover':'05 / LEAD CHANGE','climax':'05 / FINAL FOCUS','result':'06 / WINNER CAM'}

def mix(a,b,t):
    return a+(b-a)*t

class BroadcastStage(QWidget):
    def __init__(self,cache,parent=None):
        super().__init__(parent)
        self.cache = cache
        self.cache.changed.connect(self.update)
        self.setObjectName("battleStage")
        self.setMinimumSize(0,0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.recording = self.shot = None
        self.paths = {}
        self.scores = (0,0)
        self.index = 0
        self.intensity = '보통'
        self._phase = 0.
        self.last_update = 0.
        self.animation = QPropertyAnimation(self,b'phase',self)
        self.animation.setStartValue(0.)
        self.animation.setEndValue(1.)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        self.paint_ms = deque(maxlen=3000)
        self.paint_gaps = deque(maxlen=3000)
        self.previous_paint = None
        self.result_info = []
        self.previous_frame = None

    def minimumSizeHint(self):
        return QSize(0,0)

    def sizeHint(self):
        return QSize(640,360)

    def get_phase(self):
        return self._phase

    def set_phase(self,value):
        self._phase = value
        now = time.perf_counter()
        if now-self.last_update >= (1/30 if self.intensity=='보통' else 1/45) or value >= 1:
            self.last_update = now
            self.update()

    phase = Property(float,get_phase,set_phase)

    def configure(self,recording,paths,intensity):
        self.stop()
        self.shot = None
        self.recording,self.paths,self.intensity = recording,paths,intensity
        self.people = {a.person_id:a for a in recording.actors}
        self.result_info = []
        self.previous_paint = None

    def show_shot(self,shot,index,scores,duration=1300,animate=True):
        self.animation.stop()
        self.previous_frame = None
        # One bounded snapshot per cut; never a growing stack of translucent widgets.
        if animate and self.intensity != '낮음' and shot.kind != 'result' and self.shot is not None and self.isVisible():
            self.previous_frame = self.grab()
        self.shot,self.index,self.scores = shot,index,scores
        self._phase = 0.
        if animate and self.intensity != '낮음' and shot.kind != 'result':
            self.animation.setDuration(max(180,duration))
            self.animation.start()
        else:
            self._phase = 1.
        self.update()

    def pause(self,paused):
        if paused and self.animation.state() == QAbstractAnimation.State.Running:
            self.animation.pause()
        elif not paused and self.animation.state() == QAbstractAnimation.State.Paused:
            self.animation.resume()

    def stop(self):
        self.animation.stop()
        self.previous_frame = None
        self.update()

    def text(self,p,rect,text,size=16,color='#49335f',bold=False,align=Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter):
        p.setPen(QColor(color))
        p.setFont(QFont('Malgun Gothic',size,QFont.Weight.Bold if bold else QFont.Weight.Normal))
        p.drawText(QRectF(*rect),align,text)

    def pill(self,p,rect,text,bg='#ede5fa',fg='#765193',size=12):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(bg))
        p.drawRoundedRect(QRectF(*rect),rect[3]/2,rect[3]/2)
        self.text(p,rect,text,size,fg,True,Qt.AlignmentFlag.AlignCenter)

    def panel(self,p,rect,a='#f1eafa',b='#fceaf1',radius=24):
        g = QLinearGradient(rect.topLeft(),rect.bottomRight())
        g.setColorAt(0,QColor(a));g.setColorAt(1,QColor(b))
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(g)
        p.drawRoundedRect(rect,radius,radius)

    def portrait(self,p,actor_id,rect,accent,secondary=False):
        actor = self.people[actor_id]
        self.panel(p,rect,'#e5dcf5' if not secondary else '#f0e5f7','#f9e8f1')
        p.save()
        path = QPainterPath();path.addRoundedRect(rect,22,22);p.setClipPath(path)
        pixmap = self.cache.get(self.paths.get(actor_id,''),self.intensity=='낮음')
        if pixmap and not pixmap.isNull():
            # Contain with overscan margin: entire face remains visible at maximum zoom.
            max_zoom = 1.045 if self.intensity=='높음' else 1.025
            scale = min((rect.width()-28)/pixmap.width(),(rect.height()-18)/pixmap.height())/max_zoom
            zoom = 1+(max_zoom-1)*self._phase if self.intensity!='낮음' else 1
            w,h = pixmap.width()*scale*zoom,pixmap.height()*scale*zoom
            pan = math.sin(self._phase*math.pi)*min(9,(rect.width()-w)/2) if self.intensity!='낮음' else 0
            target = QRectF(rect.center().x()-w/2+pan,rect.center().y()-h/2,w,h)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,True)
            p.drawPixmap(target,pixmap,QRectF(pixmap.rect()))
        else:
            # Neutral placeholder graphic, no generated or synthetic human likeness.
            p.setPen(QPen(QColor('#c9b7e0'),2))
            for n in range(3):
                p.drawEllipse(rect.center(),70+n*24,70+n*24)
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor('#ffffff'))
            p.drawEllipse(rect.center(),54,54)
            self.text(p,(rect.center().x()-54,rect.center().y()-38,108,76),'♪',44,accent,True,Qt.AlignmentFlag.AlignCenter)
            self.text(p,(rect.x(),rect.center().y()+116,rect.width(),30),'LOCAL PHOTO / 사진을 선택하세요',11,'#8c729d',False,Qt.AlignmentFlag.AlignCenter)
        p.restore()
        # Name straps are below the safe photo area.
        self.pill(p,(rect.x()+18,rect.bottom()-57,min(rect.width()-36,370),38),actor.name,'#ffffff',accent,13)

    def paintEvent(self,event):
        started = time.perf_counter()
        if self.previous_paint is not None and self.animation.state()==QAbstractAnimation.State.Running:
            self.paint_gaps.append((started-self.previous_paint)*1000)
        self.previous_paint = started
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor('#faf7fe'))
        factor = min(self.width()/1280,self.height()/720)
        p.translate((self.width()-1280*factor)/2,(self.height()-720*factor)/2)
        p.scale(factor,factor)
        self.panel(p,QRectF(0,0,1280,720),'#fbf8ff','#f7edf9',0)
        # Restrained stage-light geometry, no flashing.
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#ece3f6'))
        for x in (90,430,870,1190):
            path = QPainterPath(QPointF(x,130))
            path.lineTo(x-150,620);path.lineTo(x+160,620);path.closeSubpath();p.drawPath(path)
        self.text(p,(30,13,330,35),'IDOL / MUSIC LIVE',19,'#614384',True)
        self.pill(p,(354,20,65,24),'● LIVE','#e5739f','#ffffff',10)
        self.text(p,(1030,17,220,29),self.recording.title.split('|')[-1].strip()[-28:] if self.recording else 'STUDIO 01',12,'#8c739d',False,Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
        if not self.recording or not self.shot:
            p.end();return
        r,shot = self.recording,self.shot
        self.panel(p,QRectF(28,62,1224,66),'#ffffff','#ffffff',18)
        self.text(p,(52,70,390,48),r.agencies[0]['name'],18,'#76519d',True)
        self.text(p,(838,70,390,48),r.agencies[1]['name'],18,'#bd648a',True,Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
        self.text(p,(451,66,378,52),f'{self.scores[0]:03d}    :    {self.scores[1]:03d}',28,'#51346e',True,Qt.AlignmentFlag.AlignCenter)
        self.text(p,(30,137,400,23),CUTS[shot.kind],10,'#9177a6',True)
        self.text(p,(950,137,300,23),f'ON AIR  /  {self.index:02d} : {len(r.frames):02d}',11,'#9177a6',True,Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
        # Six distinct blocking plans; cuts slide in a few pixels while the camera travels.
        slide = 0 if self.intensity=='낮음' else 18*(1-min(1,self._phase*5))
        p.save();p.translate(slide,0)
        if shot.kind in ('versus','turnover','climax'):
            left,right = (shot.actor_id,shot.other_id) if self.people[shot.actor_id].agency_id == r.agencies[0]['id'] else (shot.other_id,shot.actor_id)
            self.portrait(p,left,QRectF(30,171,596,414),'#7953a5')
            self.portrait(p,right,QRectF(654,171,596,414),'#bd648a')
            self.pill(p,(594,338,92,46),'VS' if shot.kind=='versus' else 'LIVE','#ffffff','#7e5c9a',18)
        elif shot.kind=='result':
            self.portrait(p,shot.actor_id,QRectF(30,171,565,414),'#7953a5')
            self.panel(p,QRectF(617,171,633,414),'#ffffff','#f4ebfb')
            self.pill(p,(645,194,168,29),'FINAL CHART','#e9dcf8','#745196',11)
            self.text(p,(645,237,575,70),shot.caption,25,'#6d448c',True)
            self.text(p,(645,310,575,58),f'{self.scores[0]}  :  {self.scores[1]}',34,'#8a5bb1',True)
            for i,line in enumerate(self.result_info[:4]):
                self.text(p,(645,391+i*36,575,31),line,12,'#856792')
        else:
            width = 890 if shot.kind=='focus' else 935 if shot.kind=='highlight' else 820
            self.portrait(p,shot.actor_id,QRectF(30,171,width,414),'#7953a5')
            x = width+54
            self.panel(p,QRectF(x,171,1250-x,414),'#ffffff','#f2e9fb')
            self.pill(p,(x+18,190,1250-x-36,28),'NOW ON STAGE','#eaddf5','#8055a1',10)
            a = self.people[shot.actor_id]
            self.text(p,(x+18,232,1250-x-36,52),a.name,13,'#785391',True,Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter|Qt.TextFlag.TextWordWrap)
            self.text(p,(x+18,287,1250-x-36,40),next(t['name'] for t in r.agencies if t['id']==a.agency_id),10,'#947da3',False,Qt.AlignmentFlag.AlignLeft|Qt.TextFlag.TextWordWrap)
            self.portrait(p,shot.other_id,QRectF(x+18,345,1250-x-36,216),'#bd648a',True)
        p.restore()
        if shot.kind in ('highlight','turnover','climax') and self.intensity!='낮음':
            # A bounded border pulse; no full-screen flash or camera shake.
            alpha = int(130*(1-min(1,self._phase*3)))
            p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(QColor(173,123,207,alpha),4))
            p.drawRoundedRect(QRectF(30,171,1220,414),24,24)
        self.pill(p,(30,600,195,29),shot.tag,'#9973b6','#ffffff',10)
        self.text(p,(32,635,1215,46),shot.caption,20,'#5f4276',True)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor('#e9dff2'));p.drawRoundedRect(QRectF(30,700,1220,4),2,2)
        p.setBrush(QColor('#b48dca'));p.drawRoundedRect(QRectF(30,700,1220*self.index/max(1,len(r.frames)),4),2,2)
        if self.previous_frame is not None and self._phase < .15:
            p.save()
            p.resetTransform()
            p.setOpacity(max(0.,1-self._phase/.15))
            p.drawPixmap(self.rect(),self.previous_frame)
            p.restore()
        elif self.previous_frame is not None:
            self.previous_frame = None
        p.end()
        self.paint_ms.append((time.perf_counter()-started)*1000)
