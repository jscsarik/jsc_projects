"""Focused fictional identity foundation checks; only temporary test DBs."""
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
import random,sqlite3,tempfile,unittest

from idol_manager.fictional_names import FemaleNameGenerator,KoreanName,acceptable_name
from idol_manager.korean_name_data import FEMALE_GIVEN_NAMES,SURNAME_WEIGHTS
from idol_manager.fictional_identity import (
    install_identity_schema,get_birth_identity,assign_birth_name,
    create_virtual_people,annual_virtual_candidates,
)


class NameTests(unittest.TestCase):
    def test_thousand_names_reproducible_and_curated(self):
        a=FemaleNameGenerator(20261122).generate_many(1000)
        self.assertEqual(a,FemaleNameGenerator(20261122).generate_many(1000))
        self.assertNotEqual(a,FemaleNameGenerator(20261123).generate_many(1000))
        self.assertGreaterEqual(len(FEMALE_GIVEN_NAMES),200)
        for name in a:
            self.assertIn(name.given_name,FEMALE_GIVEN_NAMES)
            self.assertTrue(acceptable_name(name.surname,name.given_name))
        # Common surnames + finite real names naturally produce homonyms.
        self.assertLess(len({n.full_name for n in a}),1000)

    def test_repetition_profanity_and_compound_surname(self):
        self.assertFalse(acceptable_name('이','이슬'))
        self.assertFalse(acceptable_name('윤','윤서'))
        self.assertFalse(acceptable_name('김','나나'))
        self.assertFalse(acceptable_name('변','태희'))
        self.assertTrue(acceptable_name('남궁','서연'))
        names=FemaleNameGenerator(3,surnames=(('이',1),),given_names=('이슬','서연')).generate_many(20)
        self.assertTrue(all(v.full_name=='이서연' for v in names))

    def test_surname_weighting_not_uniform(self):
        from collections import Counter
        import math
        names=FemaleNameGenerator(628).generate_many(20000)
        seen=Counter(n.surname for n in names);total=sum(w for _,w in SURNAME_WEIGHTS)
        for surname,weight in SURNAME_WEIGHTS[:10]:
            p=weight/total;expected=20000*p
            self.assertLessEqual(abs(seen[surname]-expected),6*math.sqrt(20000*p*(1-p))+2)
        self.assertGreater(seen['김'],seen['은']*20)

    def test_no_global_game_rng_consumption(self):
        state=random.getstate();FemaleNameGenerator(10).generate_many(10)
        self.assertEqual(random.getstate(),state)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='idol_identity_');self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'test.sqlite3'
        self.c=sqlite3.connect(self.path);self.addCleanup(self.c.close)
        self.c.execute('PRAGMA foreign_keys=ON')
        from idol_manager.migrations import V1_STATEMENTS
        self.c.execute(V1_STATEMENTS[0]);self.c.commit()

    def test_optional_read_never_installs_or_generates(self):
        before=list(self.c.iterdump())
        self.assertIsNone(get_birth_identity(self.c,'unknown'))
        self.assertEqual(before,list(self.c.iterdump()))

    def test_duplicate_names_different_uuid_and_keys(self):
        with patch('idol_manager.fictional_identity.FemaleNameGenerator') as generator:
            generator.return_value.generate.return_value=KoreanName('김','서연')
            people=create_virtual_people(self.c,2,batch_key='duplicate-test',seed=1)
        self.c.commit()
        self.assertEqual([p.name for p in people],['김서연','김서연'])
        self.assertEqual(len({p.id for p in people}),2)
        self.assertEqual(len({p.name_key for p in people}),2)
        self.assertTrue(all(p.photo_path=='' for p in people))
        for p in people:self.assertEqual(get_birth_identity(self.c,p.id).birth_name,p.name)

    def test_permanence_sql_update_delete_replace_and_seed_change(self):
        person=create_virtual_people(self.c,1,batch_key='one',seed=1)[0];self.c.commit()
        identity=get_birth_identity(self.c,person.id)
        for statement,args in [
            ('UPDATE fictional_identities SET birth_name=? WHERE person_id=?',('이서연',person.id)),
            ('DELETE FROM fictional_identities WHERE person_id=?',(person.id,)),
            ('''INSERT OR REPLACE INTO fictional_identities
                (person_id,birth_name,surname,given_name,generator_version,origin)
                VALUES (?,'이서연','이','서연','changed','virtual')''',(person.id,)),
        ]:
            with self.assertRaises(sqlite3.IntegrityError):self.c.execute(statement,args)
            self.c.rollback()
            self.assertEqual(get_birth_identity(self.c,person.id),identity)
        self.assertEqual(assign_birth_name(self.c,person.id,seed='changed'),identity)
        self.assertEqual(create_virtual_people(self.c,1,batch_key='one',seed='changed'),(person,))
        with self.assertRaises(ValueError):create_virtual_people(self.c,2,batch_key='one',seed=1)

    def test_attach_preserves_legacy_people_and_reopen(self):
        row=('legacy-id','기존 이름','기존 키','assets/idols/old.png')
        self.c.execute('INSERT INTO people VALUES (?,?,?,?)',row);self.c.commit()
        identity=assign_birth_name(self.c,row[0],seed=4);self.c.commit()
        self.assertEqual(tuple(self.c.execute('SELECT * FROM people').fetchone()),row)
        with closing(sqlite3.connect(self.path)) as reopened:
            reopened.execute('PRAGMA foreign_keys=ON')
            with patch('idol_manager.fictional_identity.FemaleNameGenerator',side_effect=AssertionError('rerolled')):
                install_identity_schema(reopened)
                self.assertEqual(assign_birth_name(reopened,row[0],seed=999),identity)
            reopened.commit()
        with self.assertRaises(ValueError):assign_birth_name(self.c,'missing-id',seed=4)

    def test_caller_rollback_and_batch_failure_are_atomic(self):
        install_identity_schema(self.c);self.c.commit()
        self.c.execute('''CREATE TRIGGER fail_second BEFORE INSERT ON fictional_identities
            WHEN NEW.ordinal=1 BEGIN SELECT RAISE(ABORT,'test failure');END''');self.c.commit()
        with self.assertRaises(sqlite3.IntegrityError):create_virtual_people(self.c,3,batch_key='fail',seed=7)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM people').fetchone()[0],0)
        self.c.execute('DROP TRIGGER fail_second');self.c.commit()
        create_virtual_people(self.c,3,batch_key='rollback',seed=7)
        self.c.rollback()
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM people').fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM fictional_identities').fetchone()[0],0)

    def test_same_seed_names_without_name_derived_ids(self):
        first=create_virtual_people(self.c,8,batch_key='repro',seed=5);self.c.commit()
        other=sqlite3.connect(':memory:');self.addCleanup(other.close);other.execute('PRAGMA foreign_keys=ON')
        from idol_manager.migrations import V1_STATEMENTS
        other.execute(V1_STATEMENTS[0])
        second=create_virtual_people(other,8,batch_key='repro',seed=5)
        self.assertEqual([p.name for p in first],[p.name for p in second])
        self.assertTrue(set(p.id for p in first).isdisjoint(p.id for p in second))


class PhotoFreeIntakeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='idol_virtual_intake_');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        from idol_manager.database import Database
        from idol_manager.config import load_settings
        self.db=Database(self.root/'game.sqlite3')
        with closing(self.db.connect()) as c,c:
            people=create_virtual_people(c,200,batch_key='founding-test',seed=10)
        self.db.create_game(people,load_settings(),random.Random(20))
        from tests.game_fixtures import legacy_save
        legacy_save(self.db)
        with closing(self.db.connect()) as c,c:c.execute('UPDATE game_clock SET absolute_day=203')

    def test_photo_free_existing_intake_70_30_40_reopen_and_no_repeat(self):
        from idol_manager.annual_recruitment import intake
        from idol_manager.database import Database
        with closing(self.db.connect()) as c,c:
            before=[tuple(r) for r in c.execute('SELECT * FROM abilities ORDER BY person_id,skill')]
            original_ids={r[0] for r in c.execute('SELECT id FROM people')}
            event=intake(c,self.root,candidate_provider=annual_virtual_candidates)
            self.assertEqual(event['status'],'completed')
            self.assertEqual(tuple(c.execute('SELECT COUNT(*),SUM(initial_age BETWEEN 14 AND 16),SUM(initial_age>=17) FROM annual_entries').fetchone()),(70,30,40))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM annual_assets').fetchone()[0],0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM people WHERE photo_path!=''").fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM annual_secrets').fetchone()[0],2)
            for pid in original_ids:
                self.assertEqual([tuple(r) for r in c.execute('SELECT * FROM abilities WHERE person_id=? ORDER BY skill',(pid,))],[r for r in before if r[0]==pid])
            after=list(c.iterdump())
        self.assertFalse((self.root/'assets/idols').exists())
        restored=Database(self.db.path)
        with closing(restored.connect()) as c,c:
            with patch('idol_manager.fictional_identity.FemaleNameGenerator',side_effect=AssertionError('rerolled')):
                repeated=intake(c,self.root,candidate_provider=annual_virtual_candidates)
            self.assertEqual(repeated,event)
            self.assertEqual(list(c.iterdump()),after)
            from idol_manager.migrations import SCHEMA_VERSION
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())

    def test_legacy_default_not_switched_to_virtual(self):
        from idol_manager.annual_recruitment import intake
        with closing(self.db.connect()) as c,c:
            result=intake(c,self.root)
            self.assertEqual(result['status'],'shortage')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM annual_entries').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM people').fetchone()[0],200)

    def test_normal_photo_provider_still_30_40(self):
        from idol_manager.annual_recruitment import intake
        from tests.test_annual_draft import png
        for i in range(70):png(self.root/'assets/idols'/f'normal{i:03}.png',i)
        with closing(self.db.connect()) as c,c:
            self.assertEqual(intake(c,self.root)['status'],'completed')
            self.assertEqual(tuple(c.execute('SELECT COUNT(*),SUM(initial_age BETWEEN 14 AND 16),SUM(initial_age>=17) FROM annual_entries').fetchone()),(70,30,40))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM fictional_identities').fetchone()[0],200)


if __name__=='__main__':unittest.main()
