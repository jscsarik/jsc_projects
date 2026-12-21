"""Turn-by-turn annual contracts on disposable copies, never user slots."""
from contextlib import closing
from unittest.mock import patch
import unittest
from tests import test_draft_contract_rules as fixture
from idol_manager.market_rules import draft_salary,draft_trainee_acceptance
from idol_manager.market_service import MarketError,internal_market_salary

class DraftTurnContracts(unittest.TestCase):
    setUpClass=classmethod(fixture.AnnualContractRules.setUpClass.__func__)
    setUp=fixture.AnnualContractRules.setUp
    rows=fixture.AnnualContractRules.rows;dump=fixture.AnnualContractRules.dump;day=fixture.AnnualContractRules.day;free=fixture.AnnualContractRules.free
    def start(self):
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE season_calendar SET legacy_seasons=0')
            c.execute('UPDATE offseason_policy SET first_season=1000000')
            c.execute("UPDATE scheduled_matches SET status='completed'")
            c.execute("UPDATE special_events SET status='completed'")
        self.day(205);self.api.start();return self.api.state()
    def select(self,mode='trainee'):
        s=self.start();t=s['turn'];p=next(p for p in s['candidates'] if 17<=p['age']<26 and p['debut_season'] is None)
        if mode=='pro':self.free(t['agency_id'])
        self.api.pick(t['agency_id'],p['id'],expected_pick=1,registration=mode)
        return t,p
    def test_contract_blocks_next_turn_and_wednesday_progress(self):
        t,p=self.select();self.assertEqual(self.api.state()['turn']['pick_number'],1)
        with self.assertRaisesRegex(ValueError,'계약|드래프트'):
            self.service.calendar.advance_day(expected_absolute_day=205)
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=0
            result=self.api.offer(t['agency_id'],30000000,2,expected_pick=1,request_id='ok')
        self.assertTrue(result['accepted']);self.assertEqual(self.api.state()['turn']['pick_number'],2)
        self.assertEqual(result,self.api.offer(t['agency_id'],30000000,2,expected_pick=1,request_id='ok'))
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])
    def test_three_rejections_preserve_turn_and_history_then_replace(self):
        t,p=self.select();old_id=self.api.state()['turn']['pick_id']
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=.999
            for i in range(3):
                self.assertFalse(self.api.offer(t['agency_id'],30000000,1,expected_pick=1,request_id=f'no:{i}')['accepted'])
        s=self.api.state();self.assertEqual((s['turn']['pick_number'],s['turn']['status']),(1,'scheduled'))
        self.assertNotEqual(s['turn']['pick_id'],old_id);self.assertNotIn(p['id'],{x['id'] for x in s['candidates']})
        self.assertEqual(self.rows('SELECT COUNT(*) FROM market_offers'),[(3,)])
        before=self.dump();self.api.offer(t['agency_id'],30000000,1,expected_pick=1,request_id='no:2');self.assertEqual(before,self.dump())
        q=next(x for x in s['candidates'] if x['age']<17)
        self.api.pick(t['agency_id'],q['id'],expected_pick=1)
        self.assertEqual(self.api.state()['turn']['pick_number'],2)
        self.assertEqual(self.rows('SELECT COUNT(*) FROM annual_entries'),[(70,)])
        self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)])
    def test_professional_discount_and_five_percent_rule(self):
        t,p=self.select('pro')
        with closing(self.db.connect()) as c:basis=internal_market_salary(c,p['id'])
        self.assertEqual(self.api.state()['negotiation']['draft_salary'],draft_salary(basis))
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=.999
            result=self.api.offer(t['agency_id'],draft_salary(basis),1,expected_pick=1,request_id='pro:1')
            self.assertAlmostEqual(result['probability'],.8)
            with self.assertRaisesRegex(MarketError,'5%'):self.api.offer(t['agency_id'],draft_salary(basis),1,expected_pick=1,request_id='pro:low')
    def test_ability_probability_is_bounded_and_monotone(self):
        chances=[draft_trainee_acceptance([ca]*8) for ca in range(101)]
        self.assertEqual(chances,sorted(chances,reverse=True));self.assertEqual(chances[0],.95);self.assertEqual(chances[-1],.75)
        self.assertEqual(draft_salary(40000000),34000000);self.assertEqual(draft_salary(30000000),30000000)
    def test_ai_retry_more_than_three_candidates_and_reload(self):
        t,p=self.select();agency=t['agency_id']
        with closing(self.db.connect()) as c,c:
            other=c.execute('SELECT id FROM agencies WHERE id!=? LIMIT 1',(agency,)).fetchone()[0]
            c.execute('UPDATE player_settings SET agency_id=?',(other,))
        # Four unsuccessful candidates must not exhaust three draft rounds.
        for attempt in range(4):
            if attempt:
                s=self.api.state();q=next(q for q in s['candidates'] if 17<=q['age']<26 and q['debut_season'] is None)
                self.api.pick(agency,q['id'],expected_pick=1,registration='trainee')
            with patch('idol_manager.market_service.random.Random') as rng:
                rng.return_value.random.return_value=.999
                for _ in range(3):self.assertTrue(self.api.ai_step())
            self.assertEqual(self.api.state()['turn']['pick_number'],1)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM market_draft_rights WHERE agency_id=?",(agency,)),[(4,)])
        from idol_manager.service import GameService
        restored=GameService(self.root,self.path)
        self.assertEqual(restored.annual_draft.state()['turn'],self.api.state()['turn'])
        s=self.api.state();q=next(q for q in s['candidates'] if q['age']<17)
        self.api.pick(agency,q['id'],expected_pick=1)
        self.assertEqual(self.api.state()['turn']['pick_number'],2)
    def test_old_completed_pick_session_can_settle_pending_contract(self):
        t,p=self.select();n=self.api.state()['negotiation']['id']
        # Previous seven-day saves could finish picking before signing.
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE annual_sessions SET status='completed',completed_day=205")
        self.day(206)
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=0
            result=self.service.market.offer(n,30000000,1,request_id='old-pending')
        self.assertTrue(result['accepted'])
        self.assertEqual(self.rows('SELECT status FROM annual_turns WHERE pick_number=1'),[('signed',)])
        self.assertEqual(self.rows('SELECT status,completed_day FROM annual_sessions'),[('completed',205)])
    def test_complete_thirty_signed_turns_on_wednesday(self):
        self.start()
        for _ in range(30):
            s=self.api.state();t=s['turn'];p=next(p for p in s['candidates'] if 17<=p['age']<26 and p['debut_season'] is None)
            self.api.pick(t['agency_id'],p['id'],expected_pick=t['pick_number'],registration='trainee')
            with patch('idol_manager.market_service.random.Random') as rng:
                rng.return_value.random.return_value=0
                self.api.offer(t['agency_id'],30000000,1,expected_pick=t['pick_number'],request_id='turn:'+str(t['pick_number']))
        s=self.api.state();self.assertIsNone(s['turn']);self.assertEqual(s['session']['status'],'completed')
        self.assertEqual(self.rows("SELECT COUNT(*) FROM annual_turns WHERE status='signed'"),[(30,)])
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=205).absolute_day,206)
        self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])

if __name__=='__main__':unittest.main()
