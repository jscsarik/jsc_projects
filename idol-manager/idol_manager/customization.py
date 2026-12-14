"""Player-owned virtual identities: permanent aliases and append-only appearance edits."""
from contextlib import closing
import json
import unicodedata
from .game_clock import current_game_date
from .virtual_world import is_virtual_world, saved_appearance, CUSTOMIZED_ASSET_VERSION

V30_STATEMENTS = (
"""CREATE TABLE person_stage_names(person_id TEXT PRIMARY KEY REFERENCES fictional_identities(person_id) ON DELETE RESTRICT,
 stage_name TEXT NOT NULL CHECK(length(trim(stage_name)) BETWEEN 1 AND 20), agency_id TEXT NOT NULL REFERENCES agencies(id),
 confirmed_day INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
"""CREATE TABLE person_appearance_revisions(person_id TEXT NOT NULL REFERENCES person_appearances(person_id) ON DELETE RESTRICT,
 revision INTEGER NOT NULL CHECK(revision>0),asset_version TEXT NOT NULL,config_json TEXT NOT NULL CHECK(json_valid(config_json)),
 agency_id TEXT NOT NULL REFERENCES agencies(id),edited_day INTEGER NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(person_id,revision))""",
)
for table, key in [('person_stage_names','person_id=NEW.person_id'),('person_appearance_revisions','person_id=NEW.person_id AND revision=NEW.revision')]:
    V30_STATEMENTS += tuple(f"CREATE TRIGGER {table}_{op} BEFORE {op.upper()} ON {table} BEGIN SELECT RAISE(ABORT,'Confirmed identity history is immutable'); END" for op in ('update','delete'))
    V30_STATEMENTS += (f"CREATE TRIGGER {table}_replace BEFORE INSERT ON {table} WHEN EXISTS(SELECT 1 FROM {table} WHERE {key}) BEGIN SELECT RAISE(ABORT,'Confirmed identity history cannot be replaced'); END",)
V30_STATEMENTS += (
"""CREATE TRIGGER stage_name_projection AFTER INSERT ON person_stage_names BEGIN
 UPDATE people SET name=NEW.stage_name WHERE id=NEW.person_id; END""",
"""CREATE TRIGGER stage_name_projection_guard BEFORE UPDATE OF name ON people
 WHEN EXISTS(SELECT 1 FROM person_stage_names WHERE person_id=OLD.id AND stage_name<>NEW.name)
 BEGIN SELECT RAISE(ABORT,'Confirmed stage name is permanent'); END""",
"""CREATE TRIGGER appearance_revision_order BEFORE INSERT ON person_appearance_revisions
 WHEN NEW.revision<>1+COALESCE((SELECT MAX(revision) FROM person_appearance_revisions WHERE person_id=NEW.person_id),0)
 BEGIN SELECT RAISE(ABORT,'Appearance revision conflict'); END""",
)


def activity_names(c, fallbacks):
    """Resolve snapshots by ID without modifying saved historical strings."""
    if not fallbacks:return {}
    result=dict(fallbacks)
    for row in c.execute('SELECT id,name FROM people WHERE id IN ('+','.join('?' for _ in result)+')',tuple(result)):
        result[row[0]]=row[1]
    return result


def resolve_display_tree(c,value):
    """Overlay current activity names on decoded record copies, never stored JSON."""
    nodes=[]
    def walk(item):
        if isinstance(item,dict):
            person=item.get('person_id') or item.get('id')
            if person and 'name' in item:nodes.append((person,item))
            for child in item.values():walk(child)
        elif isinstance(item,(list,tuple)):
            for child in item:walk(child)
    walk(value)
    names=activity_names(c,{person:item['name'] for person,item in nodes})
    for person,item in nodes:item['name']=names[person]
    return value


def normalize_stage_name(name):
    if not isinstance(name,str) or any(unicodedata.category(ch).startswith('C') for ch in name):
        raise ValueError('예명에는 제어문자를 사용할 수 없습니다.')
    name=unicodedata.normalize('NFC',name).strip()
    if not 1<=len(name)<=20 or not any(x.isalnum() for x in name) or any(not (x.isalnum() or x in ' ·-') for x in name):
        raise ValueError('예명은 한글·문자·숫자 등 1~20자로 입력해 주세요.')
    return name


class CustomizationService:
    def __init__(self,database):self.database=database;self.generation=0

    def _changed(self,person):
        self.generation+=1
        import sys
        module=sys.modules.get('idol_manager.ui.thumbnails')
        if module:module.ThumbnailCache.invalidate_person(self.database.path,person)

    def _reason(self,c,person):
        if not is_virtual_world(c):return '가상 아이돌 모드에서만 편집할 수 있습니다.'
        row=c.execute('SELECT r.agency_id,r.career_status FROM roster_memberships r JOIN player_settings p ON p.agency_id=r.agency_id WHERE r.person_id=?',(person,)).fetchone()
        if not row or row[1] not in ('pro_pending','first_team','second_team','trainee'):return '계약과 소속이 확정된 우리 팀 아이돌만 편집할 수 있습니다.'
        if not c.execute("SELECT 1 FROM draft_state WHERE status='completed'").fetchone():return '창단 드래프트 완료 후 편집할 수 있습니다.'
        if c.execute("SELECT 1 FROM founding_contracts WHERE person_id=? AND agency_id=? AND status='pending'",(person,row[0])).fetchone():return '창단 계약 확정 후 편집할 수 있습니다.'
        if c.execute("SELECT 1 FROM annual_turns t JOIN annual_sessions s ON s.season=t.season WHERE t.person_id=? AND t.agency_id=? AND s.status<>'completed'",(person,row[0])).fetchone():return '연간 드래프트 계약 확정 후 편집할 수 있습니다.'
        if c.execute("SELECT 1 FROM market_negotiations WHERE person_id=? AND agency_id=? AND status='open'",(person,row[0])).fetchone():return '영입 협상이 진행 중입니다.'
        day=current_game_date(c).absolute_day
        if not c.execute('SELECT 1 FROM finance_contracts WHERE person_id=? AND agency_id=? AND start_day<=? AND (end_day IS NULL OR end_day>?)',(person,row[0],day,day)).fetchone():return '유효한 계약이 필요합니다.'
        if not saved_appearance(c,person):return '픽셀 외형이 없는 인물입니다.'
        return ''

    def state(self,person):
        with closing(self.database.connect()) as c:
            birth=c.execute('SELECT birth_name FROM fictional_identities WHERE person_id=?',(person,)).fetchone()
            alias=c.execute('SELECT stage_name FROM person_stage_names WHERE person_id=?',(person,)).fetchone()
            revision=c.execute('SELECT COALESCE(MAX(revision),0) FROM person_appearance_revisions WHERE person_id=?',(person,)).fetchone()[0]
            return dict(birth_name=birth[0] if birth else None,stage_name=alias[0] if alias else None,
                        appearance=saved_appearance(c,person),revision=revision,reason=self._reason(c,person))

    def _authorize(self,c,person):
        reason=self._reason(c,person)
        if reason:raise ValueError(reason)
        return c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()[0],current_game_date(c).absolute_day

    def confirm_stage_name(self,person,name):
        name=normalize_stage_name(name)
        with closing(self.database.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE');agency,day=self._authorize(c,person)
            existing=c.execute('SELECT stage_name FROM person_stage_names WHERE person_id=?',(person,)).fetchone()
            if existing:
                if existing[0]==name:return existing[0]
                raise ValueError('확정한 예명은 변경하거나 삭제할 수 없습니다.')
            c.execute('INSERT INTO person_stage_names(person_id,stage_name,agency_id,confirmed_day) VALUES (?,?,?,?)',(person,name,agency,day))
        self._changed(person)
        return name

    def save_appearance(self,person,config,*,expected_revision):
        from .portraits import pixel_engine
        engine=pixel_engine()
        if not isinstance(config,dict) or set(config)!=set(engine.Appearance.__dataclass_fields__):raise ValueError('외형 설정 8개 항목을 모두 지정해 주세요.')
        config=dict(config)
        try:
            appearance=engine.Appearance(**config);engine.Renderer().validate(appearance)
        except (TypeError,KeyError,ValueError) as error:raise ValueError('유효하지 않은 외형 설정입니다.') from error
        payload=json.dumps(config,sort_keys=True)
        with closing(self.database.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE');agency,day=self._authorize(c,person)
            revision=c.execute('SELECT COALESCE(MAX(revision),0) FROM person_appearance_revisions WHERE person_id=?',(person,)).fetchone()[0]
            if saved_appearance(c,person)==(CUSTOMIZED_ASSET_VERSION,config):return revision
            if revision!=expected_revision:raise ValueError('외형이 다른 창에서 변경되었습니다. 다시 열어 주세요.')
            c.execute('INSERT INTO person_appearance_revisions(person_id,revision,asset_version,config_json,agency_id,edited_day) VALUES (?,?,?,?,?,?)',(person,revision+1,CUSTOMIZED_ASSET_VERSION,payload,agency,day))
        self._changed(person)
        return revision+1
