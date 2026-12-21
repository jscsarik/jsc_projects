from contextlib import closing
import json,sqlite3,unittest
from unittest.mock import patch
from idol_manager.ai_finance import available_budget,budget_details,affordable,salary_reserve
from idol_manager.game_clock import regular_day_for,calendar_for
from idol_manager.recruitment_philosophy import identity
from idol_manager.ai_development import rank_camp,camp_candidates
from idol_manager.training_policy import choose
from idol_manager.recruitment_policy import rank_recruits
from tests import test_finance as fixture
from tests.test_weekly_recruitment_ai import recruit

class BalancePolicyTests(unittest.TestCase):
    def test_specialty_changes_focus_without_new_assignment(self):
        p=dict(id='p',age=20,career_status='second_team',skills=[60]*8)
        self.assertEqual(choose([p],150000,identity=dict(philosophy='specialist',field='visual')),{'p':'appearance'})
        self.assertEqual(choose([p],150000,identity=dict(philosophy='specialist',field='broadcast')),{'p':'entertainment'})
    def test_camp_does_not_always_choose_youngest_and_avoids_repeated_zero_growth(self):
        young=dict(id='young',age=15,skills=[60]*8,observed_growth=0,camp_gains=[0,0])
        growing=dict(id='growing',age=20,skills=[60]*8,observed_growth=12,camp_gains=[])
        for kind in ('balanced','specialist','development'):
            result=rank_camp([young,growing],[],dict(philosophy=kind,field='music'))
            self.assertEqual(result[0]['id'],'growing')
        young['camp_gains']=[]
        self.assertEqual(rank_camp([young,growing],[],dict(philosophy='balanced',field=None))[0]['id'],'growing')
    def test_camp_and_fa_use_existing_specialty_but_keep_quality_and_coverage(self):
        music=dict(id='music',age=20,skills=[90,90,90,40,40,40,40,40])
        visual=dict(id='visual',age=20,skills=[40,40,40,40,90,90,40,40])
        # Same averages remove quality as a confounder for the FA comparison.
        a=recruit('music',[80,80,80,40,40,40,40,40]);b=recruit('visual',[40,40,40,40,100,100,40,40])
        self.assertEqual(rank_recruits([a,b],[],dict(philosophy='specialist',field='music'))[0]['id'],'music')
        self.assertEqual(rank_recruits([a,b],[],dict(philosophy='specialist',field='visual'))[0]['id'],'visual')
        self.assertEqual(rank_camp([music,visual],[],dict(philosophy='specialist',field='visual'))[0]['id'],'visual')

class SharedBudgetTests(unittest.TestCase):
    setUpClass=classmethod(fixture.FinanceTests.setUpClass.__func__)
    dump=fixture.FinanceTests.dump
    rows=fixture.FinanceTests.rows
    def setUp(self):
        fixture.FinanceTests.setUp(self)
        with closing(self.db.connect()) as c,c:c.execute('UPDATE game_clock SET absolute_day=?',(regular_day_for(c,1,1,1),))
    def test_budget_is_shared_readonly_and_never_reads_private_abilities(self):
        before=self.dump()
        from idol_manager.ai_training import available_budget as focus_budget
        with closing(self.db.connect()) as c:
            c.set_authorizer(lambda action,table,col,*_:sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and (table=='abilities' or col in ('potential','archetype')) else sqlite3.SQLITE_OK)
            d=budget_details(c,'jyp');self.assertGreater(d['payroll'],0);self.assertGreater(d['operating'],0)
            self.assertEqual(d['available'],focus_budget(c,'jyp',self.db.date_at(regular_day_for(c,1,1,1)),'balanced'))
            self.assertEqual(d['available'],self.finance.budget('jyp'))
            self.assertLessEqual(available_budget(c,'jyp',style='stable'),available_budget(c,'jyp',style='aggressive'))
        self.assertEqual(before,self.dump())
    def test_maintenance_reserves_current_season_week16_not_next_year(self):
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE game_clock SET absolute_day=?',(calendar_for(c).maintenance_start(1),))
            d=budget_details(c,'jyp');self.assertEqual((d['pay_season'],d['pay_week']),(1,16))
    def test_other_auction_promises_are_reserved_and_own_raise_is_not_double_counted(self):
        person=self.rows("SELECT person_id FROM roster_memberships WHERE career_status='unassigned' LIMIT 1")[0][0]
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE idols SET age=20,status='candidate' WHERE person_id=?",(person,))
            c.execute("UPDATE roster_memberships SET career_status='fa' WHERE person_id=?",(person,))
            c.execute('UPDATE game_clock SET absolute_day=?',(calendar_for(c).start(1)+206,))
            # Insert an open auction with exact required column names, rather than changing global bidding rules.
            c.execute("INSERT INTO market_auctions(id,game_id,person_id,season,deadline,market_close,status) VALUES ('budget-auction',1,?,1,208,209,'open')",(person,))
            c.execute("INSERT INTO market_bids VALUES ('budget-bid','budget-auction','jyp',60000000,1,206)")
            full=budget_details(c,'jyp');excluded=budget_details(c,'jyp',exclude_auction='budget-auction')
            self.assertEqual(full['promises']-excluded['promises'],salary_reserve(60000000))
            self.assertEqual(excluded['available']-full['available'],salary_reserve(60000000))
    def test_release_installments_remain_commitments_not_debt_but_reserve_cash(self):
        person=self.rows("SELECT person_id FROM roster_memberships WHERE agency_id='jyp' LIMIT 1")[0][0]
        with closing(self.db.connect()) as c,c:
            before=budget_details(c,'jyp')
            c.execute("INSERT INTO market_release_plans VALUES ('budget-release',1,?,'jyp',0,12670000,'installments',NULL,14,0)",(person,))
            after=budget_details(c,'jyp')
            self.assertEqual(after['debt'],0);self.assertEqual(after['installments'],3*1270000)
            self.assertEqual(before['available']-after['available'],after['installments'])
    def test_no_money_no_optional_spending_and_debt_blocks_even_small_spending(self):
        with closing(self.db.connect()) as c,c:
            needed=budget_details(c,'jyp')['cash']-available_budget(c,'jyp')
            c.execute("UPDATE agencies SET funds_krw=? WHERE id='jyp'",(needed+1000000,))
            self.assertEqual(available_budget(c,'jyp'),1000000);self.assertFalse(affordable(c,'jyp',fee=2000000));self.assertTrue(affordable(c,'jyp',fee=1000000))
            with patch('idol_manager.ai_finance.debt',return_value=1):self.assertEqual(available_budget(c,'jyp'),0)
    def test_midseason_application_reserves_compensation_and_salary_once(self):
        with closing(self.db.connect()) as c,c:
            p=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='cube' AND career_status='second_team' LIMIT 1").fetchone()[0]
            contract=c.execute('SELECT id FROM finance_contracts WHERE person_id=?',(p,)).fetchone()[0]
            c.execute('UPDATE game_clock SET absolute_day=?',(calendar_for(c).maintenance_start(1),))
            start=calendar_for(c).maintenance_start(1)
            c.execute('INSERT INTO midseason_windows VALUES(1,?,?,0,1)',(start-1,start))
            c.execute("INSERT INTO midseason_players VALUES(1,?,'cube',?,24,0,60000000,'',0)",(p,contract))
            before=available_budget(c,'jyp')
            c.execute("INSERT INTO midseason_applications VALUES(1,?,'jyp',1)",(p,))
            reserved=salary_reserve(60000000)+20000000
            self.assertEqual(before-available_budget(c,'jyp'),reserved)
            self.assertEqual(available_budget(c,'jyp',exclude_midseason=p),before)
            c.execute("INSERT INTO midseason_auctions(season,person_id,winner,annual,duration,status) VALUES(1,?,'jyp',80000000,1,'decided')",(p,))
            self.assertEqual(before-available_budget(c,'jyp'),salary_reserve(80000000)+20000000)
            c.execute("UPDATE midseason_auctions SET status='transferred'")
            self.assertEqual(available_budget(c,'jyp'),before)
    def test_accepted_trade_cash_and_extra_salary_are_reserved_without_double_counting(self):
        with closing(self.db.connect()) as c,c:
            own=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='jyp' AND career_status='second_team' LIMIT 1").fetchone()[0]
            incoming=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='cube' AND career_status='second_team' LIMIT 1").fetchone()[0]
            trainee=c.execute("SELECT person_id FROM roster_memberships WHERE career_status='unassigned' LIMIT 1").fetchone()[0]
            c.execute('UPDATE idols SET age=16 WHERE person_id=?',(trainee,))
            c.execute("UPDATE roster_memberships SET career_status='trainee',agency_id='cube' WHERE person_id=?",(trainee,))
            from idol_manager.market_service import _new_contract
            contract=_new_contract(c,trainee,'cube',30000000,1,'draft_trainee')
            c.execute('INSERT INTO paid_draft_contracts VALUES (?,1,0)',(contract['id'],))
            # No transfer is executed by a budget query.
            terms=dict(pro_a=own,pro_b=incoming,cash=5000000,trainees_a=[],trainees_b=[trainee])
            before=available_budget(c,'jyp')
            c.execute("INSERT INTO market_trades VALUES('reserve-trade',1,'jyp','cube','accepted_pending',1,'jyp',0,NULL,NULL)")
            c.execute("INSERT INTO market_trade_versions VALUES('reserve-trade',1,'jyp',0,?,NULL)",(json.dumps(terms),))
            self.assertEqual(before-available_budget(c,'jyp'),5000000+salary_reserve(30000000))
            self.assertEqual(available_budget(c,'jyp',exclude_trade='reserve-trade'),before)
            details=budget_details(c,'jyp');self.assertEqual(details['trade_cash'],5000000)
    def test_actual_camp_history_changes_selection_without_reading_pa(self):
        from tests.test_trainee_camp import TraineeCampTests
        from idol_manager.trainee_camp import run
        from idol_manager.game_clock import season_start
        ids=TraineeCampTests.add_trainees(self,'jyp',6)
        p=ids[0]
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE abilities SET value=potential WHERE person_id=?',(p,))
            for season in (1,2):
                c.execute('UPDATE game_clock SET absolute_day=?',(season_start(c,season)+calendar_for(c).maintenance_start(season),))
                run(c,'jyp',[p])
            c.set_authorizer(lambda a,t,col,*_:sqlite3.SQLITE_DENY if a==sqlite3.SQLITE_READ and col in ('potential','archetype') else sqlite3.SQLITE_OK)
            ranked=camp_candidates(c,'jyp');self.assertEqual(ranked[-1]['id'],p);self.assertEqual(ranked[-1]['camp_gains'],[0,0])
            c.set_authorizer(None)
    def test_saved_philosophies_and_pa_are_not_modified_by_camp_selection(self):
        from tests.test_trainee_camp import TraineeCampTests
        count=self.rows("SELECT COUNT(*) FROM roster_memberships WHERE agency_id='jyp' AND career_status='trainee'")[0][0]
        TraineeCampTests.add_trainees(self,'jyp',6)
        with closing(self.db.connect()) as c,c:c.execute('UPDATE game_clock SET absolute_day=?',(calendar_for(c).maintenance_start(1),))
        before=self.dump()
        with closing(self.db.connect()) as c:
            old=identity(c,'jyp')
            c.set_authorizer(lambda action,table,col,*_:sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and col in ('potential','archetype','special_prospect') else sqlite3.SQLITE_OK)
            ranked=camp_candidates(c,'jyp');self.assertEqual(len(ranked),count+6);self.assertEqual(identity(c,'jyp'),old)
        self.assertEqual(before,self.dump())

if __name__=='__main__':unittest.main()
