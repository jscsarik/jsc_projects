"""Small public auction workspace; no negotiation or simulation logic in widgets."""
import uuid
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QPushButton,QSpinBox,QMessageBox
from .match_page import make_table,fill_table
from ..midseason_market import minimum


class MidseasonMarketPage(QWidget):
    changed=Signal()
    def __init__(self,service,parent=None):
        super().__init__(parent);self.service=service;self.state=None
        box=QVBoxLayout(self);self.info=QLabel();self.info.setWordWrap(True);box.addWidget(self.info)
        tools=QHBoxLayout();self.protection=QComboBox();self.protect=QPushButton('우리 팀 보호 선수 지정')
        self.protect.clicked.connect(lambda:self.act('protect',self.protection.currentData()))
        tools.addWidget(self.protection,1);tools.addWidget(self.protect);box.addLayout(tools)
        self.table=make_table();box.addWidget(self.table,1)
        tools=QHBoxLayout();self.duration=QSpinBox();self.duration.setRange(1,2);self.duration.setSuffix('년 (현재 시즌 포함)')
        self.amount=QSpinBox();self.amount.setRange(1,1000000);self.amount.setSuffix('만원');self.amount.setValue(3000)
        self.apply=QPushButton('영입 신청');self.cancel=QPushButton('신청 취소');self.bid=QPushButton('새 연봉 입찰');self.leave=QPushButton('이 선수 경매 포기')
        for button,kind in ((self.apply,'apply'),(self.cancel,'cancel'),(self.bid,'bid'),(self.leave,'pass')):
            button.clicked.connect(lambda checked=False,k=kind:self.selected_action(k))
        for w in (QLabel('계약 기간'),self.duration,QLabel('새 연봉'),self.amount,self.apply,self.cancel,self.bid,self.leave):tools.addWidget(w)
        box.addLayout(tools);self.table.itemSelectionChanged.connect(self.select)
    def reload(self,people,names,agency):
        self.people=people;self.names=names;self.agency=agency;self.state=self.service.midseason_market.state()
        self.protection.clear();active=self.state['active'];day=self.state['day'];weekday=day.weekday() if active else -1
        self.info.setText('월: 보호 선수 1명 지정 · 화: 영입 신청 · 수: 결과·경매 · 목: 이적 실행 · 일: 후반기 명단 확정\n'
            '경매 금액은 새 연봉입니다. 원소속에는 기존 연봉의 1/3을 별도로 지급합니다. 1년 계약은 현재 시즌까지, 2년은 다음 시즌까지입니다.' if active else
            '중간 이적시장은 전반기 마감 명단을 기준으로 열립니다. 진행 중이던 중간 정비 저장본은 다음 시즌부터 적용됩니다.')
        protected={p['person_id'] for p in self.state['protected']};apps={(p['person_id'],p['agency_id']) for p in self.state['applications']}
        auctions={a['person_id']:a for a in self.state['auctions']};rows=[];ids=[]
        status={'open':'경매 중','decided':'목요일 이적 대기','transferred':'이적 완료','void':'이적 취소'}
        for p in self.state['players']:
            who=people.get(p['person_id'],{});name=who.get('name','기록 없음')
            if p['agency_id']==agency and who.get('career_status') in ('first_team','second_team','pro_pending'):
                self.protection.addItem(('보호 · ' if p['person_id'] in protected else '')+name,p['person_id'])
            a=auctions.get(p['person_id']);reason='보호 선수' if p['person_id'] in protected else p['reason']
            rows.append((name,names.get(p['agency_id'],'—'),p['age'],p['appearances'],f'{p["annual"]//10000:,}만원',
                reason or '영입 가능','신청함' if (p['person_id'],agency) in apps else '—',
                f'{a["annual"]//10000:,}만원 · {a["duration"]}년' if a else '—',names.get(a['winner'],'—') if a else '—',
                names.get(a['turn'],'—') if a else '—',a['reason'] or status[a['status']] if a else '—'))
            ids.append(p['person_id'])
        fill_table(self.table,('선수','전반기 소속','마감 나이','정규 출전','기존 연봉','대상 판정','우리 신청','새 연봉·기간','최고 제안 팀','현재 차례','처리 상태'),rows)
        for i,person in enumerate(ids):self.table.item(i,0).setData(Qt.ItemDataRole.UserRole,person)
        self.protect.setEnabled(weekday==0 and self.protection.count()>0)
        self.apply.setEnabled(weekday==1);self.cancel.setEnabled(weekday==1)
        self.bid.setEnabled(weekday==2);self.leave.setEnabled(weekday==2)
    def select(self):
        row=self.table.currentRow()
        if row<0 or not self.state:return
        person=self.table.item(row,0).data(Qt.ItemDataRole.UserRole)
        a=next((a for a in self.state['auctions'] if a['person_id']==person),None)
        if a:
            self.amount.setValue(minimum(a['annual'])//10000);self.duration.setValue(a['duration'])
            allowed=a['status']=='open' and a['turn']==self.agency and self.state['day'].weekday()==2
            self.bid.setEnabled(allowed);self.leave.setEnabled(allowed)
    def selected_action(self,kind):
        row=self.table.currentRow()
        if row>=0:self.act(kind,self.table.item(row,0).data(Qt.ItemDataRole.UserRole))
    def act(self,kind,person):
        if not person:return
        a=next((a for a in self.state['auctions'] if a['person_id']==person),None)
        p=next(p for p in self.state['players'] if p['person_id']==person)
        from ..finance_service import round_10000
        note=f'원소속 보상금: {round_10000(p["annual"],3)//10000:,}만원 (새 연봉과 별도)\n현재 시즌을 포함한 {self.duration.value()}년 계약입니다.'
        if QMessageBox.question(self,'중간 이적시장',note+'\n선택한 처리를 확정할까요?',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        try:
            self.service.midseason_market.act(self.agency,person,kind,annual=self.amount.value()*10000,
                duration=self.duration.value(),version=a['version'] if a else None,request_id=str(uuid.uuid4()))
            self.changed.emit()
        except (ValueError,RuntimeError) as error:QMessageBox.warning(self,'중간 이적시장',str(error))
