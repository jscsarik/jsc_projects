"""Lightweight postseason stage. Reads saved facts; never prepares/plays a game."""
from contextlib import closing
from collections import Counter
import json
from PySide6.QtCore import Qt,Signal,QPointF,QSettings
from PySide6.QtGui import QPainter,QColor,QPen,QPolygonF
from PySide6.QtWidgets import QWidget,QFrame,QLabel,QPushButton,QVBoxLayout,QHBoxLayout,QGridLayout,QStackedWidget,QProgressBar,QScrollArea,QComboBox,QSizePolicy,QLayout
from .postseason_effects import PostseasonShow,LEVELS

ROUND_NAMES={1:'오프닝 · 3위와 4위',2:'준결승 · 2위와 진출팀',3:'피날레 · 결승'}

class StageFrame(QFrame):
    """Static string lights and confetti; no assets, animation or game RNG."""
    def paintEvent(self,event):
        super().paintEvent(event)
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor('#ddc6e9'),1));p.drawLine(18,18,self.width()-18,18)
        for i in range(1,12):
            x=18+(self.width()-36)*i/12;p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor('#ead5b1') if i%3==0 else QColor('#dcc3ed'));p.drawEllipse(QPointF(x,18),2.3,2.3)
        for side in (0,1):
            for i in range(5):
                x=20+(i%2)*15;x=self.width()-x if side else x;y=42+i*max(12,(self.height()-65)/5)
                p.setBrush(QColor('#e4c3da') if i%2 else QColor('#dac7ed'))
                p.drawPolygon(QPolygonF([QPointF(x,y-3),QPointF(x+2,y),QPointF(x,y+3),QPointF(x-2,y)]))
        p.end()

def overview(service,season):
    with closing(service.database.connect()) as c:
        c.execute('PRAGMA query_only=ON')
        names=dict(c.execute('SELECT id,name FROM agencies'))
        state=c.execute('SELECT * FROM season_finals WHERE season=?',(season,)).fetchone()
        series=[dict(r) for r in c.execute('SELECT * FROM final_series WHERE season=? ORDER BY round_number',(season,))]
        games=[dict(r) for r in c.execute('SELECT * FROM final_contests WHERE season=? ORDER BY absolute_day,game_number',(season,))]
        spotlight=[]
        from ..postseason_operations import status_at,active
        from ..game_clock import current_game_date
        date=current_game_date(c)
        operation_states={a:status_at(c,season,a,date.absolute_day) for a in names} if date and date.is_postseason and active(c,date.absolute_day) else {}
        ring_award=c.execute('SELECT status,recipient_count FROM championship_ring_awards WHERE season=?',(season,)).fetchone()
        if state and state['champion_id']:
            final_games=[g for g in games if g['kind']=='post' and g['round_number']==3 and g['status']=='completed']
            if final_games:
                events=json.loads(final_games[-1]['events_json'] or '[]')
                counts=Counter(e['person_id'] for e in events if e['success'] and e['agency_id']==state['champion_id'])
                leaders=sorted(counts,key=lambda p:(-counts[p],p))[:2]
                if leaders:
                    from ..customization import activity_names
                    player_names=activity_names(c,dict(c.execute('SELECT id,name FROM people WHERE id IN ('+','.join('?' for _ in leaders)+')',leaders)))
                    spotlight=[f'{player_names.get(p,p)} · 성공 판정 {counts[p]}회' for p in leaders]
    for s in series:
        s['wins']={s['agency_a']:0,s['agency_b']:0}
        for g in games:
            if g['kind']=='post' and g['round_number']==s['round_number'] and g['status']=='completed':s['wins'][json.loads(g['result_json'])['order'][0]]+=1
    return dict(season=season,names=names,state=dict(state) if state else None,series=series,games=games,spotlight=spotlight,calendar=service.database.date_at(0).calendar,
        operation_states=operation_states,ring_award=dict(ring_award) if ring_award else None)

def stakes(data,identity):
    game=next((g for g in data['games'] if g['id']==identity),None)
    if not game:return '오늘의 특별한 무대를 준비해 주세요.'
    if game['kind']=='tie':return '정규 시즌의 순위를 확정하는 결정 무대'
    series=next((s for s in data['series'] if s['round_number']==game['round_number']),None)
    if not series:return '다음 무대를 향한 특별한 승부'
    if series['winner_id']:return data['names'][series['winner_id']]+(' 우승 확정' if game['round_number']==3 else ' 진출 확정')
    contenders=[data['names'][a] for a,w in series['wins'].items() if w==1]
    if not contenders:return '먼저 2승을 거둔 기획사가 '+('챔피언이 됩니다.' if game['round_number']==3 else '다음 무대로 진출합니다.')
    destination='우승 확정' if game['round_number']==3 else '결승 진출' if game['round_number']==2 else '준결승 진출'
    return ' · '.join(contenders)+' 승리 시 '+destination

class FestivalStage(QWidget):
    choose=Signal(str)
    return_home=Signal()
    continue_next=Signal()
    skip_requested=Signal()
    pause_requested=Signal()
    effects_changed=Signal(str)

    def __init__(self,details,parent=None,*,settings_path=None):
        super().__init__(parent);self.data=None;self.cards={};self.mode='home';self.current_fixture=None;self.battle=None
        self.settings=QSettings(str(settings_path),QSettings.Format.IniFormat) if settings_path is not None else None
        self.setObjectName('postseasonFestival')
        self.setStyleSheet('''
            QWidget#postseasonFestival {background:#fcf9ff;}
            QFrame#festivalHero {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #eee4fb,stop:.55 #fff0f5,stop:1 #fff9e9);border:1px solid #d9c6ec;border-radius:18px;}
            QFrame#festivalCard {background:#fffdfd;border:1px solid #e2d3ed;border-radius:13px;}
            QLabel {background:transparent;color:#62477d;}
            QLabel#festivalHeadline {font-size:27px;font-weight:700;color:#80519b;}
            QLabel#festivalBig {font-size:30px;font-weight:700;color:#8252a1;}
            QLabel#festivalEyebrow {font-size:12px;color:#9b77b1;}
            QPushButton {padding:8px 14px;border:1px solid #d9c4eb;border-radius:10px;background:#f0e6fc;color:#694582;}
            QPushButton:hover {background:#e6d6f8;} QPushButton:disabled {background:#f1edf3;color:#a99fb1;border-color:#e6dfea;}
            QProgressBar {border:1px solid #e0cde9;border-radius:7px;background:#fff8fc;text-align:center;min-height:16px;color:#73508e;}
            QProgressBar::chunk {background:#c9a5e4;border-radius:6px;}
        ''')
        outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);outer.setSpacing(8)
        bar=QHBoxLayout();self.home_button=QPushButton('대진 메인');self.details_button=QPushButton('일정·출전자·상세 기록')
        self.home_button.clicked.connect(self.return_home);self.details_button.clicked.connect(lambda:self.set_mode('details'))
        bar.addWidget(self.home_button);bar.addStretch();bar.addWidget(QLabel('무대 효과'))
        self.effects_combo=QComboBox();self.effects_combo.setAccessibleName('포스트시즌 효과 강도')
        self.effects_combo.setProperty('keepChoiceLabel',True);self.effects_combo.setMinimumWidth(90)
        self.effects_combo.setToolTip('효과만 조절합니다. 경기 판정·점수·저장 결과는 동일합니다. 낮음은 장식 수를 줄이며, 끔은 모든 무대 애니메이션을 중단합니다.')
        for value,label in LEVELS:self.effects_combo.addItem(label,value)
        level=str(self.settings.value('postseason/effects','normal')) if self.settings else 'normal'
        self.effects_combo.setCurrentIndex(max(0,self.effects_combo.findData(level)))
        bar.addWidget(self.effects_combo);bar.addWidget(self.details_button);outer.addLayout(bar)
        self.showcase=PostseasonShow();self.showcase.set_level(self.effects_combo.currentData());outer.addWidget(self.showcase)
        self.effects_combo.currentIndexChanged.connect(self.change_effects)
        self.stack=QStackedWidget();self.stack.setMinimumSize(0,0)
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Ignored)
        self.stack.layout().setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        outer.addWidget(self.stack,1);self.pages={}
        home=QWidget();home_box=QVBoxLayout(home);home_box.setContentsMargins(2,2,2,2);home_box.setSpacing(10)
        hero,hero_box=self.panel('festivalHero');self.banner=self.label('✦  포스트시즌  ✦','festivalHeadline');self.subtitle=self.label('연말 스페셜 스테이지','festivalEyebrow')
        hero_box.addWidget(self.banner);hero_box.addWidget(self.subtitle);home_box.addWidget(hero)
        self.summary=self.label('정규 시즌의 마지막 무대를 기다리고 있어요.');home_box.addWidget(self.summary)
        stages=QHBoxLayout();self.round_cards=[]
        for number in range(1,4):
            frame,box=self.panel('festivalCard');box.addWidget(self.label(ROUND_NAMES[number],'festivalEyebrow'));body=self.label('진출 기획사 미확정');box.addWidget(body);self.round_cards.append((frame,body));stages.addWidget(frame,1)
            if number<3:stages.addWidget(self.label('›'))
        home_box.addLayout(stages);home_box.addWidget(self.label('오늘의 무대','festivalEyebrow'))
        self.operations_hint=self.label('');home_box.addWidget(self.operations_hint)
        self.today_box=QVBoxLayout();self.empty=self.label('오늘 진행할 경기가 없습니다.');self.today_box.addWidget(self.empty);home_box.addLayout(self.today_box)
        self.next_hint=self.label('');home_box.addWidget(self.next_hint);self.champion_button=QPushButton('챔피언 피날레 보기');self.champion_button.clicked.connect(lambda:self.set_mode('champion'));home_box.addWidget(self.champion_button);home_box.addStretch()
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.Shape.NoFrame);scroll.setWidget(home);self.add_page('home',scroll)
        self.add_page('details',details)
        self.scene_labels={}
        for mode in ('vs','progress','result','champion'):
            scene=QWidget();box=QVBoxLayout(scene);box.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint);box.setContentsMargins(2,8,2,8);box.addStretch(1)
            frame,inside=self.panel('festivalHero');inside.setContentsMargins(24,28,24,28);inside.setSpacing(18)
            frame.setMinimumHeight(250)
            eyebrow=self.label('✦  연말 스페셜 스테이지  ✦','festivalEyebrow',True);title=self.label('','festivalHeadline',True);teams=self.label('','festivalBig',True);caption=self.label('',center=True)
            for widget in (eyebrow,title,teams,caption):inside.addWidget(widget)
            if mode=='vs':
                self.vs_row=QWidget();self.vs_row.setStyleSheet('background:transparent;');vs_box=QHBoxLayout(self.vs_row);vs_box.setContentsMargins(0,0,0,0)
                self.vs_left=self.label('','festivalBig',True);self.vs_right=self.label('','festivalBig',True)
                vs_box.addWidget(self.vs_left,1);vs_box.addWidget(self.label('VS','festivalEyebrow',True));vs_box.addWidget(self.vs_right,1);inside.insertWidget(2,self.vs_row);teams.hide()
            self.scene_labels[mode]=(title,teams,caption);box.addWidget(frame);box.addStretch(1)
            if mode=='progress':
                # The live participant stage now occupies this space. Summary
                # facts remain in scene_labels for accessible/read-only adapters.
                frame.hide();box.takeAt(0);box.takeAt(box.count()-1);self.progress_layout=box
                self.progress_bar=QProgressBar();self.progress_bar.setRange(0,3);box.addWidget(self.progress_bar)
                self.flow_text=self.label('',center=True);box.addWidget(self.flow_text)
                self.pause_button=QPushButton('일시정지');self.pause_button.clicked.connect(self.pause_requested);box.addWidget(self.pause_button)
            if mode in ('vs','progress'):
                button=QPushButton('소개 건너뛰기' if mode=='vs' else '건너뛰기 · 저장된 결과 확인');button.clicked.connect(self.skip_requested);box.addWidget(button)
                if mode=='vs':self.intro_skip_button=button
            else:
                button=QPushButton('포스트시즌 메인으로');button.clicked.connect(self.return_home);box.addWidget(button)
                if mode=='result':
                    self.next_button=QPushButton('다음 경기 준비');self.next_button.clicked.connect(self.continue_next);box.addWidget(self.next_button)
            self.add_page(mode,scene)

    @property
    def effects(self):return self.effects_combo.currentData()

    def change_effects(self,*_):
        level=self.effects;self.showcase.set_level(level)
        if self.battle:
            self.battle.set_effects(level)
            if hasattr(self.battle,"set_broadcast_intensity"):self.battle.set_broadcast_intensity(level)
        if self.settings:self.settings.setValue('postseason/effects',level);self.settings.sync()
        self.effects_changed.emit(level)

    def install_battle(self,battle):
        self.battle=battle;self.progress_layout.insertWidget(0,battle,1);battle.set_effects(self.effects)

    def header_context(self,fixture=None):
        if not self.data:return {}
        data=self.data;game=next((g for g in data['games'] if fixture and g['id']==fixture.id),None)
        series=next((s for s in data['series'] if game and game['kind']=='post' and s['round_number']==game['round_number']),None)
        if not fixture:
            series=next((s for s in data['series'] if not s['winner_id']),data['series'][-1] if data['series'] else None)
        number=series['round_number'] if series else 0
        label={1:'오프닝',2:'준결승',3:'결승 · FINAL STAGE'}.get(number,'순위 결정 무대' if game else '대진 준비')
        ranks=json.loads(data['state'].get('final_order_json') or '[]') if data['state'] else []
        pair=fixture.agencies if fixture else [(a,data['names'][a]) for a in (series['agency_a'],series['agency_b'])] if series else []
        teams=[(name,(f'{ranks.index(a)+1}위 시드 · ' if a in ranks else '')+f'시리즈 {series["wins"].get(a,0)}승' if series else name) for a,name in pair]
        subtitle=stakes(data,fixture.id) if fixture else '연말 스페셜 무대 · 피날레를 향한 마지막 여정'
        if len(teams)>2:subtitle+=' · '+' / '.join(name for _,name in pair);teams=[]
        return dict(header=f'POSTSEASON · 시즌 {data["season"]} · {label}'+(f' · {game["game_number"]}차전' if game else ''),
            subtitle=subtitle,teams=teams,round_number=number)

    @staticmethod
    def panel(name):
        frame=StageFrame() if name=='festivalHero' else QFrame();frame.setObjectName(name);box=QVBoxLayout(frame);box.setContentsMargins(14,14,14,14);box.setSpacing(8);return frame,box

    @staticmethod
    def label(text,name='',center=False):
        label=QLabel(text);label.setTextFormat(Qt.TextFormat.PlainText);label.setWordWrap(True);label.setMinimumWidth(0)
        if name:label.setObjectName(name)
        if center:label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return label

    def add_page(self,key,widget):self.pages[key]=widget;self.stack.addWidget(widget)

    def set_mode(self,mode):
        self.mode=mode;self.stack.setCurrentWidget(self.pages[mode])
        self.home_button.setEnabled(mode not in ('vs','progress'));self.details_button.setEnabled(mode not in ('vs','progress'))
        if mode=='details':self.showcase.stop();self.showcase.hide()
        else:
            self.showcase.show();self.showcase.present(mode,**self.header_context(None if mode in ('home','champion') else self.current_fixture))
            if mode=='champion' and self.data and self.data['state'] and self.data['state']['champion_id']:
                self.showcase.winner=self.data['names'][self.data['state']['champion_id']]
                self.showcase.teams=[(name,meta+(' · 우승' if name==self.showcase.winner else ' · 준우승')) for name,meta in self.showcase.teams]
        if mode!='progress' and self.battle:self.battle.clear_animations()

    def update_home(self,data,date,fixtures):
        self.data=data;names=data['names'];series=data['series'];state=data['state'];current=next((s for s in series if not s['winner_id']),series[-1] if series else None)
        trained=[names[a] for a,s in data.get('operation_states',{}).items() if s['status'] in ('nonqualified','eliminated')]
        self.operations_hint.setText('생존 팀: 1·2군 프로 전원 출전 후보 · 3경기 연속 출전 금지 · 2군 성장 중단\n훈련 전환: '+(' / '.join(trained) or '해당 기획사 없음')+' · 다음 정상 월요일부터 기존 2군 성장, 실제 선수단 편성 유지' if data.get('operation_states') else '')
        if self.mode=='home':self.showcase.present('home',**self.header_context())
        title=ROUND_NAMES.get(current['round_number'],'대진 준비') if current else '대진 준비'
        self.subtitle.setText(f'시즌 {data["season"]}  ·  {title}  ·  {date}')
        todo=[f for f in fixtures if f.status!='completed'];remaining=3-sum(bool(s['winner_id']) for s in series) if series else 0
        self.summary.setText(f'현재 무대  {title}     ·     오늘 미완료 {len(todo)}경기     ·     남은 시리즈 {remaining}     ·     '+('결승 무대' if current and current['round_number']==3 else '피날레를 향한 여정'))
        for number,(frame,label) in enumerate(self.round_cards,1):
            s=next((s for s in series if s['round_number']==number),None)
            label.setText((f'{names[s["agency_a"]]}  {s["wins"][s["agency_a"]]} : {s["wins"][s["agency_b"]]}  {names[s["agency_b"]]}'
                +(f'\n✦ {names[s["winner_id"]]} 진출' if s['winner_id'] and number<3 else f'\n✦ {names[s["winner_id"]]} 우승' if s['winner_id'] else '\n시리즈 진행 중')) if s else '진출 기획사 미확정')
            if not s and state and state['final_order_json'] and number in (2,3):
                ranks=json.loads(state['final_order_json']);label.setText(names[ranks[3-number]]+'  VS  '+('1R 진출팀' if number==2 else '준결승 진출팀')+'\n다음 무대를 기다리고 있어요.')
        ids={f.id for f in fixtures}
        for identity in list(self.cards):
            if identity not in ids:
                frame,_,_=self.cards.pop(identity);self.today_box.removeWidget(frame);frame.deleteLater()
        for f in fixtures:
            if f.id not in self.cards:
                frame,box=self.panel('festivalCard');text=self.label('');button=QPushButton();button.clicked.connect(lambda checked=False,identity=f.id:self.choose.emit(identity));box.addWidget(text);box.addWidget(button);self.today_box.addWidget(frame);self.cards[f.id]=(frame,text,button)
            frame,label,button=self.cards[f.id];label.setText('  VS  '.join(name for _,name in f.agencies)+'\n'+f.content_name+' · '+('저장된 경기 결과' if f.status=='completed' else stakes(data,f.id)))
            button.setText('저장 결과 보기' if f.status=='completed' else '출전자 선택 · 무대 준비' if f.player_participates else 'AI 대결 · 무대 준비');button.setEnabled(f.status=='completed' or not f.block_reason);button.setToolTip(f.block_reason or '')
        self.empty.setVisible(not fixtures)
        next_game=next((g for g in data['games'] if g['status']!='completed'),None)
        from ..game_clock import GameDate
        self.next_hint.setText('다음 무대: '+str(GameDate(next_game['absolute_day'],self.data['calendar'])) if next_game else '확정된 미완료 경기가 없습니다. 하루 진행은 기존 일정 화면에서 처리합니다.')
        champion=state.get('champion_id') if state else None;self.champion_button.setVisible(bool(champion))
        if champion:
            last=next((s for s in series if s['round_number']==3),None);score=' · '.join(f'{names[a]} {w}승' for a,w in last['wins'].items()) if last else '기록 없음'
            self.scene_labels['champion'][0].setText(f'✦ 시즌 {data["season"]} 챔피언 ✦');self.scene_labels['champion'][1].setText(names[champion]);self.scene_labels['champion'][2].setText(score+'\n빛나는 마지막 무대, 함께 만든 우승을 축하합니다!'+('\n마지막 무대의 활약: '+' / '.join(data['spotlight']) if data['spotlight'] else ''))
            award=data.get('ring_award')
            self.scene_labels['champion'][2].setText(self.scene_labels['champion'][2].text()+('\n우승 반지: 확정 당시 프로 '+str(award['recipient_count'])+'명 지급 완료 · 연습생 제외' if award and award['status']=='awarded' else '\n과거 우승 당시 명단 미확인 · 우승 반지 소급 지급 없음'))

    def introduction(self,fixture):
        self.current_fixture=fixture
        title,teams,caption=self.scene_labels['vs'];title.setText(fixture.content_name);teams.setText('  VS  '.join(n for _,n in fixture.agencies));caption.setText(self.series_text(fixture.id)+'\n'+stakes(self.data,fixture.id)+'\n지금, 특별한 무대가 시작됩니다.');self.intro_skip_button.setText('소개 건너뛰기');self.intro_skip_button.setEnabled(True)
        pair=len(fixture.agencies)==2;self.vs_row.setVisible(pair);teams.setVisible(not pair)
        if pair:self.vs_left.setText(fixture.agencies[0][1]);self.vs_right.setText(fixture.agencies[1][1])
        self.set_mode('vs')

    def series_text(self,identity):
        game=next((g for g in self.data['games'] if g['id']==identity),None)
        series=next((s for s in self.data['series'] if game and game['kind']=='post' and s['round_number']==game['round_number']),None)
        return '시리즈  '+' : '.join(f'{self.data["names"][a]} {w}승' for a,w in series['wins'].items()) if series else '단판 순위 결정전'

    def show_flow(self,fixture,scores,step):
        title,teams,caption=self.scene_labels['progress'];title.setText(('무대가 시작됩니다','초반 흐름','중반 승부','마지막 하이라이트')[step]);teams.setText('   :   '.join(f'{name} {scores.get(a,0)}' for a,name in fixture.agencies));caption.setText(fixture.content_name+'\n무대의 진행 흐름 · 누적 점수');self.progress_bar.setValue(step)
        values=[scores.get(a,0) for a,_ in fixture.agencies]
        self.flow_text.setText('첫 장면을 기다리고 있어요.' if not step else '동점으로 이어지는 무대' if len(set(values))==1 else max(fixture.agencies,key=lambda a:scores.get(a[0],0))[1]+'의 흐름 · 마지막까지 지켜봐 주세요.')
        self.showcase.teams=[(name,caption+f' · 현재 {scores.get(a,0)}점') for (a,_),(name,caption) in zip(fixture.agencies,self.header_context(fixture).get('teams',[]))];self.showcase.update()

    def show_result(self,fixture,result,champion=False,performers=None):
        self.current_fixture=fixture
        names=dict(fixture.agencies);title,teams,caption=self.scene_labels['result'];title.setText('✦ 오늘 무대의 승리 ✦');teams.setText(names.get(result.winner_id,result.winner_id))
        from ..game_clock import GameDate
        next_game=next((g for g in self.data['games'] if g['status']!='completed'),None)
        next_text=(f'다음 무대: {GameDate(next_game["absolute_day"],self.data["calendar"])} · {next_game["game_number"]}차전' if next_game else '현재 확정된 다음 경기가 없습니다.')
        score='   /   '.join(f'{names.get(t["agency_id"],t["agency_id"])} {t["total_score"]}점' for t in result.teams)
        contributions=Counter(e.person_id for e in result.events if e.success and e.agency_id==result.winner_id)
        leaders=sorted(contributions,key=lambda p:(-contributions[p],p))[:2]
        spotlight=' · '.join(f'{(performers or {}).get(p,p)} 성공 {contributions[p]}회' for p in leaders)
        caption.setText(score+'\n'+self.series_text(result.match_id)+'\n'+('챔피언이 결정되었습니다.' if champion else next_text)+('\n이번 무대의 활약: '+spotlight if spotlight else ''))
        current=next((g for g in self.data['games'] if g['id']==result.match_id),None)
        today=bool(current and next_game and next_game['absolute_day']==current['absolute_day'])
        self.next_button.setEnabled(today);self.next_button.setToolTip('현재 날짜의 다음 경기만 준비할 수 있습니다. 다음 날짜는 하루 진행을 이용하세요.' if not today else '')
        self.set_mode('champion' if champion else 'result')
        if not champion:
            self.showcase.winner=names.get(result.winner_id,result.winner_id)
            self.showcase.teams=[(name,meta+(' · 승리' if name==self.showcase.winner else ' · 패배')) for name,meta in self.showcase.teams]
        self.showcase.update()
        if not champion:self.showcase.celebrate('✦ '+names.get(result.winner_id,result.winner_id)+' 승리',False)

    def emphasize(self,events,names,scores,previous):
        """Describe only saved events from the segment just consumed."""
        success=[e for e in events if e.success]
        priority={'deathmatch':3,'leader':2,'main':1,'support':0}
        event=max(success,key=lambda e:(priority.get(e.phase,0),e.sequence),default=None)
        if event:
            label={'deathmatch':'데스매치 성공 ✦','leader':'리더 추가 성공 ✦','main':'주요 능력치 성공 ✧','support':'반짝이는 활약'}.get(event.phase,'성공')
            self.flow_text.setText(f'{names.get(event.person_id,event.person_id)} · {label}')
            self.showcase.celebrate(label)
        values=sorted(scores.values(),reverse=True)
        if len(values)>1 and values[0]-values[1]<=2:self.flow_text.setText('초접전 · 마지막 판정까지 이어지는 무대')
        old=max(previous,key=previous.get) if previous and len(set(previous.values()))>1 else None
        new=max(scores,key=scores.get) if scores and len(set(scores.values()))>1 else None
        if old and new and old!=new:self.flow_text.setText(self.data['names'].get(new,new)+' 역전 · 저장된 누적 점수 기준')

    def hideEvent(self,event):
        self.showcase.stop()
        if self.battle:self.battle.clear_animations()
        super().hideEvent(event)
