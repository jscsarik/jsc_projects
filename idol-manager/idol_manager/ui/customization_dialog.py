"""Game-bound approved-art editor: all changes remain previews until Save."""
import random
import sqlite3
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QComboBox,QPushButton,
    QDialogButtonBox,QMessageBox,QLineEdit,QScrollArea,QSizePolicy)
from ..portraits import pixel_engine,pixel_rules,render_pixel
from ..customization import normalize_stage_name
from ..virtual_world import CUSTOMIZED_ASSET_VERSION

class AppearanceDialog(QDialog):
    def __init__(self,service,person,parent=None):
        super().__init__(parent);self.service=service;self.person=person
        state=service.customization.state(person)
        if state['reason']:raise ValueError(state['reason'])
        self.revision=state['revision'];self.original_spec=state['appearance'];self.original_config=dict(self.original_spec[1])
        self.engine=pixel_engine();self.renderer=self.engine.Renderer(quality_rules=True);self.rules=pixel_rules();self.rng=random.Random();self._edited=False
        self.setWindowTitle('외형 변경');self.resize(880,600);self.setMinimumSize(640,480)
        box=QVBoxLayout(self);self.notice=QLabel('저장 전에는 선수의 외형이 바뀌지 않습니다.');self.notice.setWordWrap(True);box.addWidget(self.notice)
        scroll=QScrollArea();scroll.setWidgetResizable(True);host=QWidget();area=QHBoxLayout(host);scroll.setWidget(host);box.addWidget(scroll,1)
        left=QVBoxLayout();self.preview=QLabel();self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter);self.preview.setMinimumSize(200,200);self.preview.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding);left.addWidget(self.preview,1)
        self.preview_state=QLabel('현재 외형');left.addWidget(self.preview_state);area.addLayout(left,1)
        right=QVBoxLayout();form=QFormLayout();right.addLayout(form);self.fields={}
        specs=[('face_id','피부 · 얼굴형',self.renderer.meta['base_ids']),('skin_color','피부색',[k for k,v in self.renderer.palette.items() if v['category']=='skin']),('hair_id','머리',self.renderer.meta['hair_ids']),('eye_id','눈',self.renderer.meta['eye_ids']),('mouth_id','입',self.renderer.meta['mouth_ids'])]
        for field,label,category in [('hair_color','머리색','hair'),('eye_color','눈동자색','eye'),('lip_color','입술색','lip')]:specs.append((field,label,[k for k,v in self.renderer.palette.items() if v['category']==category]))
        for field,label,values in specs:
            combo=QComboBox();combo.setObjectName(field)
            for value in values:
                title=self.renderer.meta.get('labels',{}).get(value,{'F01':'둥근 얼굴','F02':'부드러운 타원형','F03':'짧고 완만한 얼굴'}.get(value,''))
                combo.addItem(value+' · '+title,value)
            combo.setCurrentIndex(combo.findData(self.original_config[field]));self.fields[field]=combo;form.addRow(label,combo);combo.currentIndexChanged.connect(self.changed)
        self.quality_status=QLabel();self.quality_status.setWordWrap(True);right.addWidget(self.quality_status);right.addStretch();area.addLayout(right,1)
        footer=QHBoxLayout();self.random_button=QPushButton('무작위 조합');self.reset_button=QPushButton('원래대로');footer.addWidget(self.random_button);footer.addWidget(self.reset_button);footer.addStretch()
        self.random_button.clicked.connect(self.randomize);self.reset_button.clicked.connect(self.reset)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);self.buttons.button(QDialogButtonBox.StandardButton.Save).setText('저장');self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('취소');footer.addWidget(self.buttons);box.addLayout(footer)
        self.buttons.accepted.connect(self.apply);self.buttons.rejected.connect(self.reject);self.refresh()
    def config(self):return {k:v.currentData() for k,v in self.fields.items()}
    def changed(self,*_):self._edited=True;self.refresh()
    def set_config(self,config,*,edited):
        for field,combo in self.fields.items():combo.blockSignals(True)
        try:
            for field,value in config.items():self.fields[field].setCurrentIndex(self.fields[field].findData(value))
        finally:
            for combo in self.fields.values():combo.blockSignals(False)
        self._edited=edited;self.refresh()
    def refresh(self,*_):
        if len(self.fields)!=8:return
        config=self.config();spec=(CUSTOMIZED_ASSET_VERSION,config) if self._edited else self.original_spec
        self.image=render_pixel(spec);self.fit_preview();self.preview_state.setText('변경 미리보기' if self._edited else '현재 외형')
        rating=self.rules.evaluate(config);self.quality_status.setText('자연스러운 조합' if rating['allowed'] else '표정·눈 가림을 확인해 주세요. 무작위 조합으로 추천받을 수 있습니다.')
        self.quality_status.setToolTip('조합 규칙 점수 '+str(rating['score'])+'/100\n'+'\n'.join(rating['reasons']))
    def fit_preview(self):
        if hasattr(self,'image'):
            self.preview.setPixmap(QPixmap.fromImage(self.image.scaled(max(1,self.preview.width()),max(1,self.preview.height()),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation)))
    def resizeEvent(self,event):super().resizeEvent(event);self.fit_preview()
    def randomize(self):
        config=self.rules.recommend(self.rng,skin_color=self.fields['skin_color'].currentData());self.set_config(config,edited=True)
    def reset(self):self.set_config(self.original_config,edited=False)
    def apply(self):
        try:
            # Recheck current ownership even if the window was left open during a transfer.
            reason=self.service.customization.state(self.person)['reason']
            if reason:raise ValueError(reason)
            if self._edited:self.service.customization.save_appearance(self.person,self.config(),expected_revision=self.revision)
        except (ValueError,RuntimeError,sqlite3.Error) as error:QMessageBox.warning(self,'외형 변경 안내',str(error));return
        self.accept()

class StageNameDialog(QDialog):
    def __init__(self,service,person,parent=None):
        super().__init__(parent);self.service=service;self.person=person;self.setWindowTitle('예명 설정')
        state=service.customization.state(person);self.birth_name=state['birth_name'] or '';box=QVBoxLayout(self)
        self.birth_label=QLabel('본명: '+self.birth_name);self.birth_label.setTextFormat(Qt.TextFormat.PlainText);box.addWidget(self.birth_label)
        box.addWidget(QLabel('확정한 예명은 영구히 변경·삭제할 수 없습니다.'))
        self.input=QLineEdit();self.input.setMaxLength(256);self.input.setPlaceholderText('예명 1~20자 (선택 사항)');box.addWidget(self.input)
        self.preview=QLabel();self.preview.setTextFormat(Qt.TextFormat.PlainText);box.addWidget(self.preview);self.notice=QLabel();self.notice.setWordWrap(True);box.addWidget(self.notice)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);self.confirm_button=self.buttons.button(QDialogButtonBox.StandardButton.Ok);self.confirm_button.setText('예명 확정');self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('취소');box.addWidget(self.buttons)
        self.buttons.accepted.connect(self.apply);self.buttons.rejected.connect(self.reject);self.input.textChanged.connect(self.validate_input)
        self.lock_reason=state['reason'] or ('확정된 예명은 변경하거나 삭제할 수 없습니다.' if state['stage_name'] else '')
        if state['stage_name']:self.input.setText(state['stage_name']);self.input.setReadOnly(True)
        self.validate_input()
    def validate_input(self,*_):
        try:name=normalize_stage_name(self.input.text());error=''
        except ValueError as exc:name=self.birth_name;error=str(exc)
        self.preview.setText('활동명 미리보기: '+name);self.notice.setText(self.lock_reason or error);self.confirm_button.setEnabled(not error and not self.lock_reason)
    def apply(self):
        try:name=normalize_stage_name(self.input.text())
        except ValueError as error:self.notice.setText(str(error));return
        if self.lock_reason:return
        if QMessageBox.question(self,'예명 최종 확정','예명을 확정하면 이후에는 변경하거나 삭제할 수 없습니다. 확정하시겠습니까?',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        self.confirm_button.setEnabled(False)
        try:self.service.customization.confirm_stage_name(self.person,name)
        except (ValueError,RuntimeError,sqlite3.Error) as error:QMessageBox.warning(self,'예명 안내',str(error));self.validate_input();return
        self.accept()
