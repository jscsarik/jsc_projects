"""Selectable, presentation-only scene. The caller still owns timing and saving."""
import logging
from collections import Counter
from dataclasses import replace
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget,QStackedLayout,QVBoxLayout
from .broadcast_replay import adapt_recording,BroadcastDirector
from .broadcast_photos import BroadcastPhotos
from .broadcast_stage import BroadcastStage

log=logging.getLogger(__name__)
LEVEL_TEXT={'off':'낮음','low':'낮음','normal':'보통','high':'높음'}

class SelectableBattleView(QWidget):
    profile_requested=Signal(str)
    def __init__(self,photos,legacy_type,service,preferences,parent=None):
        super().__init__(parent)
        self.setObjectName('battleStage')
        self.preferences=preferences;self.service=service
        self.legacy=legacy_type(photos)
        self.legacy.profile_requested.connect(self.profile_requested)
        self.stack=QStackedLayout(self);self.stack.setContentsMargins(0,0,0,0);self.stack.addWidget(self.legacy)
        self.canvas=None;self.photo_cache=None;self.recording=None;self.director=None;self.result=None
        self.saved_configuration=None;self.cursor=0;self.paused=False;self.finished=False;self.error=''
        self.preferences.changed.connect(self.apply_preferences)
    def __getattr__(self,name):
        legacy=self.__dict__.get('legacy')
        if legacy is not None:return getattr(legacy,name)
        raise AttributeError(name)
    @property
    def broadcasting(self):
        return self.preferences.value('mode')=='broadcast' and self.recording is not None and not self.error
    def configure(self,content,agencies,people,teamwork=()):
        self.clear_animations()
        self.saved_configuration=(content,agencies,people,teamwork)
        self.result=None;self.recording=None;self.director=None;self.cursor=0;self.finished=False;self.error='';self.paused=False
        self.legacy.configure(content,agencies,people,teamwork)
        self.stack.setCurrentWidget(self.legacy)
    def bind_result(self,result,frames):
        self.result=result
        content,agencies,people,teamwork=self.saved_configuration
        if len(agencies)!=2 or not all(any(p['agency_id']==a for p in people) for a,_ in agencies):
            self.error='다자 대결 또는 몰수 경기는 기존 화면으로 표시합니다.';return
        try:
            self.recording=adapt_recording(content,agencies,people,result,frames)
            self.director=BroadcastDirector(self.recording)
            self.frame_indices={(f.source.phase,f.source.round_number,f.source.tick):f.index for f in self.recording.frames}
            self.apply_preferences()
        except Exception as error:
            self.error=str(error);log.exception('Broadcast preparation failed; classic retained')
            self.stack.setCurrentWidget(self.legacy)
    def _ensure_canvas(self):
        if self.canvas is None:
            self.photo_cache=BroadcastPhotos(self.service.image_root,self.service.cache_dir/'broadcast_thumbnails',self.service.database,self)
            self.canvas=BroadcastStage(self.photo_cache);self.stack.addWidget(self.canvas)
        level=self.preferences.value('intensity')
        self.photo_cache.preload([a.photo_path for a in self.recording.actors],level)
        self.canvas.configure(self.recording,{a.person_id:a.photo_path for a in self.recording.actors},LEVEL_TEXT[level])
    def apply_preferences(self):
        if not self.saved_configuration:return
        if getattr(self.legacy,"is_photo_collage",False):self.legacy.set_effects(self.preferences.value("intensity"))
        if self.broadcasting:
            try:
                self.legacy.clear_animations();self._ensure_canvas();self.stack.setCurrentWidget(self.canvas)
                self._render_cursor(animate=False)
            except Exception as error:self.fallback(error)
        else:
            if self.canvas:self.canvas.stop()
            self.stack.setCurrentWidget(self.legacy)
            if self.recording:self._sync_legacy()
    def _sync_legacy(self):
        counts=Counter();phases={}
        for f in self.recording.frames[:self.cursor]:
            for e in f.source.events:
                counts[e.person_id]+=int(e.success);phases.setdefault(e.person_id,Counter())[e.phase]+=int(e.success)
        if hasattr(self.legacy,'restore_progress'):
            sequence=max((e.sequence for f in self.recording.frames[:self.cursor] for e in f.source.events),default=0)
            frame=self.recording.frames[self.cursor-1].source if self.cursor else None
            self.legacy.restore_progress(counts,phases,sequence,frame,self.finished)
            return
        self.legacy.final_counts(counts,phases)
        if not self.finished:
            self.legacy.shown_sequence=max((e.sequence for f in self.recording.frames[:self.cursor] for e in f.source.events),default=0)
            self.legacy._team_scores()
            self.legacy.progress.setValue(min(60,self.recording.frames[self.cursor-1].source.tick) if self.cursor else 0)
            self.legacy.phase.setText("LIVE STAGE · 판정 "+str(self.cursor))
            for card in self.legacy.cards.values():card.state.setText("진행 중")
    def _render_cursor(self,animate=True):
        if not self.canvas or not self.broadcasting:return
        if self.finished:
            shot=self.director.result();scores=self.recording.final_scores
            counts=Counter(e.person_id for f in self.recording.frames for e in f.source.events if e.success)
            actor=next((a for a in self.recording.actors if shot and a.person_id==shot.actor_id),None)
            self.canvas.result_info=[f'주요 활약 · {actor.name} / 성공 {counts[actor.person_id]}회' if actor else '',
                                     '리더 · 팀워크 · 데스매치 포함','저장된 경기 결과 · 재계산 없음']
        elif self.cursor:
            f=self.recording.frames[self.cursor-1];shot=self.director.shots[self.cursor-1];scores=(f.score_a,f.score_b)
        else:shot=self.director.intro();scores=(0,0)
        if shot:
            duration={'fast':250,'normal':500,'slow':1000,'manual':700}[self.preferences.value('speed')]
            self.canvas.show_shot(shot,self.cursor,scores,duration,animate=animate and not self.paused)
    def show_frame(self,frame):
        if self.recording:self.cursor=self.frame_indices.get((frame.phase,frame.round_number,frame.tick),self.cursor)
        if self.broadcasting:
            try:self._render_cursor()
            except Exception as error:self.fallback(error);self._sync_legacy()
        else:self.legacy.show_frame(frame)
    def final_counts(self,counts,phase_counts=None):
        self.finished=True
        if self.recording:self.cursor=len(self.recording.frames)
        self.legacy.final_counts(counts,phase_counts)
        if self.broadcasting:
            try:self._render_cursor(animate=False)
            except Exception as error:self.fallback(error)
    def set_broadcast_content(self,title):
        if self.recording:
            self.recording=replace(self.recording,title=title)
            self.director.recording=self.recording
            if self.canvas:self.canvas.recording=self.recording

    def pause(self,paused):
        self.paused=paused;self.legacy.pause(paused)
        if self.canvas:self.canvas.pause(paused)
    def finish_manual_step(self):
        # The event clock stays paused; just let this requested collage tween
        # finish so a manual step does not leave the previous photo areas frozen.
        if not self.broadcasting and getattr(self.legacy,'is_photo_collage',False):
            self.legacy.pause(False)

    def clear_animations(self):
        self.legacy.clear_animations()
        if self.canvas:self.canvas.stop()
    def set_effects(self,level):
        if hasattr(self.legacy,'set_effects'):self.legacy.set_effects(level)
        if level=='off' and self.canvas:self.canvas.stop()
    def set_broadcast_intensity(self,level):
        self.preferences.update(intensity=level)
    def show_segment(self,frames,counts,phase_counts):
        if self.broadcasting:
            for frame in frames:self.show_frame(frame)
        else:self.legacy.show_segment(frames,counts,phase_counts)
    def fallback(self,error):
        self.error=str(error);log.error('Broadcast disabled for this match: %s',error)
        if self.canvas:self.canvas.stop()
        self.stack.setCurrentWidget(self.legacy)
        if self.recording:self._sync_legacy()
    def shutdown(self):
        self.clear_animations()
        if self.photo_cache:self.photo_cache.close()
        if hasattr(self.legacy,"shutdown"):self.legacy.shutdown()
