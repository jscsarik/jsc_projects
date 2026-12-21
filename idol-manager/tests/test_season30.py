"""210-day worlds and additive DB31 compatibility, always disposable databases."""
from contextlib import closing
from pathlib import Path
import json,sqlite3,unittest,random,hashlib
from tests import test_season32 as fixture
from idol_manager.game_clock import GameDate,SeasonCalendar,regular_day,contract_expiry
from idol_manager.database import Database
from idol_manager.service import GameService
from idol_manager.market_service import MarketError,process_market,release_penalty
from idol_manager.annual_recruitment import intake

class Season30Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.Season32Tests.setUpClass.__func__(cls)
        with closing(sqlite3.connect(cls.template)) as c,c:
            c.execute("UPDATE season_calendar SET legacy_seasons=0,policy='new_world_210' WHERE id=1")
            c.execute('UPDATE finance_contracts SET end_day=(SELECT (t.end_season-1)*210+208 FROM market_terms t WHERE t.contract_id=finance_contracts.id) WHERE id IN (SELECT contract_id FROM market_terms WHERE end_season IS NOT NULL)')
    def setUp(self):
        fixture.Season32Tests.setUp(self)
        # Legacy seven-day saves retain their in-flight schedule. New priority
        # worlds are covered separately in test_offseason_priority.
        with closing(self.db.connect()) as c,c:c.execute('UPDATE offseason_policy SET first_season=1000000,schedule_first_season=1000000')
    rows=fixture.Season32Tests.rows
    day=fixture.Season32Tests.day

    def prepare(self):
        self.day(203);self.service.annual_draft.rescan()
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE scheduled_matches SET status='completed'");c.execute("UPDATE special_events SET status='completed'")
            ranks=[a.id for a in self.service.agencies()]
            c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json) VALUES(1,'completed','{}','[]',?)",(json.dumps(ranks),))

    def complete_picks(self):
        self.day(204);api=self.service.annual_draft;api.start()
        while api.state()['turn']:
            state=api.state();turn=state['turn'];p=next(p for p in state['candidates'] if p['age']<17)
            api.pick(turn['agency_id'],p['id'],expected_pick=turn['pick_number'])

    def test_210_day_boundaries_and_regular_dates(self):
        self.assertEqual(GameDate(209).season,1);self.assertEqual(GameDate(210).season,2)
        self.assertEqual(GameDate(630).season,4);self.assertEqual(GameDate(210).day_in_season,0)
        self.assertEqual(regular_day(2,1),217);self.assertEqual(regular_day(2,13),308)
        self.assertEqual(sum(GameDate(i).is_offseason for i in range(210)),7)
        self.assertEqual(sum(GameDate(i).is_regular for i in range(210)),168)
        self.assertEqual(sum(GameDate(i).is_postseason for i in range(210)),21)

    def test_mixed_calendar_preserves_legacy_years(self):
        cal=SeasonCalendar(3)
        self.assertEqual(GameDate(671,cal).season,3);self.assertFalse(GameDate(671,cal).compressed)
        self.assertEqual(GameDate(671,cal).after().season,4);self.assertTrue(GameDate(672,cal).compressed)
        self.assertEqual(GameDate(881,cal).season,4);self.assertEqual(GameDate(882,cal).season,5)

    def test_new_world_200_and_reload_without_reroll(self):
        before=self.rows('SELECT p.id,p.name,a.config_json FROM people p JOIN person_appearances a ON a.person_id=p.id ORDER BY p.id')
        from idol_manager.migrations import SCHEMA_VERSION
        self.assertEqual(len(before),200);self.assertEqual(self.rows('PRAGMA user_version'),[(SCHEMA_VERSION,)])
        restored=GameService(self.root,self.path)
        with closing(restored.database.connect()) as c:self.assertEqual(before,[tuple(r) for r in c.execute('SELECT p.id,p.name,a.config_json FROM people p JOIN person_appearances a ON a.person_id=p.id ORDER BY p.id')])

    def test_monday_intake_once_and_tuesday_gate(self):
        self.prepare();before=self.rows('SELECT * FROM annual_entries ORDER BY person_id')
        self.service.annual_draft.rescan();self.assertEqual(before,self.rows('SELECT * FROM annual_entries ORDER BY person_id'))
        self.assertEqual(self.rows('SELECT COUNT(*),SUM(initial_age BETWEEN 14 AND 16),SUM(initial_age>=17) FROM annual_entries'),[(70,30,40)])
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=203).absolute_day,204)
        with self.assertRaisesRegex(ValueError,'30명 지명'):self.service.calendar.advance_day(expected_absolute_day=204)

    def test_30_picks_finish_contracts_before_advancing(self):
        self.prepare();self.complete_picks();state=self.service.annual_draft.state()
        self.assertEqual(state['session']['status'],'completed');self.assertIsNone(state['turn'])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM annual_turns WHERE status='signed'"),[(30,)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM market_negotiations WHERE purpose='draft' AND status='open'"),[(0,)])
        self.assertEqual(self.rows('SELECT completed_day FROM annual_sessions WHERE season=1'),[(204,)])
        self.assertEqual(self.service.calendar.advance_day(expected_absolute_day=204).absolute_day,205)

    def test_fa_two_day_wait_and_last_day_no_forced_signature(self):
        self.prepare();self.complete_picks();self.day(205)
        self.service.market.seed_factory=lambda:1
        # Free one genuine professional slot; keep the existing 1/3 release API.
        own=self.service.market.public_people(agency='ador');target=next(p for p in own if p['career_status']=='second_team')
        self.service.market.release('ador',target['id'],'immediate',request_id='test-slot')
        free=next(p for p in self.service.market.public_people(available=True) if p['age']>=17 and p['id']!=target['id'])
        auction=self.service.market.bid('ador',free['id'],free['market'],1,request_id='wed-bid')
        self.assertEqual(self.rows('SELECT deadline FROM market_auctions WHERE id=?',(auction,)),[(207,)])
        self.day(206)
        with closing(self.db.connect()) as c,c:process_market(c,206,run_ai=False)
        self.assertEqual(self.rows('SELECT status FROM market_auctions WHERE id=?',(auction,)),[('open',)])
        self.day(207)
        with closing(self.db.connect()) as c,c:process_market(c,207,run_ai=False)
        self.assertEqual(self.rows('SELECT winner FROM market_auctions WHERE id=?',(auction,)),[('ador',)])
        # A Sunday bid must not be turned into a one-day automatic contract.
        self.day(209);second=next(p for p in self.service.market.public_people(available=True) if p['age']>=17)
        self.service.market.release('ador',free['id'],'immediate',request_id='test-slot-again')
        late=self.service.market.bid('ador',second['id'],second['market'],1,request_id='sun-bid')
        self.day(210)
        with closing(self.db.connect()) as c,c:process_market(c,210,run_ai=False)
        row=self.rows('SELECT winner,result_json FROM market_auctions WHERE id=?',(late,))[0]
        self.assertIsNone(row[0]);self.assertEqual(json.loads(row[1])['reason'],'market_closed_before_two_quiet_days')
        self.assertEqual(self.rows('SELECT agency_id FROM roster_memberships WHERE person_id=?',(second['id'],)),[(None,)])

    def test_trainee_termination_and_debut_window(self):
        self.prepare();self.complete_picks();self.day(205)
        person=self.rows("SELECT person_id FROM annual_turns WHERE agency_id='ador' AND status='signed' LIMIT 1")[0][0]
        with self.assertRaises(MarketError):self.service.market.start_negotiation('ador',person,'debut')
        quote=self.service.market.trainee_termination_quote('ador',[person]);self.assertEqual(quote['total'],10000000)
        self.service.market.terminate_trainees('ador',[person],request_id='terminate')
        self.assertEqual(quote['cash']-self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")[0][0],10000000)

    def test_legacy_migration_keeps_clock_ids_records_and_future_terms(self):
        from idol_manager.finals_schema import leader_guards
        from idol_manager.squad_calendar import install_vacancy_guard
        for absolute in (50,190,203,210,223,3*224+216):
            target=Path(self.temp.name)/f'legacy-{absolute}.sqlite3'
            with closing(self.db.connect()) as src,closing(sqlite3.connect(target)) as dst:src.backup(dst)
            with closing(sqlite3.connect(target)) as c,c:
                leader_guards(c);install_vacancy_guard(c)
                for table in ('offseason_policy','season_break_condition_resets','championship_rings','championship_ring_awards','postseason_policy'):c.execute('DROP TABLE '+table)
                c.execute('DROP TABLE calendar31_archive');c.execute('DROP TABLE season_calendar');c.execute('PRAGMA user_version=30')
                c.execute('UPDATE game_clock SET absolute_day=?',(absolute,))
                c.execute('UPDATE finance_contracts SET end_day=210 WHERE end_day=208')
                before={t:c.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in ('people','abilities','roster_memberships','market_terms','finance_ledger','match_results','game_clock','person_appearances')}
            from tests.migration_fixtures import historical_copy
            historical_copy(target,target,30)
            restored=Database(target);day=restored.date_at(absolute)
            self.assertEqual((day.season,day.day_in_season),(absolute//224+1,absolute%224))
            self.assertFalse(day.compressed);boundary=(absolute//224+1)*224
            self.assertTrue(restored.date_at(boundary).compressed)
            with closing(restored.connect()) as c:
                for table,rows in before.items():self.assertEqual(rows,[tuple(r) for r in c.execute('SELECT * FROM '+table+' ORDER BY 1')],table)
                self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())

    def test_debuted_draft_trainee_renews_as_professional_after_expiry(self):
        self.prepare();self.day(204);api=self.service.annual_draft;api.start();person=None
        self.service.market.seed_factory=lambda:1
        while api.state()['turn']:
            state=api.state();turn=state['turn'];adult=turn['agency_id']=='ador' and person is None
            candidate=next(p for p in state['candidates'] if 17<=p['age']<26) if adult else next(p for p in state['candidates'] if p['age']<17)
            api.pick(turn['agency_id'],candidate['id'],expected_pick=turn['pick_number'],registration='trainee')
            if adult:
                person=candidate['id'];self.assertTrue(api.offer('ador',30000000,2,expected_pick=turn['pick_number'],request_id='paid-trainee')['accepted'])
        self.day(205)
        with self.assertRaises(MarketError):self.service.market.promote_contracted_trainee('ador',person)
        release=next(p for p in self.service.market.public_people(agency='ador') if p['career_status']=='second_team')
        self.service.market.release('ador',release['id'],'immediate',request_id='debut-slot')
        self.day(420)
        self.service.market.promote_contracted_trainee('ador',person)
        self.day(625)
        renewal=self.service.market.start_negotiation('ador',person,'renew')
        self.service.market.offer(renewal,70000000,1,request_id='returning-professional')
        self.assertEqual(self.rows('SELECT career_status FROM roster_memberships WHERE person_id=?',(person,)),[('second_team',)])

    def test_future_contract_deadline_archived_without_changing_season_term(self):
        from idol_manager.finals_schema import leader_guards
        from idol_manager.squad_calendar import install_vacancy_guard
        with closing(self.db.connect()) as c,c:
            identity=c.execute('SELECT contract_id FROM market_terms LIMIT 1').fetchone()[0]
            c.execute('UPDATE market_terms SET end_season=3 WHERE contract_id=?',(identity,))
            c.execute('UPDATE finance_contracts SET end_day=658 WHERE id=?',(identity,))
            c.execute('UPDATE game_clock SET absolute_day=50');leader_guards(c);install_vacancy_guard(c)
            for table in ('offseason_policy','season_break_condition_resets','championship_rings','championship_ring_awards','postseason_policy'):c.execute('DROP TABLE '+table)
            c.execute('DROP TABLE calendar31_archive');c.execute('DROP TABLE season_calendar');c.execute('PRAGMA user_version=30')
        from tests.migration_fixtures import historical_copy
        historical_copy(self.path,self.path,30)
        migrated=Database(self.path)
        with closing(migrated.connect()) as c:
            self.assertEqual(c.execute('SELECT end_day FROM finance_contracts WHERE id=?',(identity,)).fetchone()[0],contract_expiry(c,3))
            self.assertEqual(c.execute('SELECT end_season FROM market_terms WHERE contract_id=?',(identity,)).fetchone()[0],3)
            archive=json.loads(c.execute('SELECT details_json FROM calendar31_archive').fetchone()[0])
            self.assertEqual(archive['future_contract_deadlines'][0]['old_end_day'],658)

    def test_future_database_is_rejected_without_mutation(self):
        from idol_manager.migrations import SCHEMA_VERSION
        with closing(self.db.connect()) as c,c:c.execute(f'PRAGMA user_version={SCHEMA_VERSION+1}')
        before=hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(RuntimeError,'최신'):Database(self.path)
        self.assertEqual(before,hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_five_day_bidding_priority_extension_and_boundary_settlement(self):
        self.prepare();self.complete_picks();self.day(205)
        a,b=[x.id for x in self.service.agencies()][:2]
        target=next(p for p in self.service.market.public_people(agency=a) if p['career_status']=='second_team')
        other=next(p for p in self.service.market.public_people(agency=b) if p['career_status']=='second_team')
        self.service.market.release(a,target['id'],'immediate',request_id='free-a');self.service.market.release(b,other['id'],'immediate',request_id='free-b')
        salary=target['market'];auction=self.service.market.bid(a,target['id'],salary,1,request_id='first')
        self.service.market.bid(b,target['id'],salary+10000,1,request_id='higher');self.service.market.bid(a,target['id'],salary+10000,1,request_id='former-equal')
        self.day(206)
        with closing(self.db.connect()) as c,c:process_market(c,206,run_ai=False)
        self.assertEqual(self.rows('SELECT winner FROM market_auctions WHERE id=?',(auction,)),[(None,)])
        self.day(207)
        with closing(self.db.connect()) as c,c:process_market(c,207,run_ai=False)
        self.assertEqual(self.rows('SELECT winner FROM market_auctions WHERE id=?',(auction,)),[(a,)])
        self.day(208)
        with closing(self.db.connect()) as c,c:process_market(c,208,run_ai=False)
        one=next(p for p in self.service.market.public_people(available=True) if p['age']>=17 and p['id']!=other['id'])
        saturday=self.service.market.bid(a,one['id'],one['market'],1,request_id='saturday')
        extended=self.service.market.bid(b,other['id'],other['market'],1,request_id='sat-extended')
        self.day(209);self.service.market.bid(a,other['id'],other['market']+10000,1,request_id='sun-response')
        self.day(210)
        with closing(self.db.connect()) as c,c:process_market(c,210,run_ai=False)
        self.assertEqual(self.rows('SELECT winner FROM market_auctions WHERE id=?',(saturday,)),[(a,)])
        self.assertEqual(self.rows('SELECT start_season FROM market_terms t JOIN finance_contracts x ON x.id=t.contract_id WHERE x.person_id=? ORDER BY x.start_day DESC LIMIT 1',(one['id'],)),[(2,)])
        self.assertIsNone(self.rows('SELECT winner FROM market_auctions WHERE id=?',(extended,))[0][0])
        # The boundary winner's first four regular weeks pay the same annual/6
        # basic salary, once, with the cash ledger matching actual agency funds.
        from idol_manager.development_service import capture_day
        from idol_manager.finance_service import settle_week
        with closing(self.db.connect()) as c,c:
            for day in range(217,245):capture_day(c,day)
            settle_week(c,244);settle_week(c,244)
            row=c.execute('SELECT base_krw,due_krw,paid_krw FROM finance_payroll WHERE person_id=? AND season=2',(one['id'],)).fetchall()
            from idol_manager.finance_service import salary_parts
            self.assertEqual(len(row),1)
            base,bonus,reduction,due=salary_parts(one['market'],1,0,4)
            self.assertEqual(tuple(row[0]),(base,due,due))
            cash=c.execute('SELECT funds_krw FROM agencies WHERE id=?',(a,)).fetchone()[0]
            ledger=c.execute('SELECT COALESCE(SUM(cash_delta),0) FROM finance_ledger WHERE agency_id=?',(a,)).fetchone()[0]
            self.assertEqual(cash,1000000000+ledger)

    def test_ai_uses_existing_bidding_during_management_window(self):
        self.prepare();self.complete_picks();self.day(205)
        ai=next(a.id for a in self.service.agencies() if a.id!='ador')
        person=next(p for p in self.service.market.public_people(agency=ai) if p['career_status']=='second_team')
        self.service.market.release(ai,person['id'],'immediate',request_id='ai-slot')
        with closing(self.db.connect()) as c,c:process_market(c,205,run_ai=True)
        self.assertGreater(self.rows('SELECT COUNT(*) FROM market_bids WHERE agency_id=?',(ai,))[0][0],0)

if __name__=='__main__':unittest.main()
