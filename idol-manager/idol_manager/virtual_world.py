"""DB29 test-world mode and permanent pixel appearance configuration."""
import json,random,hashlib
from pathlib import Path
from .fictional_identity import SCHEMA_STATEMENTS

ASSET_VERSION='customize_v001/20-style-final-polish-1'
LEGACY_CUSTOMIZED_ASSET_VERSION=ASSET_VERSION+'+quality-fit-1'
PREVIOUS_CUSTOMIZED_ASSET_VERSION=ASSET_VERSION+'+quality-fit-2'
COMPACT_CUSTOMIZED_ASSET_VERSION=ASSET_VERSION+'+quality-fit-3'
CUSTOMIZED_ASSET_VERSION=ASSET_VERSION+'+quality-fit-4'
PREVIOUS_GENERATED_ASSET_VERSION=ASSET_VERSION+'+eye-fit-1'
COMPACT_GENERATED_ASSET_VERSION=ASSET_VERSION+'+eye-fit-2'
GENERATED_ASSET_VERSION=ASSET_VERSION+'+eye-fit-3'
V29_STATEMENTS=SCHEMA_STATEMENTS+(
    '''CREATE TABLE IF NOT EXISTS virtual_world (
       game_id INTEGER PRIMARY KEY REFERENCES game(id) ON DELETE CASCADE CHECK(game_id=1),
       mode TEXT NOT NULL CHECK(mode='virtual_test'),seed TEXT NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS person_appearances (
       person_id TEXT PRIMARY KEY REFERENCES people(id) ON DELETE RESTRICT ON UPDATE RESTRICT,
       asset_version TEXT NOT NULL,config_json TEXT NOT NULL CHECK(json_valid(config_json)),
       created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''',
    '''CREATE TRIGGER IF NOT EXISTS pixel_appearance_no_update BEFORE UPDATE ON person_appearances
       BEGIN SELECT RAISE(ABORT,'Appearance is permanent'); END''',
    '''CREATE TRIGGER IF NOT EXISTS pixel_appearance_no_delete BEFORE DELETE ON person_appearances
       BEGIN SELECT RAISE(ABORT,'Appearance is permanent'); END''',
    '''CREATE TRIGGER IF NOT EXISTS pixel_appearance_no_replace BEFORE INSERT ON person_appearances
       WHEN EXISTS(SELECT 1 FROM person_appearances WHERE person_id=NEW.person_id)
       BEGIN SELECT RAISE(ABORT,'Appearance cannot be replaced'); END''',
)

def is_virtual_world(c):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE name='virtual_world' AND type='table'").fetchone()
                and c.execute("SELECT 1 FROM virtual_world WHERE game_id=1").fetchone())

def assign_appearances(c,people,*,seed):
    """Creation-time only. Reads/rendering never call this writer."""
    for person in people:
        if not c.execute('SELECT 1 FROM person_appearances WHERE person_id=?',(person.id,)).fetchone():
            value=hashlib.sha256(('appearance-v1\0'+str(seed)+'\0'+person.id).encode()).hexdigest()
            rng=random.Random(value)
            config=dict(face_id=f'F{rng.randint(1,3):02}',hair_id=f'H{rng.randint(1,20):02}',
                        eye_id=f'E{rng.randint(1,20):02}',mouth_id=f'M{rng.randint(1,20):02}',
                        skin_color=f'skin{rng.randint(1,5):02}',hair_color=f'hair{rng.randint(1,7):02}',
                        eye_color=f'eye{rng.randint(1,4):02}',lip_color=f'lip{rng.randint(1,4):02}')
            c.execute('INSERT INTO person_appearances(person_id,asset_version,config_json) VALUES (?,?,?)',
                      (person.id,GENERATED_ASSET_VERSION,json.dumps(config,sort_keys=True)))
        # A source identifier, never a filename or an identity derived from name.
        c.execute('UPDATE people SET photo_path=? WHERE id=? AND photo_path=?',('pixel:'+person.id,person.id,''))

def saved_appearance(c,person_id):
    row=None
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='person_appearance_revisions'").fetchone():
        row=c.execute('SELECT asset_version,config_json FROM person_appearance_revisions WHERE person_id=? ORDER BY revision DESC LIMIT 1',(person_id,)).fetchone()
    if row is None:row=c.execute('SELECT asset_version,config_json FROM person_appearances WHERE person_id=?',(person_id,)).fetchone()
    if not row:return None
    return row[0],json.loads(row[1])
