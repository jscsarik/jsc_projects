from contextlib import closing
from ..game_clock import game_date,regular_day_for,season_start,season_end
"""Seven market workspaces; all writes are explicit confirmed facade calls."""
import json,uuid,sqlite3
from PySide6.QtCore import Qt,QSize,Signal,QTimer,QEvent
from PySide6.QtGui import QIcon,QColor,QFont
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QPushButton,QTabWidget,
 QSpinBox,QMessageBox,QListWidget,QListWidgetItem,QAbstractItemView,QLineEdit,QSizePolicy,QSplitter,QGroupBox,QFormLayout)
from ..market_rules import debut_salary,acceptance,raised_offer,draft_raised_offer
from ..game_clock import GameDate
from .match_page import make_table,fill_table,PROFILE_ROLE,SKILL_NAMES
from .finance_page import manwon
from .battle_view import CardPhoto
from .profile_explorer import SortItem

STATE={'open':'진행 중','accepted':'계약 수락','failed':'실패','abandoned':'포기','proposed':'제안','countered':'역제안','accepted_pending':'합의 · 월요일 대기','completed':'완료','rejected':'거절','void':'실행 불가'}
ROLES={'first_team':'1군','second_team':'2군','pro_pending':'편성 전','trainee':'연습생','fa':'FA','unassigned':'신규 후보','retired':'은퇴'}
STATE['expired']='기한 만료'
STATE['closed']='입찰 마감'
STATE['waiting']='연습생 데뷔 대기 · 재계약 불필요'
NEGOTIATION_TYPES={'founding':'창단 계약','draft':'드래프트','renew':'재계약','debut':'프로 데뷔','fa':'FA 영입'}
class MarketPage(QWidget):
    state_changed=Signal()
    profile_requested=Signal(str)
    def __init__(self,service,thumbnails,parent=None):
        super().__init__(parent);self.service=service;self.photos=thumbnails;self._loading=False
        layout=QVBoxLayout(self);layout.setContentsMargins(16,10,16,10);title=QLabel('선수 시장');title.setObjectName('title');layout.addWidget(title)
        self.info=QLabel();self.info.setWordWrap(True);layout.addWidget(self.info)
        views=QHBoxLayout();views.addWidget(QLabel('선수 표 보기'));self.people_view=QComboBox()
        self.people_view.addItem('능력치 · 사진 크게','abilities');self.people_view.addItem('계약 · 입찰 정보','contracts')
        self.people_view.currentIndexChanged.connect(self.apply_people_view);views.addWidget(self.people_view)
        hint=QLabel('후보는 추정 범위만 표시 · 이름 클릭: 상세 프로필');hint.setWordWrap(True);views.addWidget(hint,1);layout.addLayout(views)
        self.tabs=QTabWidget();layout.addWidget(self.tabs,1)
        self.fa_table=make_table();fa=QWidget();box=QVBoxLayout(fa);box.addWidget(self.fa_table,1)
        controls=QHBoxLayout();self.bid_amount=self.amount();self.bid_duration=self.duration();bid=QPushButton('공개 입찰 확정');bid.clicked.connect(self.bid)
        direct=QPushButton('선택 선수 직접 협상');direct.clicked.connect(self.start_fa_selected)
        self.bid_button=bid;self.direct_button=direct
        for w in (QLabel('연봉(만원)'),self.bid_amount,QLabel('계약 시즌'),self.bid_duration,bid,direct):controls.addWidget(w)
        box.addLayout(controls);self.tabs.addTab(fa,'FA 시장')
        negotiation=QWidget();box=QVBoxLayout(negotiation)
        controls=QHBoxLayout();self.person=QComboBox();self.purpose=QComboBox()
        for name,value in (('창단 상위 지명 계약','founding'),('FA 직접 협상','fa'),('재계약','renew'),('프로 데뷔','debut')):self.purpose.addItem(name,value)
        self.purpose.addItem('드래프트 계약 · 기존 지명 협상','draft');self.purpose.model().item(self.purpose.count()-1).setEnabled(False)
        self.purpose.setCurrentIndex(self.purpose.findData('fa'))
        start=QPushButton('협상 열기');start.clicked.connect(self.start_negotiation)
        self.start_button=start
        for w in (self.person,self.purpose,start):controls.addWidget(w)
        self.person.setMinimumWidth(160);self.purpose.setMinimumWidth(140)
        self.person.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        controls.insertWidget(0,QLabel('새 협상'))
        box.addLayout(controls)
        self.negotiation_splitter=QSplitter(Qt.Orientation.Horizontal)
        listing=QWidget();list_box=QVBoxLayout(listing);list_box.setContentsMargins(0,0,0,0)
        filters=QHBoxLayout();self.negotiation_filter=QComboBox();self.negotiation_filter.addItem('진행 중','open');self.negotiation_filter.addItem('전체 협상','all')
        self.negotiation_count=QLabel();filters.addWidget(self.negotiation_filter);filters.addWidget(self.negotiation_count);filters.addStretch();list_box.addLayout(filters)
        self.negotiation_table=make_table();self.negotiation_table.setIconSize(QSize(42,54));self.negotiation_table._default_row_height=62
        self.negotiation_table.horizontalHeader().setSortIndicator(-1,Qt.SortOrder.AscendingOrder)
        list_box.addWidget(self.negotiation_table,1);self.negotiation_splitter.addWidget(listing)
        detail=QGroupBox('선택한 협상');detail.setMinimumWidth(290);details=QVBoxLayout(detail)
        portrait_row=QWidget();portrait=QHBoxLayout(portrait_row);portrait.setContentsMargins(0,0,0,0);portrait.setSpacing(12)
        self.negotiation_photo=CardPhoto(132);self.negotiation_photo.setFixedSize(104,132)
        self.negotiation_photo.setSizePolicy(QSizePolicy.Policy.Fixed,QSizePolicy.Policy.Fixed)
        self.negotiation_photo.clicked.connect(self.open_negotiation_profile);portrait.addWidget(self.negotiation_photo,0,Qt.AlignmentFlag.AlignTop)
        text_panel=QWidget();texts=QVBoxLayout(text_panel);texts.setContentsMargins(0,0,0,0)
        self.negotiation_name=QLabel('협상을 선택해 주세요');self.negotiation_name.setObjectName('sectionTitle');self.negotiation_name.setWordWrap(True);self.negotiation_name.setStyleSheet('font-size:18px;font-weight:700;')
        self.negotiation_detail=QLabel();self.negotiation_detail.setWordWrap(True)
        texts.addWidget(self.negotiation_name);texts.addWidget(self.negotiation_detail);texts.addStretch();portrait.addWidget(text_panel,1);details.addWidget(portrait_row)
        self.negotiation_status=QLabel();self.negotiation_status.setWordWrap(True);details.addWidget(self.negotiation_status)
        self.offer_amount=self.amount();self.offer_duration=self.duration();self.offer_duration.valueChanged.connect(self.preview)
        form=QFormLayout();form.addRow('제안 연봉 (만원)',self.offer_amount);form.addRow('계약 기간',self.offer_duration);details.addLayout(form)
        self.chance=QLabel('목록에서 협상을 선택해 주세요.');self.chance.setWordWrap(True);details.addWidget(self.chance)
        offer=QPushButton('계약 제안 확정');self.offer_button=offer;offer.clicked.connect(self.offer)
        abandon=QPushButton('협상 포기');abandon.clicked.connect(self.abandon)
        details.addWidget(offer);details.addWidget(abandon);details.addStretch();self.negotiation_splitter.addWidget(detail)
        self.negotiation_splitter.setChildrenCollapsible(False);self.negotiation_splitter.setStretchFactor(0,3);self.negotiation_splitter.setStretchFactor(1,1)
        box.addWidget(self.negotiation_splitter,1);self.tabs.addTab(negotiation,'계약 협상')
        trade=QWidget();box=QVBoxLayout(trade);self.other=QComboBox();box.addWidget(self.other)
        self.trade_lineups=QWidget();self.trade_lineups.setMinimumHeight(238)
        self.trade_lineups.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Minimum)
        row=QHBoxLayout(self.trade_lineups);row.setContentsMargins(0,0,0,0);row.setSpacing(10)
        self.pro_a=QComboBox();self.pro_b=QComboBox()
        self.photo_a=CardPhoto(120);self.photo_b=CardPhoto(120);self.photo_a.clicked.connect(lambda:self.profile_requested.emit(self.pro_a.currentData()) if self.pro_a.currentData() else None);self.photo_b.clicked.connect(lambda:self.profile_requested.emit(self.pro_b.currentData()) if self.pro_b.currentData() else None);self.photo_a.setFixedSize(96,120);self.photo_b.setFixedSize(96,120)
        for photo in (self.photo_a,self.photo_b):photo.setSizePolicy(QSizePolicy.Policy.Fixed,QSizePolicy.Policy.Fixed)
        self.extra_a=QListWidget();self.extra_b=QListWidget()
        self.trade_summary_a=QLabel();self.trade_summary_b=QLabel()
        for summary in (self.trade_summary_a,self.trade_summary_b):summary.setWordWrap(True)
        for items in (self.extra_a,self.extra_b):
            items.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection);items.setMinimumHeight(50);items.setMaximumHeight(70)
        for index,(pro,photo,extra,caption) in enumerate(((self.pro_a,self.photo_a,self.extra_a,'보내는 선수'),(self.pro_b,self.photo_b,self.extra_b,'받는 선수'))):
            if index:
                mark=QLabel('↔');mark.setStyleSheet('font-size:26px;font-weight:bold;color:#9766b1;');row.addWidget(mark)
            card=QWidget();card.setMinimumHeight(150);column=QVBoxLayout(card);column.setContentsMargins(4,2,4,2);column.setSpacing(4)
            column.addWidget(QLabel(caption));body=QHBoxLayout();body.setSpacing(10)
            body.addWidget(photo,0,Qt.AlignmentFlag.AlignVCenter)
            fields=QVBoxLayout();fields.setSpacing(4);fields.addWidget(pro)
            fields.addWidget(self.trade_summary_a if index==0 else self.trade_summary_b)
            body.addLayout(fields,1);column.addLayout(body)
            column.addWidget(QLabel('추가 연습생 · 최대 3명 (선택 사항)'));column.addWidget(extra)
            row.addWidget(card,1)
        box.addWidget(self.trade_lineups)
        self.trade_detail=QLabel();self.trade_detail.setWordWrap(True);self.trade_detail.hide();box.addWidget(self.trade_detail)
        controls=QHBoxLayout();self.trade_cash=self.amount(signed=True);send=QPushButton('트레이드 제안');send.clicked.connect(self.send_trade)
        self.trade_send_button=send;self.trade_reply_buttons=[]
        controls.addWidget(QLabel('보상 현금(만원, +우리→상대 / -상대→우리)'));controls.addWidget(self.trade_cash);controls.addWidget(send);box.addLayout(controls)
        self.trade_table=make_table();self.trade_table.setProperty('balancedCompanyColumns',True);self.trade_table._default_row_height=64;self.trade_table.setIconSize(QSize(40,52));box.addWidget(self.trade_table,1);controls=QHBoxLayout()
        for label,action in (('제안 수락','accept'),('제안 거절','reject'),('현재 구성으로 역제안','counter')):
            button=QPushButton(label);button.clicked.connect(lambda _,a=action:self.reply_trade(a));controls.addWidget(button)
            self.trade_reply_buttons.append(button)
        box.addLayout(controls);self.tabs.addTab(trade,'트레이드')
        self.renew_table=make_table();renew_page=QWidget();renew_root=QVBoxLayout(renew_page)
        self.renew_splitter=QSplitter(Qt.Orientation.Vertical);renew_root.addWidget(self.renew_splitter)
        renew_candidates=QWidget();renew_layout=QVBoxLayout(renew_candidates);renew_layout.setContentsMargins(0,0,0,0)
        self.renew_splitter.addWidget(renew_candidates)
        renew_tools=QHBoxLayout();self.renew_all_button=QPushButton('전체 선택');self.renew_clear_button=QPushButton('선택 해제');self.renew_count=QLabel('선택 0명')
        self.renew_all_button.clicked.connect(lambda:self.check_renew_all(True));self.renew_clear_button.clicked.connect(lambda:self.check_renew_all(False))
        renew_tools.addWidget(self.renew_all_button);renew_tools.addWidget(self.renew_clear_button);renew_tools.addWidget(self.renew_count);renew_tools.addStretch();renew_layout.addLayout(renew_tools)
        renew_layout.addWidget(self.renew_table,1);renew_button=QPushButton('선택 선수 재계약 협상');renew_button.clicked.connect(self.start_renew_selected);renew_layout.addWidget(renew_button);self.tabs.addTab(renew_page,'재계약')
        self.decline_renew_button=QPushButton('선택 선수 재계약 포기 · FA 대기');self.decline_renew_button.clicked.connect(self.decline_renewals);renew_layout.addWidget(self.decline_renew_button)
        confirmed=QWidget();confirmed_layout=QVBoxLayout(confirmed);confirmed_layout.setContentsMargins(0,4,0,0)
        self.confirmed_heading=QLabel('다음 시즌 합류 확정');self.confirmed_heading.setObjectName('sectionTitle');self.confirmed_heading.setWordWrap(True)
        confirmed_layout.addWidget(self.confirmed_heading)
        self.confirmed_table=make_table();self.confirmed_table.setMinimumHeight(110);confirmed_layout.addWidget(self.confirmed_table,1)
        self.confirmed_note=QLabel('확정된 계약 기준 · 협상 중이거나 입찰 중인 선수는 포함하지 않습니다.');self.confirmed_note.setWordWrap(True);confirmed_layout.addWidget(self.confirmed_note)
        self.renew_splitter.addWidget(confirmed);self.renew_splitter.setChildrenCollapsible(False)
        self.renew_splitter.setStretchFactor(0,3);self.renew_splitter.setStretchFactor(1,2)
        release=QWidget();box=QVBoxLayout(release);self.release_table=make_table();box.addWidget(self.release_table,1);controls=QHBoxLayout();self.release_method=QComboBox();self.release_method.addItem('즉시 일시불','immediate');self.release_method.addItem('다음 월요일부터 10주 분할','installments');release_button=QPushButton('선택 선수 방출');release_button.clicked.connect(self.release)
        force=QPushButton('채무 강제 매각 실행');force.clicked.connect(self.force_sale)
        self.renew_button=renew_button;self.release_button=release_button;self.force_button=force;self.abandon_button=abandon
        for w in (self.release_method,release_button,force):controls.addWidget(w)
        box.addLayout(controls);self.tabs.addTab(release,'방출')
        trainee=QWidget();box=QVBoxLayout(trainee);self.trainee_table=make_table();box.addWidget(self.trainee_table,1);controls=QHBoxLayout()
        self.trainee_status=QLabel();self.trainee_status.setWordWrap(True);box.insertWidget(0,self.trainee_status)
        recruit=QPushButton('이번 회차 신청 추가');self.recruit_button=recruit;recruit.clicked.connect(self.recruit)
        remove=QPushButton('선택 후보 신청 취소');self.remove_application_button=remove;remove.clicked.connect(self.remove_application)
        clear=QPushButton('신청 전체 취소');self.clear_application_button=clear;clear.clicked.connect(lambda:self.action('신청 전체 취소',lambda:self.service.recruitment.apply(self.agency(),(),expected_revision=self.service.recruitment.state(self.agency())['revision'])))
        results=QPushButton('마감 결과 확인');results.clicked.connect(self.show_recruitment_results)
        debut=QPushButton('선택 연습생 데뷔 협상');debut.clicked.connect(self.debut)
        self.debut_button=debut
        self.terminate_trainee_button=QPushButton('선택 연습생 계약 해지');self.terminate_trainee_button.clicked.connect(self.terminate_trainees)
        controls.addWidget(recruit);controls.addWidget(remove);controls.addWidget(clear);controls.addWidget(results);controls.addWidget(debut);controls.addWidget(self.terminate_trainee_button);box.addLayout(controls);self.tabs.addTab(trainee,'연습생 영입·데뷔')
        self.history_table=make_table();self.tabs.addTab(self.history_table,'거래 기록')
        from .midseason_market_page import MidseasonMarketPage
        self.midseason_tab=MidseasonMarketPage(service,self)
        self.tabs.addTab(self.midseason_tab,'중간 이적시장')
        self.midseason_tab.changed.connect(self.reload)
        self.midseason_tab.changed.connect(self.state_changed.emit)
        self.negotiation_table.itemSelectionChanged.connect(self.select_negotiation)
        self.negotiation_filter.currentIndexChanged.connect(self.render_negotiations)
        self.purpose.currentIndexChanged.connect(self.update_actions)
        self.offer_amount.valueChanged.connect(self.preview);self.person.currentIndexChanged.connect(self.preview)
        self.person.currentIndexChanged.connect(self.update_actions)
        self.other.currentIndexChanged.connect(self.trade_people);self.pro_a.currentIndexChanged.connect(self.trade_preview);self.pro_b.currentIndexChanged.connect(self.trade_preview)
        self.renew_table.itemSelectionChanged.connect(self.select_renew)
        self.renew_table.itemChanged.connect(self.renew_checked)
        self.trainee_table.itemChanged.connect(self.update_actions)
        self.trade_table.itemSelectionChanged.connect(self.select_trade)
        self.photo_refresh_timer=QTimer(self);self.photo_refresh_timer.setSingleShot(True);self.photo_refresh_timer.setInterval(40)
        self.photo_refresh_timer.timeout.connect(self.refresh_market_photos)
        self.photos.changed.connect(self.queue_market_photos)
        self.tabs.currentChanged.connect(self.market_tab_changed)
        for table in (self.fa_table,self.renew_table,self.release_table,self.trainee_table,self.trade_table,self.negotiation_table):
            table.viewport().installEventFilter(self);table.verticalScrollBar().valueChanged.connect(self.queue_market_photos)
        self.negotiation_id=None
    def amount(self,signed=False):
        box=QSpinBox();box.setRange(-1000000 if signed else 1,1000000);box.setValue(0 if signed else 3000);box.setSingleStep(10);return box
    def duration(self):box=QSpinBox();box.setRange(1,2);box.setSuffix('시즌');return box
    def showEvent(self,event):super().showEvent(event);self.reload()
    def agency(self):
        agency=self.service.draft_session.player_agency()
        if agency is None:raise ValueError('플레이어 기획사를 먼저 선택해 주세요.')
        return agency
    def selected(self,table):
        row=table.currentRow()
        if row<0 or table.item(row,0) is None:raise ValueError('선수를 먼저 선택해 주세요.')
        return table.item(row,0).data(Qt.ItemDataRole.UserRole)
    def action(self,label,fn):
        try:
            answer=QMessageBox.question(self,label,label+'을 실행하시겠습니까? 실제 계약·소속·장부에 저장됩니다.',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)
            if answer!=QMessageBox.StandardButton.Yes:return
            result=fn();self.reload();self.state_changed.emit();QMessageBox.information(self,label,STATE.get(result,result) if isinstance(result,str) else '처리를 저장했습니다. 결과와 기록을 확인해 주세요.')
        except (ValueError,RuntimeError,OSError,sqlite3.Error) as error:QMessageBox.warning(self,label,str(error))
    def table_people(self,table,people):
        renewal=table is self.renew_table
        trainee=table is self.trainee_table
        checked=set(self.checked_renew_ids()) if renewal else set()
        if trainee:checked=set(self.checked_trainee_ids())
        values=[]
        for p in people:
            estimate=(f'{sum(r[0] for r in p["ranges"])/8:.1f}~{sum(r[1] for r in p["ranges"])/8:.1f}' if all(p['ranges']) else '미공개') if not p['exact'] else round(p['average'],1)
            highest=self.auctions_by_person.get(p['id']);bids=highest['bids'] if highest else []
            top=max((b['annual'] for b in bids),default=0)
            teams=' / '.join(self.names.get(b['agency_id'],b['agency_id']) for b in bids if b['annual']==top)
            values.append(('',p['name'],p['age'],ROLES.get(p['career_status'],p['career_status']),self.names.get(p['agency_id'] or p['last_agency'],'—'),estimate,
                ('추정 ' if not p['exact'] else '')+manwon(p['market']) if p['market'] else '프로 데뷔 3,000',manwon(p['annual']),p['end_season'] or '미정',
                '부상' if p['injured'] else '정상' if p['exact'] else '미공개',manwon(top),teams or '없음',(str(self.service.database.date_at(highest['deadline']))+f' · {max(0,highest["deadline"]-self.current_day)}일') if highest else '미개설',STATE.get(highest['status'],highest['status'])+(' · '+self.names.get(highest['winner'],highest['winner']) if highest['winner'] else '') if highest else '미개설',
                *[p['skills'][i] if p['exact'] else f'{p["ranges"][i][0]}~{p["ranges"][i][1]}' if p['ranges'][i] else '미공개' for i in range(8)],p['health'] if p['exact'] else '미공개'))
        table.setSortingEnabled(False)
        fill_table(table,('선택·사진' if renewal or trainee else '사진','이름','나이','신분','소속·이전 팀','평균 / 추정 평균','기준 연봉(만원)','계약 연봉(만원)','종료 시즌','부상','최고 입찰(만원)','최고 입찰 팀','입찰 종료','낙찰 상태',*SKILL_NAMES,'건강'),values,people=[p['id'] for p in people],profile_columns=(1,) if renewal or trainee else (0,1))
        table.setSortingEnabled(False)
        for i,p in enumerate(people):
            table.item(i,0).setData(Qt.ItemDataRole.UserRole,p['id']);table.item(i,0).setIcon(QIcon(self.photos.placeholder))
            if renewal:
                item=table.item(i,0);item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if p['id'] in checked else Qt.CheckState.Unchecked)
                item.setToolTip('재계약할 선수를 체크하세요. 이름을 클릭하면 상세 프로필을 엽니다.')
            if trainee and p['agency_id']==self.agency() and p['career_status']=='trainee' and p['debut_season'] is None:
                item=table.item(i,0);item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable);item.setCheckState(Qt.CheckState.Checked if p['id'] in checked else Qt.CheckState.Unchecked)
                item.setToolTip(p.get('debut_wait_reason') or '데뷔 협상은 1명을 체크하세요. 계약 해지는 여러 명 선택 가능하며 1명당 위약금 1,000만원입니다. 버튼을 누르기 전에는 저장되지 않습니다.')
            for column in (5,*range(14,23)):
                previous=table.takeItem(i,column);item=SortItem();item.setData(Qt.ItemDataRole.DisplayRole,previous.data(Qt.ItemDataRole.DisplayRole));table.setItem(i,column,item)
                if column==5:item.setData(Qt.ItemDataRole.UserRole+1,p['average'])
                elif column<22:item.setData(Qt.ItemDataRole.UserRole+1,p['skills'][column-14])
                font=QFont();font.setPixelSize(15);font.setBold(True);item.setFont(font)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if p['exact'] and column>=14:
                    value=p['skills'][column-14] if column<22 else p['health']
                    item.setForeground(QColor('#24745a' if value>=80 else '#345b85' if value>=60 else '#685673'))
        self.style_people_table(table)
        table.setSortingEnabled(True)

    def style_people_table(self,table):
        table.setProperty('balancedCompanyColumns',True)
        table._default_row_height=64
        table.setIconSize(QSize(46,56));table.verticalHeader().setDefaultSectionSize(64)
        for row in range(table.rowCount()):table.setRowHeight(row,64)
        table.setStyleSheet('QTableView {font-size:14px;} QHeaderView::section {font-size:13px;padding:8px;}')
        widths={0:72,1:135,2:60,3:88,4:140,5:125,6:120,7:120,8:90,9:80,10:125,11:160,12:220,13:115}
        for column in range(table.columnCount()):table.setColumnWidth(column,widths.get(column,76))
        visible=set(range(6))|set(range(14,23)) if self.people_view.currentData()=='abilities' else set(range(14))
        hidden=set(range(table.columnCount()))-visible
        controller=getattr(self.window(),'portrait_layout',None);pager=controller.tables.get(table) if controller else None
        if pager and pager.enabled:
            pager.original_columns=hidden;pager.column_page=0;pager.signature=None;pager.revision+=1;pager.queue()
        else:
            for c in range(table.columnCount()):table.setColumnHidden(c,c in hidden)

    def apply_people_view(self,*_):
        for name in ('fa_table','renew_table','release_table','trainee_table'):
            table=getattr(self,name,None)
            if table is not None:self.style_people_table(table)

    def render_negotiations(self,*_):
        sessions=getattr(self,'sessions',())
        active=sum(n['status']=='open' for n in sessions)
        self.negotiation_count.setText(f'진행 중 {active}건 · 전체 {len(sessions)}건')
        visible=[n for n in sessions if self.negotiation_filter.currentData()=='all' or n['status']=='open']
        people=getattr(self,'negotiation_people',{})
        visible.sort(key=lambda n:(n['status']!='open',-(n.get('started_day') or 0),people.get(n['person_id'],{}).get('name','')))
        data=[]
        for n in visible:
            last=n['offers'][-1] if n['offers'] else None
            state='데뷔 대기' if n['status']=='waiting' else STATE.get(n['status'],'확인 필요')
            if n['status']=='open' and last and not last['accepted']:state='재제안 대기'
            data.append((n['id'],'',people.get(n['person_id'],{}).get('name','기록 없음'),NEGOTIATION_TYPES.get(n['purpose'],'기타 계약'),state,
                f'{manwon(last["annual"])}만원' if last else '미제안','자동 계약' if n['purpose']=='founding' else f'{len(n["offers"])} / 3회'))
        table=self.negotiation_table;blocked=table.blockSignals(True);table.setSortingEnabled(False)
        fill_table(table,('협상 ID','사진','이름','협상 종류','상태','제안 연봉','협상 횟수'),data,people=[n['person_id'] for n in visible],profile_columns=(1,2))
        for row,n in enumerate(visible):
            item=table.item(row,1);item.setData(Qt.ItemDataRole.UserRole,n['person_id']);item.setIcon(QIcon(self.photos.placeholder))
            table.setRowHeight(row,62)
        table.setColumnHidden(0,True);table.setProperty('requiredVisibleColumns',[1,2,3,4,5,6])
        for col,width in ((1,60),(2,125),(3,105),(4,105),(5,120),(6,100)):table.setColumnWidth(col,width)
        table.setSortingEnabled(True)
        target=next((row for row in range(table.rowCount()) if table.item(row,0).text()==self.negotiation_id),0 if visible else -1)
        if target>=0:table.setCurrentCell(target,2)
        else:table.clearSelection();table.setCurrentCell(-1,-1)
        table.blockSignals(blocked)
        if not self._loading:self.select_negotiation()
        self.queue_market_photos()

    def update_negotiation_card(self):
        n=next((n for n in getattr(self,'sessions',()) if n['id']==getattr(self,'negotiation_id',None)),None)
        p=getattr(self,'negotiation_people',{}).get(n['person_id']) if n else None
        if not n or not p:
            self.negotiation_photo.original=None;self.negotiation_photo._market_photo_key=None;self.negotiation_photo.clear()
            self.negotiation_name.setText('협상을 선택해 주세요' if not n else '기록 없음')
            self.negotiation_detail.clear();self.negotiation_status.setText('진행 중인 협상을 선택하거나 새 협상을 열어 주세요.' if not n else STATE.get(n['status'],'확인 필요'))
            return
        self.negotiation_name.setText(p['name'])
        age=f'{p["age"]}세 · ' if p.get('age') is not None else ''
        self.negotiation_detail.setText(age+NEGOTIATION_TYPES.get(n['purpose'],'기타 계약'))
        last=n['offers'][-1] if n['offers'] else None
        state='데뷔 대기 · 연습생 재계약 불필요' if n['status']=='waiting' else STATE.get(n['status'],'확인 필요')
        self.negotiation_status.setText(state+(f'\n직전 제안 {manwon(last["annual"])}만원 · {last["duration"]}시즌 · '+('수락' if last['accepted'] else '거절') if last else '\n아직 제안하지 않았습니다.'))
        if self.negotiation_photo.isVisible():
            image=self.photos.get(p.get('photo_path',''))
            if getattr(self.negotiation_photo,'_market_photo_key',None)!=image.cacheKey():
                self.negotiation_photo._market_photo_key=image.cacheKey();self.negotiation_photo.set_photo(image)

    def open_negotiation_profile(self):
        n=next((n for n in getattr(self,'sessions',()) if n['id']==getattr(self,'negotiation_id',None)),None)
        if n:self.profile_requested.emit(n['person_id'])
    def reload(self):
        self._loading=True
        try:
            agency=self.service.draft_session.player_agency();self.people=self.service.market.public_people();self.by_id={p['id']:p for p in self.people};self.names={a.id:a.name for a in self.service.agencies()}
            auctions=self.service.market.auctions();self.auctions_by_person={}
            for a in auctions:self.auctions_by_person.setdefault(a['person_id'],a)
            day=self.service.calendar.state().date;self.current_day=day.absolute_day if day else 0
            self.midseason_tab.reload(self.by_id,self.names,agency)
            self.info.setText(f'{day} · {self.names.get(agency,"플레이어 미선택")} · 표 금액: 만원\n미지명 후보는 추정 범위, 지명·소속 이력이 있는 선수는 공개 현재 능력치를 표시합니다.')
            if day and day.compressed and day.recruitment_period:
                from ..offseason_policy import active,pending
                with closing(self.service.database.connect()) as c:
                    priority=active(c,day);left=len(pending(c,agency)) if priority else 0
                if day.revised_offseason:
                    from ..offseason_policy import description
                    self.info.setText(self.info.text()+'\n'+description(None,day)+f'\n화요일 우선 재계약 미처리 {left}명 · 결렬·포기 선수는 수요일 지명 가능 · 금요일 입찰 마감 후 2일 대기 · 프로 방출은 정비 기간 매일 가능')
                elif priority:
                    self.info.setText(self.info.text()+f'\n월 신규 70명·원소속 우선 재계약 · 화 신규·FA 통합 3R 지명 · 수 FA 시장·계약 개시 · 금 입찰 마감 · 토~일 낙찰·선수단 정리\n월요일 재계약 미처리 {left}명 · 결렬·포기 선수는 화요일 FA 전환 및 지명 가능 · 최고액 갱신 후 2일 대기 유지')
                else:self.info.setText(self.info.text()+'\n이번 시즌은 기존 일정 유지 · 수~일 FA·계약·재계약 · 새 월요일 우선 재계약 일정은 다음 시즌부터 적용')
            if day and day.is_maintenance:self.info.setText(self.info.text()+'\n중간 정비 FA: 금~토요일 협상·계약·입찰 가능 · 금요일 최고액 확정 건은 일요일, 토요일 신규·최고액 갱신 건은 후반기 월요일 정산 · 정원과 자금 조건 유지')
            own=[p for p in self.people if p['agency_id']==agency] if agency else []
            first=sum(p['career_status']=='first_team' for p in own);second=sum(p['career_status']=='second_team' for p in own);pros=sum(p['career_status'] in ('pro_pending','first_team','second_team') for p in own)
            missing_contracts=sum(p['career_status'] in ('pro_pending','first_team','second_team') and p['contract_id'] is None for p in own)
            self.info.setText(self.info.text()+f'\n선수단 점검: 프로 {pros}/16 · 1군 {first}/5 · 2군 {second}/11 · 계약 누락 {missing_contracts}명'+(' · 다음 정규 시즌 전 1군 5명과 양군 리더를 준비해 주세요.' if first!=5 else ''))
            recent={a['person_id'] for a in auctions if day and a['season']==day.season}
            with closing(self.service.database.connect()) as c:
                reserved={r[0] for r in c.execute('SELECT person_id FROM market_draft_rights WHERE season=? AND consumed=0',(day.recruitment_season if day else 1,))}
            self.table_people(self.fa_table,[p for p in self.people if p['age']>=17 and p['id'] not in reserved and (p['agency_id'] is None or p['id'] in recent)])
            renewable=self.service.market.renewal_people(agency) if agency else ()
            self.table_people(self.renew_table,[p for p in renewable if p['career_status'] in ('first_team','second_team','pro_pending') or p.get('renewal_return')])
            target_season=(day.season if day.two_week_preparation and day.is_preparation else day.season+1) if day else 1
            confirmed=[p for p in own if p['contract_id'] and p['end_season'] is not None and p['end_season']>=target_season and (p.get('start_season') is None or p['start_season']<=target_season)]
            self.confirmed_heading.setText(f'{"개막" if day and day.two_week_preparation and day.is_preparation else "다음 시즌"} 합류 확정 · 시즌 {target_season} · {len(confirmed)}명')
            fill_table(self.confirmed_table,('이름','구분','연봉(만원)','계약 기간','상태'),
                [(p['name'],ROLES.get(p['career_status'],p['career_status']),manwon(p['annual']),f'시즌 {p["start_season"]} ~ {p["end_season"]}' if p.get('start_season') is not None else f'시즌 {p["end_season"]}까지','계약 확정') for p in confirmed],
                people=[p['id'] for p in confirmed],profile_columns=(0,))
            for i,p in enumerate(confirmed):self.confirmed_table.item(i,0).setData(Qt.ItemDataRole.UserRole,p['id'])
            for col,width in enumerate((200,90,140,190,120)):self.confirmed_table.setColumnWidth(col,width)
            self.confirmed_note.setText('확정된 계약 기준 · 이름 클릭: 상세 프로필 · 협상 중·입찰 중 및 만료 미정 계약은 포함하지 않습니다.' if confirmed else '다음 시즌까지 유효한 확정 계약이 없습니다. 재계약·영입을 완료하면 여기에 표시됩니다. 만료 미정 계약은 제외합니다.')
            self.table_people(self.release_table,[p for p in own if p['career_status'] in ('first_team','second_team','pro_pending')])

            juniors={p.id for p in self.service.recruitment.candidates()}
            application=self.service.recruitment.state(agency) if agency else None
            self.trainee_status.setText((f"{application['round_number']}차 연습생 신청 {application['count']}/2 · "+('추첨 완료' if application['closed'] else '접수 마감 · 추첨 대기' if application['submitted'] else '하루 진행 시 신청 마감')+'\n신청 중: '+(' / '.join(p['name'] for p in application['targets']) or '없음')) if application else '플레이어 기획사를 선택해 주세요.')
            if application:self.trainee_status.setText(self.trainee_status.text()+'\n'+application['roster']['text'])
            can_apply=bool(agency and application and application['can_apply'] and self.service.draft.state().status=='completed')
            for button in (self.recruit_button,self.remove_application_button,self.clear_application_button):
                button.setEnabled(can_apply);button.setToolTip('하루 진행 전에는 신청을 변경할 수 있습니다.' if can_apply else '모집 1주차 목요일, 창단 수·금요일 또는 일반 월요일의 마감 전에 신청할 수 있습니다.')
            if application and application['roster']['active'] and application['roster']['remaining']==0:
                self.recruit_button.setToolTip('17세 이상 연습생 정원이 찼습니다. 16세 이하는 인원 제한 없이 신청할 수 있습니다. 회차별 신청 제한과 비용 조건은 유지됩니다.')
            if day and day.is_founding:
                from ..founding import stage_hint
                setup=self.service.founding.state()
                hint=stage_hint(day) if setup and setup['protocol']==2 else '기존 창단 세이브: 첫 월요일 계약·편성·리더 지정 절차를 유지합니다.'
                self.info.setText(self.info.text()+'\n'+hint)
            self.table_people(self.trainee_table,[p for p in self.people if p['career_status']=='trainee' and p['agency_id']==agency or p['id'] in juniors])
            selected=self.person.currentData();self.person.clear()
            for p in self.people:
                if p['agency_id'] in (None,agency):self.person.addItem(p['name'],p['id'])
            self.person.setCurrentIndex(max(0,self.person.findData(selected)))
            selected=self.other.currentData();self.other.clear()
            for a in self.service.agencies():
                if a.id!=agency:self.other.addItem(a.name,a.id)
            self.other.setCurrentIndex(max(0,self.other.findData(selected)))
            self.sessions=self.service.market.negotiations(agency) if agency else ()
            self.negotiation_people=dict(self.by_id)
            missing=tuple({n['person_id'] for n in self.sessions}-self.negotiation_people.keys())
            if missing:
                with closing(self.service.database.connect()) as c:
                    for p in c.execute('SELECT p.id,p.name,p.photo_path,i.age FROM people p LEFT JOIN idols i ON i.person_id=p.id WHERE p.id IN ('+','.join('?' for _ in missing)+')',missing):
                        self.negotiation_people[p['id']]=dict(p,market=0,exact=False)
            if not getattr(self,'_negotiation_filter_initialized',False):
                if not any(n['status']=='open' for n in self.sessions):self.negotiation_filter.setCurrentIndex(self.negotiation_filter.findData('all'))
                self._negotiation_filter_initialized=True
            self.render_negotiations()
            self.trades=[t for t in self.service.market.trades() if agency in (t['agency_a'],t['agency_b'])]
            trade_rows=[]
            for t in self.trades:
                terms=json.loads(t['versions'][-1]['terms_json'])
                names=lambda ids:' / '.join(self.by_id.get(p,{}).get('name',p) for p in ids) or '없음'
                money_flow=f'{self.names[t["agency_a"]]} → {self.names[t["agency_b"]]}' if terms.get('cash',0)>=0 else f'{self.names[t["agency_b"]]} → {self.names[t["agency_a"]]}'
                trade_rows.append((t['id'],self.names[t['agency_b'] if agency==t['agency_a'] else t['agency_a']],STATE.get(t['status'],t['status']),t['version'],self.names[t['proposer']],names([terms['pro_a']]),names([terms['pro_b']]),f'{money_flow} · {manwon(abs(terms.get("cash",0)))}만원',names(terms.get('trainees_a',())),names(terms.get('trainees_b',())),str([(v['version'],v['response']) for v in t['versions']])))
            fill_table(self.trade_table,('거래 ID','상대','상태','차수','현재 제안자','A측 프로','B측 프로','현금 보상','A측 연습생','B측 연습생','응답 이력'),trade_rows)
            self.trade_table.setSortingEnabled(False)
            for row in range(self.trade_table.rowCount()):
                identity=self.trade_table.item(row,0).text()
                trade=next(t for t in self.trades if t['id']==identity)
                terms=json.loads(trade['versions'][-1]['terms_json'])
                for column,key in ((5,'pro_a'),(6,'pro_b')):
                    person=self.by_id.get(terms[key])
                    if person:
                        item=self.trade_table.item(row,column);item.setIcon(QIcon(self.photos.placeholder))
                        item.setData(PROFILE_ROLE,person['id'])
            self.trade_table.setSortingEnabled(True)
            history=[dict(h,kind='중간 이적시장 계약') if h['kind']=='midseason_transfer' else h for h in self.service.market.history()]
            fill_table(self.history_table,('날짜','선수','유형','이전 팀','새 팀','당시 연봉(만원)','현금(만원)','위약금(만원)','관련 거래'),[(str(self.service.database.date_at(h['absolute_day'])),self.by_id.get(h['person_id'],{}).get('name',h['person_id']),h['kind'],self.names.get(h['from_agency'],'—'),self.names.get(h['to_agency'],'—'),manwon(h['annual'] or 0),manwon(h['cash']),manwon(h['penalty']),h['related_id'] or '—') for h in history],people=[h['person_id'] for h in history],profile_columns=(1,))
        finally:self._loading=False
        self.trade_people();self.select_negotiation();self.preview();self.update_actions()
        self.queue_market_photos()

    def update_actions(self,*_):
        if self._loading:return
        agency=self.agency()
        for purpose,buttons in (('bid',(self.bid_button,)),('fa',(self.direct_button,)),('renew',(self.renew_button,)),
            ('release',(self.release_button,self.force_button)),('trade',(self.trade_send_button,*self.trade_reply_buttons)),
            ('debut',(self.debut_button,)),(self.purpose.currentData(),(self.start_button,))):
            reason=self.service.market.action_reason(agency,purpose)
            for button in buttons:button.setEnabled(not reason);button.setToolTip(reason)
        people=self.checked_trainee_ids()
        reason=self.service.market.action_reason(agency,'debut')
        if people:
            try:self.service.market.trainee_termination_quote(agency,people);reason=''
            except ValueError as error:reason=str(error)
        self.terminate_trainee_button.setEnabled(bool(people and not reason))
        self.terminate_trainee_button.setToolTip(reason or '미데뷔 소속 연습생을 체크해 주세요. 1명당 위약금 1,000만원 · 확인 후 즉시 지급')
        count=len(self.checked_renew_ids());self.renew_count.setText(f'선택 {count}명')
        decline_reason=self.service.market.action_reason(agency,'priority_decline')
        self.decline_renew_button.setEnabled(bool(count and not decline_reason));self.decline_renew_button.setToolTip(decline_reason or '선택 선수의 재계약을 포기합니다. 다음 드래프트 날 FA 후보로 지명할 수 있습니다.')
        self.renew_button.setText(f'선택 {count}명 재계약 협상 열기' if count else '선택 선수 재계약 협상')
        self.renew_all_button.setEnabled(self.renew_table.rowCount()>0);self.renew_clear_button.setEnabled(count>0)
        n=next((n for n in getattr(self,'sessions',()) if n['id']==getattr(self,'negotiation_id',None)),None)
        reason=self.service.market.action_reason(agency,n['purpose']) if n else '진행할 협상을 선택해 주세요.'
        for button in (self.offer_button,self.abandon_button):button.setEnabled(bool(n and n['status']=='open' and not reason));button.setToolTip(reason)
        for field in (self.offer_amount,self.offer_duration):field.setEnabled(bool(n and n['status']=='open' and not reason))
        if n and n['purpose']=='founding':
            self.abandon_button.setEnabled(False);self.abandon_button.setToolTip('적정 연봉으로 100% 계약됩니다. 계약기간을 선택해 확정해 주세요.')
        if self.purpose.currentData()=='draft':
            self.start_button.setEnabled(False);self.start_button.setToolTip('새 협상을 만들지 않고 목록의 기존 지명 계약을 선택해 제안합니다.')
        if self.person.currentData() is None:self.start_button.setEnabled(False)
        row=self.trade_table.currentRow()
        t=next((t for t in getattr(self,'trades',()) if row>=0 and t['id']==self.trade_table.item(row,0).text()),None)
        if t and t.get('ai_window'):
            w=t['ai_window'];day=self.service.calendar.state().date
            active=bool(day and t['status'] in ('proposed','countered') and t['created_day']<=day.absolute_day<=w['deadline_day'])
            for i,button in enumerate(self.trade_reply_buttons):
                button.setEnabled(active and (i!=2 or w['counter_count']<3))
                button.setToolTip('AI 선제 제안: 다음 주 월요일 마감까지 협상 · 역제안 최대 3회')
    def preview(self,*_):
        if self._loading:return
        n=next((n for n in getattr(self,'sessions',()) if n['id']==getattr(self,'negotiation_id',None)),None)
        self.update_negotiation_card()
        if n and n['status']!='open':
            last=n['offers'][-1] if n['offers'] else None
            self.chance.setText(('계약 수락 · ' if n['status']=='accepted' else STATE.get(n['status'],'종료')+' · ')+(f'{manwon(last["annual"])}만원 · {last["duration"]}시즌' if last else '저장된 제안 없음'))
            return
        if not n:self.chance.setText('목록에서 협상을 선택해 주세요.');return
        if n and n['purpose']=='founding' and n.get('fixed_annual'):
            self.chance.setText(f'적정 연봉 {n["fixed_annual"]//10000:,}만원 고정 · 자동 계약 100%');return
        if n and n['purpose']=='draft' and n.get('fixed_annual'):
            self.chance.setText(f'연습생 등록 · 연봉 3,000만원 고정 · 수락 {n["acceptance_probability"]:.0%} · 3회 거절 시 다른 아이돌 선택');return
        if n and n['purpose']=='debut' and n['status']=='open':
            amount=debut_salary(self.offer_duration.value())//10000
            self.offer_amount.blockSignals(True)
            self.offer_amount.setRange(amount,amount);self.offer_amount.setValue(amount)
            self.offer_amount.setReadOnly(True);self.offer_amount.blockSignals(False)
            self.offer_button.setText('데뷔 계약 확정')
            self.chance.setText(f'{self.offer_duration.value()}시즌 · 연봉 {amount:,}만원 고정 · 자동 계약 100%');return
        p=getattr(self,'negotiation_people',{}).get(n['person_id'])
        last=n['offers'][-1] if n['offers'] else None
        minimum=('다음 최소 '+manwon((draft_raised_offer if n['purpose']=='draft' else raised_offer)(last['annual']))+'만원\n') if last and not last['accepted'] else ''
        if p and p['exact'] and p['market']:
            basis=n['draft_salary'] if n and n['purpose']=='draft' else 30000000 if self.purpose.currentData()=='debut' else p['market']
            ratio=self.offer_amount.value()*10000/basis;self.chance.setText(minimum+f'기준 대비 {ratio:.1%} · 수락 {acceptance(self.offer_amount.value()*10000,basis):.1%}')
        else:self.chance.setText(minimum+'신규 후보 실제 기준·수락 확률 비공개')
    def select_negotiation(self):
        if self._loading:return
        row=self.negotiation_table.currentRow()
        n=next((n for n in getattr(self,'sessions',()) if row>=0 and n['id']==self.negotiation_table.item(row,0).text()),None)
        self.offer_button.setEnabled(bool(n and n['status']=='open' and not self.service.market.action_reason(self.agency(),n['purpose'])))
        if not n:
            self.negotiation_id=None;self.abandon_button.setEnabled(False)
            self.offer_amount.setEnabled(False);self.offer_duration.setEnabled(False);self.preview();return
        self.negotiation_id=n['id'];self.person.setCurrentIndex(self.person.findData(n['person_id']))
        self.purpose.setCurrentIndex(self.purpose.findData(n['purpose']))
        prior=n['offers'][-1] if n['offers'] else None
        fixed=n.get('fixed_annual');self.offer_amount.setRange(fixed//10000,fixed//10000) if fixed else self.offer_amount.setRange(1,1000000)
        if n['purpose']=='draft' and not fixed:self.offer_amount.setRange(max(30000000,draft_raised_offer(prior['annual']) if prior else 30000000)//10000,1000000)
        self.offer_amount.setReadOnly(bool(fixed));self.offer_button.setText('연습생 계약 확정' if fixed and n['purpose']=='draft' else '적정 연봉 자동 계약 확정' if fixed else '계약 제안 확정')
        self.abandon_button.setEnabled(bool(n['purpose']!='founding' and n['status']=='open' and not self.service.market.action_reason(self.agency(),n['purpose'])))
        annual=fixed or (30000000 if n['purpose']=='debut' else (draft_raised_offer(prior['annual']) if n['purpose']=='draft' else raised_offer(prior['annual'])) if prior and n['status']=='open' else prior['annual'] if prior else self.negotiation_people.get(n['person_id'],{}).get('market') or 30000000)
        if n['purpose']=='draft' and not fixed and not prior:annual=n['draft_salary']
        self.offer_amount.setValue(annual//10000)
        if prior:self.offer_duration.setValue(prior['duration'])
        self.preview();self.update_actions()

    def trade_people(self,*_):
        if self._loading:return
        agency=self.service.draft_session.player_agency();other=self.other.currentData()
        for combo,extras,team in ((self.pro_a,self.extra_a,agency),(self.pro_b,self.extra_b,other)):
            combo.blockSignals(True);old=combo.currentData();combo.clear();extras.clear()
            for p in getattr(self,'people',()):
                if p['agency_id']!=team:continue
                picture=self.photos.get(p['photo_path']) if self.photo_a.isVisible() else self.photos.placeholder
                if p['career_status'] in ('first_team','second_team','pro_pending'):combo.addItem(QIcon(picture),p['name'],p['id'])
                elif p['career_status']=='trainee':item=QListWidgetItem(QIcon(picture),p['name']);item.setData(Qt.ItemDataRole.UserRole,p['id']);extras.addItem(item)
            combo.setCurrentIndex(max(0,combo.findData(old)));combo.blockSignals(False)
        self.trade_preview()
        self.update_actions()
    def queue_market_photos(self,*_):
        if self.isVisible() and not self.photo_refresh_timer.isActive():self.photo_refresh_timer.start()
    def market_tab_changed(self,index):
        if index==2 and getattr(self,'by_id',None):self.trade_people()
        self.queue_market_photos()
    def eventFilter(self,obj,event):
        if event.type() in (QEvent.Type.Show,QEvent.Type.Resize,QEvent.Type.Paint):self.queue_market_photos()
        return super().eventFilter(obj,event)

    def refresh_market_photos(self):
        if not self.isVisible():return
        from .thumbnails import update_item_photo
        self.trade_preview()
        self.update_negotiation_card()
        for table in (self.fa_table,self.renew_table,self.release_table,self.trainee_table,self.trade_table,self.negotiation_table):
            if not table.isVisible():continue
            blocked=table.blockSignals(True)
            try:
                first=max(0,table.rowAt(0));last=table.rowAt(max(0,table.viewport().height()-1))
                if last<0:last=table.rowCount()-1
                for row in range(first,min(last+2,table.rowCount())):
                    for col in ((5,6) if table is self.trade_table else (1,) if table is self.negotiation_table else (0,)):
                        if table.isColumnHidden(col):continue
                        item=table.item(row,col);role=PROFILE_ROLE if table is self.trade_table else Qt.ItemDataRole.UserRole
                        person=(getattr(self,'negotiation_people',{}) if table is self.negotiation_table else getattr(self,'by_id',{})).get(item.data(role)) if item else None
                        if person:update_item_photo(item,self.photos.get(person['photo_path']))
            finally:table.blockSignals(blocked)

    def trade_preview(self,*_):
        if self._loading:return
        parts=[]
        for combo,photo,summary in ((self.pro_a,self.photo_a,self.trade_summary_a),(self.pro_b,self.photo_b,self.trade_summary_b)):
            p=getattr(self,'by_id',{}).get(combo.currentData())
            if not p:
                photo.original=None;photo._market_photo_key=None;photo.clear();summary.setText('선수를 선택해 주세요.');continue
            if photo.isVisible():
                image=self.photos.get(p['photo_path'])
                if getattr(photo,'_market_photo_key',None)!=image.cacheKey():photo._market_photo_key=image.cacheKey();photo.set_photo(image)
            summary.setText(f'{p["name"]} · {p["age"]}세 · {ROLES.get(p["career_status"],p["career_status"])} · 평균 {p["average"]:.1f}\n'
                +' / '.join(f'{SKILL_NAMES[i]} {p["skills"][i]}' for i in range(4))+'\n'
                +' / '.join(f'{SKILL_NAMES[i]} {p["skills"][i]}' for i in range(4,8))+'\n'
                +f'건강 {p["health"]} · {"부상" if p["injured"] else "정상"} · 연봉 {manwon(p["annual"])}만원 · 잔여 {p["remaining_seasons"] or "미정"}시즌')
            strengths=sorted(range(8),key=lambda i:(-p['skills'][i],i))[:2]
            parts.append('강점: '+' / '.join(f'{SKILL_NAMES[i]} {p["skills"][i]}' for i in strengths)+f' · 건강 {p["health"]} · 잔여 {p["remaining_seasons"] or "미정"}시즌')
            parts.append(f'{p["name"]} · {p["age"]}세 · 평균 {p["average"]:.1f} · 연봉 {manwon(p["annual"])}만원 · 종료 {p["end_season"] or "미정"} · {"부상" if p["injured"] else "정상"}')
        self.trade_detail.setText('\n'.join(parts))
    def bid(self):self.action('공개 입찰',lambda:self.service.market.bid(self.agency(),self.selected(self.fa_table),self.bid_amount.value()*10000,self.bid_duration.value(),request_id=uuid.uuid4().hex))
    def decline_renewals(self):
        people=self.checked_renew_ids()
        if not people:
            QMessageBox.warning(self,'우선 재계약','재계약을 포기할 선수를 체크해 주세요.');return
        names=' / '.join(self.by_id[p]['name'] for p in people)
        self.action(f'{names} · 재계약 포기 및 드래프트 후보 전환',lambda:[self.service.market.decline_renewal(self.agency(),p) for p in people])

    def start_renew_selected(self):
        checked=self.checked_renew_ids()
        if checked:
            names='\n'.join(self.by_id[p]['name'] for p in checked)
            answer=QMessageBox.question(self,'재계약 일괄 선택',f'{len(checked)}명의 재계약 협상을 여시겠습니까?\n{names}\n\n연봉·계약기간 제안과 계약 확정은 계약 협상 탭에서 개별 진행합니다.',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)
            if answer!=QMessageBox.StandardButton.Yes:return
            opened=[];errors=[]
            for person in checked:
                try:opened.append(self.service.market.start_negotiation(self.agency(),person,'renew'))
                except (ValueError,RuntimeError,OSError,sqlite3.Error) as error:errors.append(f'{self.by_id[person]["name"]}: {error}')
            self.reload()
            if opened:self.tabs.setCurrentIndex(1);self.state_changed.emit()
            message=f'협상 {len(opened)}명 확인 완료. 연봉·계약기간은 각 협상에서 제안해 주세요.'
            if errors:QMessageBox.warning(self,'재계약 처리 결과',message+'\n\n진행하지 못한 선수:\n'+'\n'.join(errors))
            else:QMessageBox.information(self,'재계약 처리 결과',message)
            return
        try:person=self.selected(self.renew_table)
        except ValueError as error:QMessageBox.warning(self,'재계약',str(error));return
        self.person.setCurrentIndex(self.person.findData(person));self.purpose.setCurrentIndex(self.purpose.findData('renew'))
        self.start_negotiation()

    def checked_renew_ids(self):
        return tuple(self.renew_table.item(row,0).data(Qt.ItemDataRole.UserRole) for row in range(self.renew_table.rowCount()) if self.renew_table.item(row,0) and self.renew_table.item(row,0).checkState()==Qt.CheckState.Checked)

    def check_renew_all(self,checked):
        self.renew_table.blockSignals(True)
        for row in range(self.renew_table.rowCount()):self.renew_table.item(row,0).setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self.renew_table.blockSignals(False);self.update_actions()

    def renew_checked(self,item):
        if not self._loading and item.column()==0:self.update_actions()
    def start_fa_selected(self):
        try:person=self.selected(self.fa_table)
        except ValueError as error:QMessageBox.warning(self,'직접 협상',str(error));return
        self.person.setCurrentIndex(self.person.findData(person));self.purpose.setCurrentIndex(self.purpose.findData('fa'))
        self.start_negotiation()
    def start_negotiation(self):
        def run():self.negotiation_id=self.service.market.start_negotiation(self.agency(),self.person.currentData(),self.purpose.currentData());self.tabs.setCurrentIndex(1);return '협상을 열었습니다. 아직 수락 판정은 하지 않았습니다.'
        self.action('협상 열기',run)
    def offer(self):
        def run():
            row=self.negotiation_table.currentRow()
            if row<0:raise ValueError('협상을 먼저 선택해 주세요.')
            identity=self.negotiation_table.item(row,0).text();result=self.service.market.offer(identity,self.offer_amount.value()*10000,self.offer_duration.value(),request_id=uuid.uuid4().hex)
            if result['accepted']:
                blocked=self.negotiation_filter.blockSignals(True)
                self.negotiation_filter.setCurrentIndex(self.negotiation_filter.findData('all'));self.negotiation_filter.blockSignals(blocked)
            return '계약 수락' if result['accepted'] else '거절 · 다음 제안은 5% 인상, 최대 3회입니다.'
        self.action(f'연봉 {self.offer_amount.value():,}만원 · {self.offer_duration.value()}시즌 계약 제안',run)
    def abandon(self):
        def run():
            row=self.negotiation_table.currentRow()
            if row<0:raise ValueError('협상을 먼저 선택해 주세요.')
            result=self.service.market.abandon(self.negotiation_table.item(row,0).text(),self.agency())
            blocked=self.negotiation_filter.blockSignals(True)
            self.negotiation_filter.setCurrentIndex(self.negotiation_filter.findData('all'));self.negotiation_filter.blockSignals(blocked)
            return result
        self.action('협상 포기',run)
    def select_renew(self):
        if self._loading:return
        try:p=self.selected(self.renew_table)
        except ValueError:return
        self.person.setCurrentIndex(self.person.findData(p));self.purpose.setCurrentIndex(self.purpose.findData('renew'))
    def select_trade(self):
        if self._loading:return
        row=self.trade_table.currentRow()
        if row<0:return
        t=next((t for t in self.trades if t['id']==self.trade_table.item(row,0).text()),None)
        if not t:return
        terms=json.loads(t['versions'][-1]['terms_json']);own=self.agency()==t['agency_a']
        self.other.setCurrentIndex(self.other.findData(t['agency_b'] if own else t['agency_a']))
        self.pro_a.setCurrentIndex(self.pro_a.findData(terms['pro_a'] if own else terms['pro_b']))
        self.pro_b.setCurrentIndex(self.pro_b.findData(terms['pro_b'] if own else terms['pro_a']))
        self.trade_cash.setValue((terms.get('cash',0) if own else -terms.get('cash',0))//10000)
        for listing,ids in ((self.extra_a,terms.get('trainees_a' if own else 'trainees_b',())),(self.extra_b,terms.get('trainees_b' if own else 'trainees_a',()))):
            for i in range(listing.count()):listing.item(i).setSelected(listing.item(i).data(Qt.ItemDataRole.UserRole) in ids)
        self.trade_preview()
        self.update_actions()

    def terms(self):return dict(pro_a=self.pro_a.currentData(),pro_b=self.pro_b.currentData(),cash=self.trade_cash.value()*10000,trainees_a=[i.data(Qt.ItemDataRole.UserRole) for i in self.extra_a.selectedItems()],trainees_b=[i.data(Qt.ItemDataRole.UserRole) for i in self.extra_b.selectedItems()])
    def send_trade(self):
        def run():
            identity=self.service.market.propose_trade(self.agency(),self.other.currentData(),self.terms(),request_id=uuid.uuid4().hex)
            return self.service.market.ai_trade_reply(identity,self.other.currentData())
        self.action('트레이드 제안',run)
    def reply_trade(self,action):
        def run():
            row=self.trade_table.currentRow()
            if row<0:raise ValueError('받은 제안을 선택해 주세요.')
            identity=self.trade_table.item(row,0).text();t=next(t for t in self.trades if t['id']==identity);terms=self.terms()
            if self.agency()!=t['agency_a']:terms=dict(pro_a=terms['pro_b'],pro_b=terms['pro_a'],cash=-terms['cash'],trainees_a=terms['trainees_b'],trainees_b=terms['trainees_a'])
            return self.service.market.trade_reply(identity,self.agency(),action,terms=terms,expected_version=t['ai_window']['revision'] if t.get('ai_window') else t['version'])
        row=self.trade_table.currentRow()
        if row<0:QMessageBox.warning(self,'트레이드','받은 제안을 선택해 주세요.');return
        details=' · '.join(self.trade_table.item(row,col).text() for col in (1,5,6,7,8,9))
        self.action('트레이드 '+action+' · '+details,run)
    def release(self):
        try:
            person=self.selected(self.release_table);quote=self.service.market.release_quote(self.agency(),person)
        except ValueError as error:QMessageBox.warning(self,'방출 조건',str(error));return
        method=self.release_method.currentData()
        self.action(f'선수 방출 · 위약금 {quote["total"]:,}원 · {"즉시 지급" if method=="immediate" else "10주 분할"}',lambda:self.service.market.release(self.agency(),person,method,request_id=uuid.uuid4().hex))
    def force_sale(self):self.action('채무 강제 매각',lambda:self.service.market.force_sale(self.agency(),request_id=uuid.uuid4().hex))
    def recruit(self):
        self.action('연습생 계약 신청',lambda:self.service.market.sign_trainee(self.agency(),self.selected(self.trainee_table),request_id=uuid.uuid4().hex))
    def remove_application(self):
        def remove():
            agency=self.agency();state=self.service.recruitment.state(agency);person=self.selected(self.trainee_table)
            return self.service.recruitment.apply(agency,[p['person_id'] for p in state['targets'] if p['person_id']!=person],expected_revision=state['revision'])
        self.action('신청 취소',remove)
    def show_recruitment_results(self):

        agency=self.service.draft_session.player_agency()
        with closing(self.service.database.connect()) as c:
            row=c.execute("SELECT w.absolute_day FROM trainee_weeks w LEFT JOIN trainee_rounds r ON r.game_id=w.game_id AND r.round_key=w.absolute_day WHERE w.status='finalized' ORDER BY COALESCE(r.draw_day,w.absolute_day) DESC LIMIT 1").fetchone()
        if row is None:
            QMessageBox.information(self,'연습생 추첨','아직 마감된 신청이 없습니다. 다른 기획사 신청은 마감 후 공개합니다.');return
        results=self.service.recruitment.results(agency,row[0])
        state=self.service.recruitment.state(agency,row[0]);lines=[str(self.service.database.date_at(state['application_day']))+' 신청 결과']
        for r in results:
            lines.append(self.by_id.get(r['person_id'],{}).get('name',r['person_id'])+' · '+('영입: '+self.names.get(r['winner'],'없음') if r['status']=='signed' else '영입 불가')+' · 신청: '+', '.join(self.names.get(a,a) for a in r['applicants']))
        QMessageBox.information(self,'연습생 추첨 결과','\n'.join(lines) if results else '신청 없음')
    def debut(self):
        try:
            checked=self.checked_trainee_ids()
            if len(checked)>1:raise ValueError('프로 데뷔 협상은 한 명씩 진행합니다. 데뷔할 연습생 1명만 체크해 주세요.')
            identity=checked[0] if checked else self.selected(self.trainee_table)
            person=self.by_id.get(identity)
            if not person or person['agency_id']!=self.agency() or person['career_status']!='trainee':raise ValueError('우리 기획사에 정식 소속된 연습생을 선택해 주세요.')
            if person['age']<17:raise ValueError('프로 데뷔는 17세 이상 연습생만 가능합니다.')
            if person.get('debut_wait_reason'):raise ValueError(person['debut_wait_reason'])
        except ValueError as error:
            QMessageBox.warning(self,'프로 데뷔 협상',str(error));return
        if person.get('inherited_debut'):
            self.action(person['name']+' · 기존 계약 승계 · 프로 2군 승격',lambda:self.service.market.promote_contracted_trainee(self.agency(),identity,expected_contract=person['contract_id']));return
        def run():
            # Capture the trainee ID before confirmation; other controls must
            # never redirect this action to a different player.
            self.negotiation_id=self.service.market.start_negotiation(self.agency(),identity,'debut')
            self.tabs.setCurrentIndex(1)
        self.action(person['name']+' · 프로 데뷔 협상',run)

    def checked_trainee_ids(self):
        return [self.trainee_table.item(row,0).data(Qt.ItemDataRole.UserRole) for row in range(self.trainee_table.rowCount())
            if self.trainee_table.item(row,0) and self.trainee_table.item(row,0).checkState()==Qt.CheckState.Checked]

    def terminate_trainees(self):
        try:
            ids=self.checked_trainee_ids();quote=self.service.market.trainee_termination_quote(self.agency(),ids)
            names='\n'.join(quote['names'][person]+' · 1,000만원' for person in quote['person_ids'])
            prompt=f'{names}\n\n총 {len(ids)}명 · 위약금 {quote["total"]//10000:,}만원을 즉시 지급하고 계약을 해지할까요?\n인물과 과거 기록은 보존됩니다. 취소하면 기존 상태를 유지합니다.'
            if QMessageBox.question(self,'미데뷔 연습생 계약 해지',prompt,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
            result=self.service.market.terminate_trainees(self.agency(),ids,request_id=uuid.uuid4().hex,expected_contracts=quote['contracts'])
            self.reload();self.state_changed.emit();QMessageBox.information(self,'연습생 계약 해지',f'{len(ids)}명 계약 해지 · 위약금 {result["total"]//10000:,}만원 지급 완료')
        except (ValueError,RuntimeError,OSError,sqlite3.Error) as error:QMessageBox.warning(self,'연습생 계약 해지',str(error))

import sqlite3
