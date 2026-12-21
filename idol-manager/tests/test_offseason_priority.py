"""Seven-day priority renewals; only disposable fixture databases are used."""
import os,unittest,sqlite3,json
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from tests import test_season30 as fixture
from idol_manager.market_service import MarketError,process_market,_new_contract,active_contract
from idol_manager.offseason_policy import targets,pending,issue,finish_ai,active

class PriorityOffseasonTests(unittest.TestCase):
    setUpClass=classmethod(fixture.Season30Tests.setUpClass.__func__)
    rows=fixture.Season30Tests.rows;day=fixture.Season30Tests.day
    prepare=fixture.Season30Tests.prepare
    def setUp(self):
        fixture.Season30Tests.setUp(self);self.market=self.service.market;self.market.seed_factory=lambda:1
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE offseason_policy SET first_season=1')
            c.execute('UPDATE agencies SET funds_krw=4000000000')
        self.prepare()
        self.own=[p for p in self.market.public_people(agency='ador') if p['career_status'] in ('first_team','second_team','pro_pending')]
    def dump(self):
        with closing(self.db.connect()) as c:return list(c.iterdump())
    def resolve(self,except_people=()):
        with closing(self.db.connect()) as c:people=targets(c)
        for p in people:
            if p['person_id'] not in except_people:self.market.decline_renewal(p['agency_id'],p['person_id'])
    def picks(self):
        self.day(204);api=self.service.annual_draft;api.start()
        while api.state()['turn']:
            state=api.state();turn=state['turn'];person=next(p for p in state['candidates'] if p['age']<17)
            api.pick(turn['agency_id'],person['id'],expected_pick=turn['pick_number'],registration='pro')

    def test_monday_exclusive_gate_success_decline_and_wednesday_fa(self):
        a,b=self.own[:2];self.resolve((a['id'],b['id']))
        with self.assertRaisesRegex(ValueError,'우선 재계약'):self.service.calendar.advance_day(expected_absolute_day=203)
        with self.assertRaises(MarketError):self.market.bid('jyp',a['id'],a['market'],1,request_id='poach-monday')
        n=self.market.start_negotiation('ador',a['id'],'renew')
        self.assertTrue(self.market.offer(n,a['market'],1,request_id='retain')['accepted'])
        self.market.decline_renewal('ador',b['id']);before=self.dump()
        self.market.decline_renewal('ador',b['id']);self.assertEqual(before,self.dump())
        self.assertEqual(self.rows('SELECT agency_id FROM roster_memberships WHERE person_id=?',(b['id'],)),[('ador',)])
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=203).absolute_day,204)
        self.service.annual_draft.start();pool=self.service.annual_draft.state()['candidates'];self.assertIn(b['id'],[p['id'] for p in pool])
        self.picks()
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=204).absolute_day,205)
        self.assertEqual(self.rows('SELECT agency_id FROM roster_memberships WHERE person_id=?',(a['id'],)),[('ador',)])
        self.assertEqual(self.rows('SELECT agency_id,career_status FROM roster_memberships WHERE person_id=?',(b['id'],)),[(None,'fa')])
        with closing(self.db.connect()) as c:self.assertEqual(active_contract(c,a['id'])['end_season'],2)
        with self.assertRaisesRegex(MarketError,'월요일'):self.market.start_negotiation('ador',b['id'],'renew')

    def test_three_rejections_finish_monday_and_pro_history_enters_draft(self):
        person=self.own[0];self.resolve((person['id'],));n=self.market.start_negotiation('ador',person['id'],'renew')
        salary=person['market']*9//10
        from idol_manager.market_rules import raised_offer
        with patch('idol_manager.market_service.random.Random') as rng:
            rng.return_value.random.return_value=.999
            for i in range(3):
                self.assertFalse(self.market.offer(n,salary,1,request_id=f'reject:{i}')['accepted']);salary=raised_offer(salary)
        with closing(self.db.connect()) as c:self.assertEqual(issue(c),'')
        self.day(205)
        with self.market.write() as c:process_market(c,205,run_ai=False)
        from idol_manager.annual_draft import pool_ids
        with closing(self.db.connect()) as c:self.assertIn(person['id'],pool_ids(c))

    def test_full_squad_can_pick_but_cannot_sign_professional_until_space_exists(self):
        self.resolve(tuple(p['id'] for p in self.own))
        for person in self.own:
            n=self.market.start_negotiation('ador',person['id'],'renew')
            self.assertTrue(self.market.offer(n,person['market']*11//10,1,request_id='keep-full:'+person['id'])['accepted'])
        self.day(204);api=self.service.annual_draft;api.start()
        # Retained policy calendar still allows a pick while full, but the turn
        # waits for its contract instead of creating thirty pending negotiations.
        while api.state()['turn']['agency_id']!='ador':api.ai_step()
        state=api.state();turn=state['turn'];p=next(p for p in state['candidates'] if p['age']>=17 and p['debut_season'] is None)
        api.pick('ador',p['id'],expected_pick=turn['pick_number'],registration='pro')
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'정원|2군'):api.offer('ador',60000000,1,expected_pick=turn['pick_number'],request_id='full')
        self.assertEqual(before,self.dump());self.assertEqual(api.state()['turn']['pick_number'],turn['pick_number'])

    def test_friday_bid_sunday_settlement_and_next_season_without_force_signing(self):
        self.resolve();self.picks();self.day(205)
        with self.market.write() as c:process_market(c,205,run_ai=False)
        candidate=next(p for p in self.market.public_people(available=True) if p['age']>=17 and p['career_status']=='fa')
        self.day(206)
        self.market.bid('ador',candidate['id'],candidate['market'],1,request_id='thursday')
        self.day(207);annual=candidate['market']*11//10
        auction=self.market.bid('ador',candidate['id'],annual,1,request_id='friday')
        self.assertEqual(self.rows('SELECT deadline FROM market_auctions WHERE id=?',(auction,)),[(209,)])
        self.day(208);before=self.dump()
        with self.assertRaisesRegex(MarketError,'금요일'):self.market.bid('ador',candidate['id'],annual+10000,1,request_id='late')
        self.assertEqual(before,self.dump())
        with self.market.write() as c:process_market(c,208,run_ai=False)
        self.assertEqual(self.rows('SELECT status FROM market_auctions WHERE id=?',(auction,)),[('open',)])
        self.day(209)
        with self.market.write() as c:process_market(c,209,run_ai=False)
        self.assertEqual(self.rows('SELECT winner FROM market_auctions WHERE id=?',(auction,)),[('ador',)])
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=209).absolute_day,210)
        self.assertEqual(self.service.calendar.state().date.season,2)
        with closing(self.db.connect()) as c:
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())

    def test_remaining_contract_excluded_and_ai_finishes_same_three_offer_rules(self):
        self.day(7);person=self.own[0]
        with self.market.write() as c:_new_contract(c,person['id'],'ador',30000000,2,'pro')
        self.day(203)
        with closing(self.db.connect()) as c:self.assertNotIn(person['id'],[p['person_id'] for p in targets(c,'ador')])
        for p in self.market.renewal_people('ador'):self.market.decline_renewal('ador',p['id'])
        with self.market.write() as c:
            finish_ai(c);self.assertEqual(pending(c),[])
            self.assertFalse(c.execute('SELECT negotiation_id FROM market_offers GROUP BY negotiation_id HAVING COUNT(*)>3').fetchall())

    def test_debuted_paid_trainee_contract_is_included_as_current_professional(self):
        self.day(7);person=self.own[0]
        with self.market.write() as c:
            contract=_new_contract(c,person['id'],'ador',30000000,1,'draft_trainee',finite_trainee=True)
            c.execute('INSERT INTO paid_draft_contracts VALUES(?,1,1)',(contract['id'],))
        self.day(203)
        with closing(self.db.connect()) as c:self.assertIn(person['id'],[p['person_id'] for p in targets(c,'ador')])
        n=self.market.start_negotiation('ador',person['id'],'renew')
        self.assertTrue(self.market.offer(n,person['market'],1,request_id='debuted-renew')['accepted'])
        with closing(self.db.connect()) as c:self.assertEqual(active_contract(c,person['id'])['kind'],'pro')

    def test_native_qt_monday_decline_cancel_and_confirmation(self):
        from PySide6.QtWidgets import QApplication,QMessageBox
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        app=QApplication.instance() or QApplication([]);self.assertEqual(app.platformName(),'windows')
        photos=ThumbnailCache(self.root,Path(self.temp.name)/'cache',database=self.db);self.addCleanup(photos.close)
        page=MarketPage(self.service,photos);self.addCleanup(page.close);page.resize(1400,900);page.show();page.tabs.setCurrentIndex(3)
        person=self.own[0]['id'];row=next(i for i in range(page.renew_table.rowCount()) if page.renew_table.item(i,0).data(Qt.ItemDataRole.UserRole)==person)
        page.renew_table.item(row,0).setCheckState(Qt.CheckState.Checked);QTest.qWait(30);self.assertTrue(page.decline_renew_button.isEnabled())
        before=self.dump()
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):QTest.mouseClick(page.decline_renew_button,Qt.MouseButton.LeftButton)
        self.assertEqual(before,self.dump())
        out=Path('reports/offseason_priority_20261201');out.mkdir(parents=True,exist_ok=True);page.grab().save(str(out/'monday_priority.png'))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
            QTest.mouseClick(page.decline_renew_button,Qt.MouseButton.LeftButton)
        self.assertFalse(warning.called)
        self.assertEqual(self.rows("SELECT status FROM market_negotiations WHERE person_id=? AND context='priority-renewal:1'",(person,)),[('abandoned',)])

    def test_readonly_monday_queries_and_intake_are_idempotent(self):
        before=self.dump()
        with closing(self.db.connect()) as c:
            c.execute('PRAGMA query_only=ON');self.assertTrue(active(c));self.assertTrue(issue(c));targets(c)
        self.service.calendar.state();self.assertEqual(before,self.dump())
        count=self.rows('SELECT COUNT(*) FROM annual_entries WHERE intake_season=1')
        self.service.annual_draft.rescan();self.assertEqual(count,[(70,)])
        self.assertEqual(count,self.rows('SELECT COUNT(*) FROM annual_entries WHERE intake_season=1'))

    def test_existing_fa_can_be_redrafted_as_pro_without_rewriting_identity(self):
        self.resolve();self.day(204);api=self.service.annual_draft;api.start();state=api.state();turn=state['turn']
        person=next(p for p in state['candidates'] if p['career_status']=='fa' and p['debut_season'] is not None)
        identity=person['id'];before=self.dump()
        with self.assertRaisesRegex(ValueError,'프로 경력자'):api.pick(turn['agency_id'],identity,expected_pick=turn['pick_number'],registration='trainee')
        self.assertEqual(before,self.dump())
        protected=self.rows('SELECT * FROM people WHERE id=?',(identity,)),self.rows('SELECT * FROM abilities WHERE person_id=? ORDER BY skill',(identity,))
        oldroot=self.rows('SELECT t.root_id FROM market_terms t JOIN finance_contracts x ON x.id=t.contract_id WHERE x.person_id=? ORDER BY x.start_day DESC LIMIT 1',(identity,))[0][0]
        api.pick(turn['agency_id'],identity,expected_pick=turn['pick_number'],registration='pro')
        n=self.rows('SELECT negotiation_id FROM annual_turns WHERE pick_number=? AND season=1',(turn['pick_number'],))[0][0]
        self.assertTrue(self.market.offer(n,person['market']*11//10,1,request_id='tuesday-fa-sign')['accepted'])
        self.day(205);self.assertEqual(api.state()['turns'][turn['pick_number']-1]['status'],'signed')
        self.assertEqual(self.rows('SELECT agency_id FROM roster_memberships WHERE person_id=?',(identity,)),[(turn['agency_id'],)])
        self.assertEqual(protected,(self.rows('SELECT * FROM people WHERE id=?',(identity,)),self.rows('SELECT * FROM abilities WHERE person_id=? ORDER BY skill',(identity,))))
        with closing(self.db.connect()) as c:
            contract=active_contract(c,identity);self.assertNotEqual(contract['root_id'],oldroot)
            self.assertEqual(c.execute('SELECT source FROM market_terms WHERE contract_id=?',(contract['id'],)).fetchone()[0],'signed')

    def test_started_draft_refresh_adds_missing_fa_without_repeating_intake_or_picks(self):
        self.resolve();self.day(204);api=self.service.annual_draft;api.start()
        identity=next(p['id'] for p in api.state()['candidates'] if p['career_status']=='fa' and p['debut_season'] is not None)
        with closing(self.db.connect()) as c,c:c.execute('DELETE FROM annual_pool WHERE season=1 AND person_id=?',(identity,))
        turns=self.rows('SELECT * FROM annual_turns ORDER BY pick_number');entries=self.rows('SELECT * FROM annual_entries ORDER BY person_id')
        self.assertNotIn(identity,[p['id'] for p in api.state()['candidates']])
        api.rescan();api.rescan()
        self.assertIn(identity,[p['id'] for p in api.state()['candidates']])
        self.assertEqual(turns,self.rows('SELECT * FROM annual_turns ORDER BY pick_number'))
        self.assertEqual(entries,self.rows('SELECT * FROM annual_entries ORDER BY person_id'))

    def test_db34_midweek_defers_policy_and_preserves_existing_rows(self):
        from idol_manager.database import Database
        self.day(204)
        from tests.migration_fixtures import historical_copy
        historical_copy(self.path,self.path,34)
        protected={t:self.rows('SELECT * FROM '+t) for t in ('game_clock','people','abilities','finance_contracts','annual_intakes','annual_entries','market_history')}
        upgraded=Database(self.path)
        self.assertEqual(self.rows('SELECT first_season FROM offseason_policy'),[(2,)])
        from tests.migration_fixtures import assert_preserved
        assert_preserved(self,upgraded.last_backup_path,upgraded,tables=protected.keys())
        before=self.dump();Database(self.path);self.assertEqual(before,self.dump())

    def test_db34_monday_enables_priority_without_rewinding_and_future_guard(self):
        from idol_manager.database import Database
        import hashlib
        from tests.migration_fixtures import historical_copy
        historical_copy(self.path,self.path,34)
        Database(self.path);self.assertEqual(self.rows('SELECT first_season FROM offseason_policy'),[(1,)])
        self.assertEqual(self.rows('SELECT absolute_day FROM game_clock'),[(203,)])
        from idol_manager.migrations import SCHEMA_VERSION
        with closing(self.db.connect()) as c,c:c.execute(f'PRAGMA user_version={SCHEMA_VERSION+1}')
        before=hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(RuntimeError):Database(self.path)
        self.assertEqual(before,hashlib.sha256(self.path.read_bytes()).hexdigest())

if __name__=='__main__':unittest.main()
