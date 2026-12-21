import json,sqlite3,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from tests import test_preparation2 as fixture
from idol_manager.market_service import MarketError,_new_contract,_move,active_contract
from idol_manager.trainee_roster import check_recruit,status,issue,resolve_ai,make_draft_room


class TraineeRosterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):fixture.PreparationTests.setUpClass.__func__(cls)
    def setUp(self):
        fixture.PreparationTests.setUp(self)
        with closing(self.db.connect()) as c,c:c.execute('UPDATE agencies SET funds_krw=5000000000')
    def day(self,n):fixture.PreparationTests.day(self,n)
    def dump(self):return fixture.PreparationTests.dump(self)
    def sign(self,age=20,agency='ador'):
        with self.api.write() as c:
            p=c.execute("SELECT person_id FROM roster_memberships r WHERE career_status='unassigned' AND agency_id IS NULL AND NOT EXISTS(SELECT 1 FROM finance_contracts x WHERE x.person_id=r.person_id) ORDER BY person_id LIMIT 1").fetchone()[0]
            c.execute('UPDATE idols SET age=? WHERE person_id=?',(age,p))
            contract=_new_contract(c,p,agency,0,1,'free_trainee')
            _move(c,p,agency,'trainee','trainee',contract)
            return p
    def fill(self,agency='ador',number=16):
        with closing(self.db.connect()) as c:existing=status(c,agency)['adult_count']
        return [self.sign(agency=agency) for _ in range(max(0,number-existing))]
    def test_sixteen_allowed_seventeenth_rejected_and_rollback(self):
        self.fill();before=self.dump()
        with self.assertRaisesRegex(MarketError,'16명'):self.sign()
        self.assertEqual(before,self.dump())
        with closing(self.db.connect()) as c:self.assertEqual(status(c,'ador')['count'],16)
    def test_database_trigger_and_age26_reject_direct_registration(self):
        self.fill();before=self.dump()
        with closing(self.db.connect()) as c:
            p=c.execute("SELECT r.person_id FROM roster_memberships r JOIN idols i ON i.person_id=r.person_id WHERE r.career_status='unassigned' AND r.agency_id IS NULL AND i.age BETWEEN 17 AND 25 LIMIT 1").fetchone()[0]
            with self.assertRaisesRegex(sqlite3.IntegrityError,'16명'):c.execute("UPDATE roster_memberships SET agency_id='ador',career_status='trainee' WHERE person_id=?",(p,))
        self.assertEqual(before,self.dump())
        with self.assertRaisesRegex(MarketError,'26세'):self.sign(26,'cube')
    def test_twentyfive_allowed_twenty_six_requires_resolution(self):
        p=self.sign(25);self.day(98)
        with closing(self.db.connect()) as c,c:
            self.assertEqual(status(c,'ador')['overage'],[])
            c.execute('UPDATE idols SET age=26 WHERE person_id=?',(p,))
            self.assertIn('26세',issue(c))
        before=self.dump()
        with self.assertRaisesRegex(ValueError,'26세'):self.svc.calendar.advance_day(expected_absolute_day=98)
        self.assertEqual(before,self.dump())
        # Same-season debut waiting still applies; termination is the valid option.
        with self.assertRaisesRegex(MarketError,'시즌 2부터'):self.api.start_negotiation('ador',p,'debut')
        cash_before=self.api.trainee_termination_quote('ador',(p,))['cash']
        self.api.terminate_trainees('ador',(p,),request_id='age26')
        self.api.terminate_trainees('ador',(p,),request_id='age26')
        with closing(self.db.connect()) as c:
            self.assertEqual(c.execute("SELECT funds_krw FROM agencies WHERE id='ador'").fetchone()[0],cash_before-10000000)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(p,)).fetchone()[0],26)
            self.assertEqual(c.execute('SELECT career_status FROM roster_memberships WHERE person_id=?',(p,)).fetchone()[0],'unassigned')
            self.assertFalse(issue(c))
    def test_existing_world_current_season_unchanged_next_season_gated(self):
        # A migrated saved world has this persisted opt-in season.
        with closing(self.db.connect()) as c,c:c.execute('UPDATE trainee_roster_policy SET first_season=2')
        self.fill(number=17);p=self.sign(30)
        before=self.dump();self.assertFalse(self.api.trainee_roster_status('ador')['active'])
        with closing(self.db.connect()) as c:self.assertFalse(issue(c))
        self.assertEqual(before,self.dump());self.day(210)
        s=self.api.trainee_roster_status('ador')
        self.assertTrue(s['active']);self.assertEqual(s['excess'],2);self.assertEqual(s['overage'][0]['person_id'],p)
        self.api.terminate_trainees('ador',(p,),request_id='legacy-older')
        with closing(self.db.connect()) as c:self.assertIn('정원 초과 1명',issue(c))
    def test_birthday26_is_gated_on_entry_and_only_once(self):
        p=self.sign(25)
        from idol_manager.development_service import apply_monday
        self.day(210)
        with closing(self.db.connect()) as c,c:
            apply_monday(c,210);apply_monday(c,210)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(p,)).fetchone()[0],26)
            self.assertIn('26세',issue(c))
        before=self.dump()
        with self.assertRaisesRegex(ValueError,'26세'):self.svc.calendar.advance_day(expected_absolute_day=210)
        self.assertEqual(before,self.dump())
    def test_debut_resolves26_and_reload_keeps_same_identity(self):
        p=self.sign(25);self.day(217)
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE idols SET age=26 WHERE person_id=?',(p,))
            spare=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='second_team' LIMIT 1").fetchone()[0]
            c.execute('UPDATE finance_contracts SET end_day=217 WHERE person_id=?',(spare,))
            c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='fa' WHERE person_id=?",(spare,))
        n=self.api.start_negotiation('ador',p,'debut');self.api.offer(n,34000000,2,request_id='debut26')
        from idol_manager.service import GameService
        restored=GameService(fixture.ROOT,self.path)
        self.assertEqual(restored.market.trainee_roster_status('ador')['count'],0)
        with closing(restored.database.connect()) as c:
            self.assertEqual(active_contract(c,p)['annual_krw'],34000000)
            self.assertFalse(issue(c));self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
    def test_required_termination_outside_debut_window_keeps_fee_and_is_idempotent(self):
        person=self.sign(25,'cube');ordinary=self.sign(25,'ador');required=self.sign(25,'ador')
        self.day(189)
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE idols SET age=26 WHERE person_id IN (?,?)',(person,required))
            before=c.execute("SELECT funds_krw FROM agencies WHERE id='cube'").fetchone()[0]
            resolve_ai(c);resolve_ai(c)
            self.assertEqual(c.execute("SELECT funds_krw FROM agencies WHERE id='cube'").fetchone()[0],before-10000000)
            self.assertEqual(c.execute('SELECT career_status FROM roster_memberships WHERE person_id=?',(person,)).fetchone()[0],'unassigned')
            self.assertEqual(c.execute("SELECT COUNT(*) FROM market_history WHERE person_id=? AND kind='trainee_termination'",(person,)).fetchone()[0],1)
        with self.assertRaises(MarketError):self.api.trainee_termination_quote('ador',(ordinary,))
        self.api.terminate_trainees('ador',(required,),request_id='required-outside-window')
        snapshot=self.dump()
        self.api.terminate_trainees('ador',(required,),request_id='required-outside-window')
        self.assertEqual(snapshot,self.dump())

    def test_ai_required_termination_keeps_fee_even_without_cash(self):
        p=self.sign(25,'cube');self.day(98)
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE idols SET age=26 WHERE person_id=?',(p,))
            c.execute("UPDATE agencies SET funds_krw=4000000 WHERE id='cube'")
            resolve_ai(c);resolve_ai(c)
            self.assertEqual(c.execute('SELECT career_status FROM roster_memberships WHERE person_id=?',(p,)).fetchone()[0],'unassigned')
            self.assertEqual(c.execute("SELECT funds_krw FROM agencies WHERE id='cube'").fetchone()[0],0)
            self.assertEqual(c.execute("SELECT SUM(outstanding_krw) FROM finance_debts WHERE agency_id='cube' AND kind='trainee_termination_penalty'").fetchone()[0],6000000)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM market_history WHERE kind='trainee_termination' AND person_id=?",(p,)).fetchone()[0],1)
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
    def test_ai_makes_room_for_draft_with_normal_fee(self):
        self.fill('cube');self.day(212)
        with closing(self.db.connect()) as c,c:
            before=c.execute("SELECT funds_krw FROM agencies WHERE id='cube'").fetchone()[0]
            make_draft_room(c,'cube')
            self.assertEqual(status(c,'cube')['adult_count'],15)
            self.assertEqual(c.execute("SELECT funds_krw FROM agencies WHERE id='cube'").fetchone()[0],before-10000000)
    def test_ai_can_debut26_instead_of_terminating(self):
        p=self.sign(25,'cube');self.day(217)
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE idols SET age=26 WHERE person_id=?',(p,))
            spare=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='cube' AND career_status='second_team' AND person_id NOT IN(SELECT person_id FROM squad_leaders) LIMIT 1").fetchone()[0]
            c.execute('UPDATE finance_contracts SET end_day=217 WHERE person_id=?',(spare,))
            c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='fa' WHERE person_id=?",(spare,))
            resolve_ai(c)
            self.assertEqual(c.execute('SELECT career_status FROM roster_memberships WHERE person_id=?',(p,)).fetchone()[0],'second_team')
            self.assertEqual(c.execute("SELECT COUNT(*) FROM market_history WHERE person_id=? AND kind='trainee_termination'",(p,)).fetchone()[0],0)
            self.assertEqual(active_contract(c,p)['annual_krw'],30000000)
    def test_weekly_application_and_award_respect_last_slot(self):
        self.fill(number=15);self.day(14)
        choices=[p.id for p in self.svc.recruitment.candidates() if p.age>=17][:2];self.assertEqual(len(choices),2)
        before=self.dump()
        with self.assertRaisesRegex(ValueError,'16명'):self.svc.recruitment.apply('ador',choices)
        self.assertEqual(before,self.dump())
        self.svc.recruitment.apply('ador',choices[:1])
        from idol_manager.trainee_recruitment import finalize,round_info
        with closing(self.db.connect()) as c,c:
            day=round_info(c)['key'];finalize(c,day,policy=lambda people,rng:())
            self.assertEqual(status(c,'ador')['count'],16)
            before=list(c.iterdump());finalize(c,day,policy=lambda people,rng:())
            self.assertEqual(before,list(c.iterdump()))
    def test_legacy_missing_contract_can_be_resolved_without_inventing_history(self):
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE trainee_roster_policy SET first_season=2')
            p=c.execute("SELECT person_id FROM roster_memberships r WHERE agency_id IS NULL AND NOT EXISTS(SELECT 1 FROM finance_contracts x WHERE x.person_id=r.person_id) LIMIT 1").fetchone()[0]
            c.execute('UPDATE idols SET age=26 WHERE person_id=?',(p,))
            c.execute("UPDATE roster_memberships SET agency_id='ador',career_status='trainee' WHERE person_id=?",(p,))
        self.day(210)
        quote=self.api.trainee_termination_quote('ador',(p,));self.assertIsNone(quote['contracts'][p])
        self.api.terminate_trainees('ador',(p,),request_id='missing-history',expected_contracts=quote['contracts'])
        with closing(self.db.connect()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM finance_contracts WHERE person_id=?',(p,)).fetchone()[0],0)
            self.assertEqual(c.execute("SELECT penalty FROM market_history WHERE person_id=? AND kind='trainee_termination'",(p,)).fetchone()[0],10000000)
    def test_ui_adult_limit_keeps_youth_recruit_button_enabled(self):
        self.fill()
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        from idol_manager.ui.theme import STYLE
        photos=ThumbnailCache(fixture.ROOT,Path(self.temp.name)/'cache',database=self.db)
        self.addCleanup(photos.close)
        page=MarketPage(self.svc,photos)
        page.setStyleSheet(STYLE);page.resize(1500,950);page.show();page.tabs.setCurrentIndex(5);self.app.processEvents()
        self.assertIn('17세 이상 16/16',page.trainee_status.text());self.assertIn('26세',page.trainee_status.text());self.assertTrue(page.recruit_button.isEnabled())
        folder=fixture.ROOT/'reports/trainee_age_limit';folder.mkdir(exist_ok=True,parents=True)
        page.grab().save(str(folder/'trainee_limit.png'));page.close();self.app.processEvents()
    def test_actual_annual_ai_turn_with_full_trainee_roster(self):
        self.day(210)
        from idol_manager.annual_recruitment import intake
        with closing(self.db.connect()) as c,c:
            ranks=[r[0] for r in c.execute('SELECT id FROM agencies ORDER BY id')]
            c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json,champion_id) VALUES(1,'completed','{}','[]',?,?)",(json.dumps(ranks),ranks[-1]))
            intake(c,fixture.ROOT)
        self.day(212);self.svc.annual_draft.start();state=self.svc.annual_draft.state();agency=state['turn']['agency_id']
        self.assertNotEqual(agency,'ador');self.fill(agency)
        with closing(self.db.connect()) as c,c:
            # Preserve valid incumbent professional contracts in this isolated future-day fixture.
            c.execute("UPDATE finance_contracts SET end_day=1000 WHERE kind='pro'")
            c.execute("UPDATE market_terms SET end_season=4 WHERE contract_id IN(SELECT id FROM finance_contracts WHERE kind='pro')")
        self.assertTrue(self.svc.annual_draft.ai_step())
        with closing(self.db.connect()) as c:
            self.assertEqual(status(c,agency)['adult_count'],16)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM market_history WHERE kind='trainee_termination' AND from_agency=?",(agency,)).fetchone()[0],0)
            self.assertLess(c.execute('SELECT i.age FROM annual_turns t JOIN idols i ON i.person_id=t.person_id WHERE t.season=1 AND t.pick_number=?',(state['turn']['pick_number'],)).fetchone()[0],17)
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
    def test_qt_age26_termination_button_resolves_required_decision(self):
        p=self.sign(25);self.day(98)
        with closing(self.db.connect()) as c,c:c.execute('UPDATE idols SET age=26 WHERE person_id=?',(p,))
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        from idol_manager.ui.theme import STYLE
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        photos=ThumbnailCache(fixture.ROOT,Path(self.temp.name)/'required_cache',database=self.db);self.addCleanup(photos.close)
        page=MarketPage(self.svc,photos);page.setStyleSheet(STYLE);page.resize(1500,950);page.show();page.tabs.setCurrentIndex(5);self.app.processEvents()
        self.assertIn('정리 필요',page.trainee_status.text())
        row=next(i for i in range(page.trainee_table.rowCount()) if page.trainee_table.item(i,0).data(Qt.ItemDataRole.UserRole)==p)
        page.trainee_table.item(row,0).setCheckState(Qt.CheckState.Checked)
        self.assertTrue(page.terminate_trainee_button.isEnabled())
        folder=fixture.ROOT/'reports/trainee_age_limit';folder.mkdir(exist_ok=True,parents=True);page.grab().save(str(folder/'trainee_required26.png'))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information'):
            page.terminate_trainee_button.click()
        with closing(self.db.connect()) as c:self.assertFalse(issue(c))
        page.close();self.app.processEvents()
    def test_full_adult_roster_allows_more_than_sixteen_youths(self):
        self.day(210)
        from idol_manager.annual_recruitment import intake
        with closing(self.db.connect()) as c,c:intake(c,fixture.ROOT)
        self.fill()
        youths=[self.sign(16) for _ in range(20)]
        with closing(self.db.connect()) as c:
            s=status(c,'ador');self.assertEqual((s['adult_count'],s['junior_count'],s['count']),(16,20,36))
            self.assertFalse(issue(c));self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
        with self.assertRaisesRegex(MarketError,'17세 이상'):self.sign(17)
    def test_age16_becomes17_and_counts_towards_limit(self):
        self.fill();p=self.sign(16);self.day(98)
        from idol_manager.development_service import apply_monday
        with closing(self.db.connect()) as c,c:
            apply_monday(c,98)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(p,)).fetchone()[0],17)
            self.assertEqual(status(c,'ador')['excess'],1)
            self.assertIn('17세 이상 정원 초과 1명',issue(c))
            self.assertEqual(c.execute('SELECT career_status FROM roster_memberships WHERE person_id=?',(p,)).fetchone()[0],'trainee')
    def test_mixed_weekly_batch_counts_only_the_adult_candidate(self):
        self.fill(number=15);self.day(14)
        choices=[p.id for p in self.svc.recruitment.candidates()][:2];self.assertEqual(len(choices),2)
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE idols SET age=16 WHERE person_id=?',(choices[0],))
            c.execute('UPDATE idols SET age=17 WHERE person_id=?',(choices[1],))
        self.svc.recruitment.apply('ador',choices)
        from idol_manager.trainee_recruitment import finalize,round_info
        with closing(self.db.connect()) as c,c:
            finalize(c,round_info(c)['key'],policy=lambda people,rng:())
            s=status(c,'ador');self.assertEqual((s['adult_count'],s['junior_count'],s['count']),(16,1,17))
    def test_ai_excess_resolution_keeps_youths(self):
        with closing(self.db.connect()) as c,c:c.execute('UPDATE trainee_roster_policy SET first_season=2')
        self.fill('cube',number=17);youths=[self.sign(14,'cube') for _ in range(5)];self.day(210)
        with closing(self.db.connect()) as c,c:
            resolve_ai(c)
            self.assertEqual(status(c,'cube')['adult_count'],16)
            for p in youths:self.assertEqual(c.execute('SELECT career_status FROM roster_memberships WHERE person_id=?',(p,)).fetchone()[0],'trainee')
    def test_actual_db40_upgrade_preserves_every_row_and_opt_in_season(self):
        source=fixture.ROOT/'reports/trainee_roster/db39_regular_copy.sqlite3'
        if not source.is_file():source=self.portable_db40()
        self.check_db40_upgrade(source)
    def portable_db40(self):
        from tests.migration_fixtures import historical_copy
        source=Path(self.temp.name)/'portable_db40.sqlite3'
        historical_copy(self.path,source,40)
        return source
    def test_portable_db40_upgrade_preserves_every_row_and_opt_in_season(self):
        self.check_db40_upgrade(self.portable_db40())
    def check_db40_upgrade(self,source):
        from idol_manager.database import Database
        import hashlib
        def tables(c):
            result={}
            for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
                rows=c.execute('SELECT * FROM "'+name+'"').fetchall()
                result[name]=dict(rows=len(rows),columns=[r[1] for r in c.execute('PRAGMA table_info("'+name+'")')],data=sorted((tuple(r) for r in rows),key=repr))
            return result
        original=hashlib.sha256(source.read_bytes()).hexdigest();target=Path(self.temp.name)/'old40.sqlite3'
        with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(target)) as dst:
            src.execute('PRAGMA query_only=ON');self.assertEqual(src.execute('PRAGMA user_version').fetchone()[0],40);src.backup(dst)
        with closing(sqlite3.connect(target)) as c:
            before=tables(c);first=c.execute('SELECT first_season FROM trainee_roster_policy').fetchone()[0]
        migrated=Database(target)
        with closing(migrated.connect()) as c:
            after=tables(c)
            self.assertEqual({t:after[t] for t in before},before)
            self.assertEqual(after['trainee_camps']['rows'],0)
            self.assertEqual(c.execute('SELECT first_season FROM trainee_roster_policy').fetchone()[0],first)
            self.assertIn('i.age>=17',c.execute("SELECT sql FROM sqlite_master WHERE name='trainee_roster_update'").fetchone()[0])
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),original)


if __name__=='__main__':unittest.main()
