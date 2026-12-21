"""Age threshold retirement, on disposable saves only."""
import unittest
from contextlib import closing
from tests import test_profile_career_layout as fixture
from idol_manager.retirement_policy import retire_unaffiliated
from idol_manager.market_service import process_market,_new_contract
from idol_manager.database import Database

class UnaffiliatedRetirement(unittest.TestCase):
    setUpClass=classmethod(fixture.ProfileCareerTests.setUpClass.__func__)
    setUp=fixture.ProfileCareerTests.setUp
    rows=fixture.ProfileCareerTests.rows;day=fixture.ProfileCareerTests.day;dump=fixture.ProfileCareerTests.dump
    person=fixture.ProfileCareerTests.person;candidate=fixture.ProfileCareerTests.candidate;start=fixture.ProfileCareerTests.start;data=fixture.ProfileCareerTests.data
    def set_age(self,person,age):
        with closing(self.db.connect()) as c,c:c.execute('UPDATE idols SET age=? WHERE person_id=?',(age,person))
    def retire(self):
        with closing(self.db.connect()) as c,c:return retire_unaffiliated(c)
    def role(self,person):return self.rows('SELECT career_status,agency_id FROM roster_memberships WHERE person_id=?',(person,))[0]
    def test_33_and_35_unaffiliated_retire_but_32_and_affiliated_35_remain(self):
        self.day(7);ids=[r[0] for r in self.rows("SELECT person_id FROM roster_memberships WHERE career_status='unassigned' LIMIT 3")]
        for person,age in zip(ids,(32,33,35)):self.set_age(person,age)
        owned=self.person();self.set_age(owned,35)
        protected={t:self.rows('SELECT * FROM '+t+' ORDER BY 1') for t in ('people','abilities','idols','finance_contracts','finance_ledger','match_results','draft_picks')}
        self.assertEqual(self.retire(),2)
        self.assertEqual(self.role(ids[0]),('unassigned',None))
        for person in ids[1:]:self.assertEqual(self.role(person),('retired',None))
        self.assertEqual(self.role(owned),('second_team','ador'))
        for table,rows in protected.items():self.assertEqual(rows,self.rows('SELECT * FROM '+table+' ORDER BY 1'))
        before=self.dump();self.assertEqual(self.retire(),0);self.assertEqual(before,self.dump())
    def test_existing_fa_rechecked_even_if_market_day_already_processed(self):
        self.day(7);person=self.candidate();self.set_age(person,35)
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE roster_memberships SET career_status='fa' WHERE person_id=?",(person,))
            c.execute('INSERT OR IGNORE INTO market_days VALUES(1,7)')
            process_market(c,7,run_ai=False)
        self.assertEqual(self.role(person),('retired',None))
    def test_age_increase_to_33_retires_fa_without_affecting_owned_player(self):
        person=self.candidate();owned=self.person();self.set_age(person,32);self.set_age(owned,32);self.day(91)
        with closing(self.db.connect()) as c,c:
            from idol_manager.development_service import apply_monday
            apply_monday(c,91)
        self.assertEqual(self.rows('SELECT age FROM idols WHERE person_id=?',(person,)),[(33,)])
        self.assertEqual(self.role(person),('retired',None));self.assertEqual(self.role(owned),('second_team','ador'))
    def test_renewed_older_player_and_valid_contract_are_protected(self):
        owned=self.person();self.set_age(owned,35);self.start(owned,'ador',203,reason='renew',annual=40000000)
        before=self.role(owned);self.retire();self.assertEqual(before,self.role(owned))
        person=self.candidate();self.set_age(person,35)
        with closing(self.db.connect()) as c,c:_new_contract(c,person,'ador',30000000,1,'pro')
        self.retire();self.assertEqual(self.role(person),('unassigned',None))
    def test_pending_offers_and_auction_close_but_receipts_remain(self):
        person=self.candidate();self.day(7);self.set_age(person,33)
        with closing(self.db.connect()) as c,c:
            c.execute("INSERT INTO market_negotiations VALUES ('old-open',1,'ador',?,'fa','open',7,'old')",(person,))
            c.execute("INSERT INTO market_offers VALUES ('old-offer','old-open',1,30000000,1,.8,'1',.99,0,7)")
            c.execute("INSERT INTO market_auctions VALUES ('old-auction',1,?,1,NULL,9,210,'open',NULL,NULL,'{}')",(person,))
            c.execute("INSERT INTO market_bids VALUES ('old-bid','old-auction','jyp',30000000,1,7)")
        offers=self.rows('SELECT * FROM market_offers');bids=self.rows('SELECT * FROM market_bids');self.retire()
        self.assertEqual(self.rows("SELECT status FROM market_negotiations WHERE id='old-open'"),[('abandoned',)])
        self.assertEqual(self.rows("SELECT status FROM market_auctions WHERE id='old-auction'"),[('closed',)])
        self.assertEqual(offers,self.rows('SELECT * FROM market_offers'));self.assertEqual(bids,self.rows('SELECT * FROM market_bids'))
    def test_db36_migration_backs_up_and_is_idempotent(self):
        person=self.candidate();self.set_age(person,35);self.day(7)
        from tests.migration_fixtures import historical_copy
        historical_copy(self.path,self.path,36)
        old=self.rows('SELECT * FROM abilities ORDER BY person_id,skill');ids=self.rows('SELECT * FROM people ORDER BY id')
        db=Database(self.path);self.assertTrue(db.last_backup_path.exists());self.assertEqual(self.role(person),('retired',None))
        from idol_manager.migrations import SCHEMA_VERSION
        self.assertEqual(self.rows('PRAGMA user_version'),[(SCHEMA_VERSION,)])
        self.assertEqual(old,self.rows('SELECT * FROM abilities ORDER BY person_id,skill'));self.assertEqual(ids,self.rows('SELECT * FROM people ORDER BY id'))
        before=self.dump();Database(self.path);self.assertEqual(before,self.dump())
        self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)]);self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_33_year_old_trainee_retires_only_after_termination(self):
        person=self.candidate();self.start(person,'ador',7,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        self.set_age(person,33);self.day(91);self.retire();self.assertEqual(self.role(person),('trainee','ador'))
        before=self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0]
        result=self.service.market.terminate_trainees('ador',[person],request_id='older-trainee')
        self.assertEqual(result['total'],10000000);self.assertEqual(self.role(person),('retired',None))
        self.assertEqual(before-self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0],10000000)
        retired=next(r for r in self.service.profiles.search(role='retired') if r['id']==person)
        self.assertEqual(retired['retired_from_agency_name'],'ADOR')
    def test_pending_draft_reselects_without_reviving_retired_person(self):
        import json
        self.day(203);self.service.annual_draft.rescan()
        with closing(self.db.connect()) as c,c:
            ranks=[r[0] for r in c.execute('SELECT id FROM agencies ORDER BY id')]
            c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json) VALUES(1,'completed','{}','[]',?)",(json.dumps(ranks),))
        self.day(204);api=self.service.annual_draft;api.start();s=api.state();t=s['turn'];person=next(p['id'] for p in s['candidates'] if p['age']>=17)
        api.pick(t['agency_id'],person,expected_pick=1,registration='trainee');self.set_age(person,33);self.retire()
        self.assertEqual(self.role(person),('retired',None));self.assertEqual(api.state()['turn']['pick_number'],1)
        self.assertEqual(api.state()['turn']['status'],'scheduled');self.assertNotIn(person,{p['id'] for p in api.state()['candidates']})
    def test_retirement_rolls_back_with_its_transaction(self):
        person=self.candidate();self.set_age(person,35);self.day(7);before=self.dump()
        with self.assertRaises(RuntimeError):
            with closing(self.db.connect()) as c,c:
                retire_unaffiliated(c);raise RuntimeError('abort')
        self.assertEqual(before,self.dump())

if __name__=='__main__':unittest.main()
