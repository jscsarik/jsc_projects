"""Structured career view: facts, contract timeline, folded pay and milestones."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QScrollArea,QToolButton,QTreeWidget,QTreeWidgetItem,QHeaderView
from .match_page import make_table,fill_table

def money(value):return f'{value:,}원' if value is not None else '기록 없음'
def term(start,end):return f'시즌 {start} ~ {end}' if start is not None and end is not None else f'시즌 {start} ~ 만료 미정' if start is not None else '기록 없음'

class ProfileCareerView(QScrollArea):
    def __init__(self,parent=None):
        super().__init__(parent);self.setWidgetResizable(True)
        content=QWidget();self.setWidget(content);box=QVBoxLayout(content)
        self.summary_text=QLabel();self.summary_text.hide()
        box.addWidget(self.heading('현재 계약 요약'));self.summary=make_table();self.summary.setMinimumHeight(260);box.addWidget(self.summary)
        self.more=QToolButton();self.more.setCheckable(True);self.more.setChecked(True);self.more.setText('간단히 보기');box.addWidget(self.more)
        self.details=QWidget();detail=QVBoxLayout(self.details);detail.setContentsMargins(0,0,0,0)
        detail.addWidget(self.heading('계약 변동 이력'));self.events=make_table();self.events.setMinimumHeight(175);self.events.setMaximumHeight(260);detail.addWidget(self.events)
        detail.addWidget(self.heading('급여 지급 내역 · 시즌을 펼치면 회차별 상세 표시'))
        self.payroll=QTreeWidget();self.payroll.setColumnCount(6);self.payroll.setHeaderLabels(['지급 시즌','회차','기본 지급액','실제 지급액','미지급액','당시 기획사']);self.payroll.setAlternatingRowColors(True);self.payroll.setMinimumHeight(170);self.payroll.setMaximumHeight(260);self.payroll.setUniformRowHeights(True)
        self.payroll.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);self.payroll.header().setStretchLastSection(True);detail.addWidget(self.payroll)
        note=QLabel('기본 지급액은 상여·감액 전 금액입니다. 실제 지급액과 미지급액은 저장된 급여 장부 기준이며 연봉과 별개입니다.');note.setWordWrap(True);detail.addWidget(note);box.addWidget(self.details)
        box.addWidget(self.heading('주요 경력·수상'));self.milestones=make_table();self.milestones.setMinimumHeight(170);self.milestones.setMaximumHeight(260);box.addWidget(self.milestones);box.addStretch()
        self.more.toggled.connect(self.toggle_details)
    @staticmethod
    def heading(text):
        label=QLabel(text);label.setStyleSheet('font-size:15px;font-weight:600;padding:7px 0;');return label
    def toggle_details(self,opened):
        self.details.setVisible(opened);self.more.setText('간단히 보기' if opened else '자세히 보기 · 계약 변동 / 급여')
    def populate(self,data,date_text):
        exact=data['exact'];self.more.setVisible(exact);self.details.setVisible(exact and self.more.isChecked());self.milestones.setVisible(exact)
        if not exact:
            fill_table(self.summary,('항목','내용'),[('공개 정보','미지명 후보 · 계약 및 경력 정보 미공개')]);self.summary_text.setText('미지명 후보 · 계약 및 경력 정보 미공개');self.events.setRowCount(0);self.payroll.clear();self.milestones.setRowCount(0);return
        entry=data['biography'];current=data['contract'];identity=data['identity'];facts=dict(entry['rows'])
        initial=entry.get('first_agency','기록 없음')
        if entry.get('first_day') is not None or facts.get('프로 입단')=='미데뷔':
            initial=next((x['agency_name'] for x in entry.get('contracts',[]) if x['start_day']<=data['career']['today'] and x['source']!='master_first_pro_30m_forward_only'),initial)
        rows=[('현재 소속',identity['agency_name'] or '소속 없음'),('현재 신분',facts.get('선수단 구분','기록 없음')),('계약 상태',current['status']),('현재 연봉',money(current['salary'])),('계약 시작·종료 시즌',term(current['start_season'],current['end_season'])),('최초 프로 데뷔',entry['first_label'] if entry.get('first_day') is not None else facts.get('프로 입단','기록 없음')),('프로 입단 경로',entry.get('route','기록 없음') if entry.get('first_day') is not None else '기록 없음'),('최초 소속',initial)]
        fill_table(self.summary,('항목','내용'),rows);self.summary.setSortingEnabled(False);self.summary.resizeRowsToContents();self.summary.setFixedHeight(max(220,self.summary.horizontalHeader().sizeHint().height()+sum(self.summary.rowHeight(i) for i in range(self.summary.rowCount()))+4));self.summary_text.setText('\n'.join(f'{a}: {b}' for a,b in rows))
        career=data['career'];fill_table(self.events,('발생 시점','계약·이적 유형','당시 소속 이동','계약 연봉','계약 기간'),[(date_text(e['day']),e['title'],e['agency'],money(e['annual']),term(e['start_season'],e['end_season'])) for e in career['events']]);self.events.setSortingEnabled(False)
        opened={self.payroll.topLevelItem(i).data(0,Qt.ItemDataRole.UserRole) for i in range(self.payroll.topLevelItemCount()) if self.payroll.topLevelItem(i).isExpanded()}
        self.payroll.clear()
        for group in career['salary_payments']:
            parent=QTreeWidgetItem([f'시즌 {group["season"]}',f'{len(group["rows"])}건',money(group['base']),money(group['paid']),money(group['unpaid']),'시즌 지급 합계']);parent.setData(0,Qt.ItemDataRole.UserRole,group['season']);self.payroll.addTopLevelItem(parent)
            for r in group['rows']:
                child=QTreeWidgetItem([f'시즌 {r["season"]}',f'{r["cycle"]}회',money(r['base_krw']),money(r['paid_krw']),money(r['due_krw']-r['paid_krw']),r['agency_name']]);parent.addChild(child)
                child.setToolTip(2,'계약 연봉: '+money(r['annual_krw'])+' · 이 행은 해당 회차 지급 기록입니다.')
            parent.setExpanded(group['season'] in opened)
        fill_table(self.milestones,('시즌','당시 기획사','주요 경력·수상'),[(f'시즌 {r["season"]}',r['agency'],r['title']) for r in career['milestones']]);self.milestones.setSortingEnabled(False)
        for table in (self.summary,self.events,self.milestones):
            table.resizeColumnsToContents();table.horizontalHeader().setStretchLastSection(True);table.setWordWrap(False)
            for row in range(table.rowCount()):
                for column in range(table.columnCount()):
                    item=table.item(row,column)
                    if item:item.setToolTip(item.text())
        if entry.get('first_day') is not None:self.summary.item(5,1).setToolTip('실제 계약·데뷔 처리 날짜: '+date_text(entry['first_day']))
