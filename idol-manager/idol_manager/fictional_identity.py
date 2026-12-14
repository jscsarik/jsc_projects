"""Opt-in identity extension. Never backfills/renames the live game on import.

Caller owns the transaction. DB28's people/relationships remain unchanged.
The schema is installed ONLY by explicit write APIs, not by Database startup.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import uuid

from .domain import Person
from .fictional_names import FemaleNameGenerator

SCHEMA_STATEMENTS = (
    '''CREATE TABLE IF NOT EXISTS fictional_identities (
        person_id TEXT PRIMARY KEY REFERENCES people(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
        birth_name TEXT NOT NULL,
        surname TEXT NOT NULL,
        given_name TEXT NOT NULL,
        generator_version TEXT NOT NULL,
        origin TEXT NOT NULL CHECK(origin IN ('attached','virtual')),
        batch_key TEXT,
        ordinal INTEGER,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CHECK(birth_name=surname||given_name),
        CHECK(length(surname) IN (1,2) AND length(given_name)=2),
        CHECK((batch_key IS NULL AND ordinal IS NULL) OR
              (batch_key IS NOT NULL AND length(batch_key)>0 AND ordinal>=0)),
        UNIQUE(batch_key,ordinal))''',
    '''CREATE TRIGGER IF NOT EXISTS fictional_identity_no_update
       BEFORE UPDATE ON fictional_identities BEGIN
       SELECT RAISE(ABORT,'Birth identity is permanent'); END''',
    '''CREATE TRIGGER IF NOT EXISTS fictional_identity_no_delete
       BEFORE DELETE ON fictional_identities BEGIN
       SELECT RAISE(ABORT,'Birth identity cannot be deleted'); END''',
    # Blocks INSERT OR REPLACE even when SQLite recursive_triggers is OFF.
    '''CREATE TRIGGER IF NOT EXISTS fictional_identity_no_replace
       BEFORE INSERT ON fictional_identities
       WHEN EXISTS(SELECT 1 FROM fictional_identities
                   WHERE person_id=NEW.person_id OR
                   (batch_key=NEW.batch_key AND ordinal=NEW.ordinal))
       BEGIN SELECT RAISE(ABORT,'Birth identity cannot be replaced'); END''',
)


@dataclass(frozen=True)
class BirthIdentity:
    person_id: str
    birth_name: str
    surname: str
    given_name: str
    generator_version: str
    origin: str


@contextmanager
def _atomic(c):
    if not c.in_transaction:
        c.execute('BEGIN IMMEDIATE')
    point = 'identity_' + uuid.uuid4().hex
    c.execute('SAVEPOINT ' + point)
    try:
        yield
    except BaseException:
        c.execute('ROLLBACK TO ' + point)
        c.execute('RELEASE ' + point)
        raise
    else:
        c.execute('RELEASE ' + point)


def install_identity_schema(c):
    if not c.execute('PRAGMA foreign_keys').fetchone()[0]:
        raise ValueError('인물 관계 보호를 위해 foreign_keys=ON이 필요합니다.')
    with _atomic(c):
        for statement in SCHEMA_STATEMENTS:
            c.execute(statement)


def get_birth_identity(c, person_id: str) -> BirthIdentity | None:
    """Read-only: missing extension/identity returns None, never draws a name."""
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fictional_identities'").fetchone():
        return None
    row = c.execute('''SELECT person_id,birth_name,surname,given_name,generator_version,origin
                       FROM fictional_identities WHERE person_id=?''', (person_id,)).fetchone()
    return BirthIdentity(*row) if row else None


def _seed(seed, key):
    return hashlib.sha256(('identity-name-v1\0' + str(seed) + '\0' + key).encode('utf-8')).hexdigest()


def _insert(c, person_id, name, origin, batch=None, ordinal=None):
    c.execute('''INSERT INTO fictional_identities
        (person_id,birth_name,surname,given_name,generator_version,origin,batch_key,ordinal)
        VALUES (?,?,?,?,?,?,?,?)''',
        (person_id, name.full_name, name.surname, name.given_name, name.version, origin, batch, ordinal))


def assign_birth_name(c, person_id: str, *, seed) -> BirthIdentity:
    """Explicitly attach once. Existing people.name, name_key and IDs untouched."""
    with _atomic(c):
        install_identity_schema(c)
        current = get_birth_identity(c, person_id)
        if current:
            return current
        if not c.execute('SELECT 1 FROM people WHERE id=?', (person_id,)).fetchone():
            raise ValueError('존재하지 않는 인물입니다.')
        name = FemaleNameGenerator(_seed(seed, person_id)).generate()
        _insert(c, person_id, name, 'attached')
        return get_birth_identity(c, person_id)


def create_virtual_people(c, count: int, *, batch_key: str, seed, unique_names=False) -> tuple[Person, ...]:
    """Photo-free, UUID4 IDs. The saved batch wins over a changed caller seed.

    Returns only Person records; no abilities, age, contract or history is
    synthesized here. A complete batch is published atomically in the caller's
    transaction. Name duplicates never merge two people.
    """
    if type(count) is not int or count <= 0 or not isinstance(batch_key, str) or not batch_key.strip():
        raise ValueError('양의 인원과 고유 생성 배치 키가 필요합니다.')
    with _atomic(c):
        install_identity_schema(c)
        rows = c.execute('''SELECT p.id,p.name,p.name_key,p.photo_path FROM fictional_identities f
            JOIN people p ON p.id=f.person_id WHERE f.batch_key=? ORDER BY f.ordinal''', (batch_key,)).fetchall()
        if rows:
            if len(rows) != count:
                raise ValueError('이미 저장된 배치의 인원은 변경할 수 없습니다.')
            return tuple(Person(*row) for row in rows)
        people = []
        used={r[0] for r in c.execute('SELECT birth_name FROM fictional_identities')} if unique_names else set()
        for ordinal in range(count):
            generator=FemaleNameGenerator(_seed(seed, f'{len(batch_key)}:{batch_key}:{ordinal}'))
            name = generator.generate_unique(used) if unique_names else generator.generate()
            used.add(name.full_name)
            person = Person(str(uuid.uuid4()), name.full_name, '', '')
            person = Person(person.id, person.name, 'fictional:' + person.id, '')
            c.execute('INSERT INTO people(id,name,name_key,photo_path) VALUES (?,?,?,?)',
                      (person.id, person.name, person.name_key, person.photo_path))
            _insert(c, person.id, name, 'virtual', batch_key, ordinal)
            people.append(person)
        return tuple(people)


def annual_virtual_candidates(c, season: int, seed) -> dict[str, str]:
    """Explicit provider for existing intake. Not enabled by any UI/calendar.

    Tokens are identity fingerprints, NOT photo hashes or fake photo paths.
    The existing intake still allocates30 youths/40 adults and all attributes.
    """
    if type(season) is not int or season < 1:
        raise ValueError('올바른 시즌이 필요합니다.')
    people = create_virtual_people(c, 70, batch_key=f'annual-virtual:{season}', seed=seed,unique_names=True)
    from .virtual_world import is_virtual_world,assign_appearances
    if is_virtual_world(c):assign_appearances(c,people,seed=seed)
    return {p.id: 'virtual-identity:' + p.id for p in people}
