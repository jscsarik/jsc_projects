"""Small selection dialog; opening and cancelling never write to the save."""
from PySide6.QtCore import Qt,QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QMessageBox
from .match_page import make_table,fill_table
from .draft_models import SKILL_NAMES
from ..trainee_camp import COST,LIMIT

class TraineeCampDialog(QDialog):
    def __init__(self,service,agency,thumbnails,parent=None):
        super().__init__(parent);self.service=service;self.agency=agency;self.thumbnails=thumbnails
        self.setWindowTitle('중간 정비 · 연습생 훈련소');self.resize(1050,600)
        layout=QVBoxLayout(self)
        notice=QLabel('중간 정비마다 1회 · 최대 5명 · 1명당 200만원\n각 능력치는 잠재력과의 차이가 20 이상이면 1~2, 11~19이면 0~2, 1~10이면 0~1 무작위 상승합니다.\n차이가 0이면 상승하지 않습니다. 잠재력 수치는 비공개이며 참가하지 않아도 됩니다.\n확정하면 즉시 비용과 성장이 반영됩니다. 취소하거나 창을 닫으면 저장하지 않습니다.')
        notice.setWordWrap(True);layout.addWidget(notice)
        self.table=make_table();self.table.setIconSize(QSize(36,44));self.table.verticalHeader().setDefaultSectionSize(48);layout.addWidget(self.table,1)
        self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        buttons=QHBoxLayout();self.confirm=QPushButton('훈련소 참가 확정');self.close_button=QPushButton('닫기')
        buttons.addWidget(self.confirm);buttons.addWidget(self.close_button);layout.addLayout(buttons)
        self.confirm.clicked.connect(self.send);self.close_button.clicked.connect(self.reject);self.table.itemChanged.connect(self.selection_changed)
        self.reload()
    def selected_ids(self):
        return [self.table.item(i,0).data(Qt.ItemDataRole.UserRole) for i in range(self.table.rowCount()) if self.table.item(i,0).checkState()==Qt.CheckState.Checked]
    def reload(self):
        self.state=self.service.trainee_camp.state(self.agency);self.table.blockSignals(True);self.table.setSortingEnabled(False)
        players=self.state['players'];names={p['id']:p['name'] for p in players}
        if self.state['confirmed']:
            fill_table(self.table,('선택','이름',*[n+' 상승' for n in SKILL_NAMES]),[('',names.get(r['person_id'],'이전 소속 연습생'),*[f'+{v}' for v in r['deltas']]) for r in self.state['results']])
        else:
            fill_table(self.table,('선택','이름',*SKILL_NAMES),[('',p['name'],*p['skills']) for p in players])
            for i,p in enumerate(players):
                item=self.table.item(i,0);item.setData(Qt.ItemDataRole.UserRole,p['id'])
                item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable);item.setCheckState(Qt.CheckState.Unchecked)
                if self.thumbnails:self.table.item(i,1).setIcon(QIcon(self.thumbnails.get(p['photo_path'])))
        self.table.setSortingEnabled(True);self.table.blockSignals(False);self.selection_changed()
    def selection_changed(self,*_):
        count=len(self.selected_ids());d=self.state['day'];editable=bool(d and d.is_maintenance and not self.state['confirmed'])
        self.confirm.setEnabled(editable and 0<count<=LIMIT and self.state['cash']>=count*COST)
        if self.state['confirmed']:text=f'이번 시즌 훈련소 참가 완료 · {len(self.state["results"])}명 · 위 표는 실제 상승량입니다.'
        elif not editable:text='훈련소는 중간 정비 주간에만 참가할 수 있습니다.'
        else:text=f'선택 {count}/{LIMIT}명 · 비용 {count*COST:,}원 · 보유금 {self.state["cash"]:,}원'
        if editable and count>LIMIT:text+=' · 최대 5명까지 선택해 주세요.'
        elif editable and count*COST>self.state['cash']:text+=' · 자금이 부족합니다.'
        self.status.setText(text)
    def send(self):
        ids=self.selected_ids()
        if not self.confirm.isEnabled():return
        if QMessageBox.question(self,'훈련소 참가',f'{len(ids)}명을 훈련소에 보내고 {len(ids)*COST:,}원을 지급할까요?\n확정 후 이번 시즌 참가 인원을 바꿀 수 없습니다.')!=QMessageBox.StandardButton.Yes:return
        try:self.service.trainee_camp.send(self.agency,ids)
        except ValueError as error:QMessageBox.warning(self,'훈련소 안내',str(error));return
        self.reload()
