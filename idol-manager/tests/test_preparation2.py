import json,os,sqlite3,tempfile,unittest
import hashlib
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from idol_manager.config import ROOT
from idol_manager.service import GameService
from idol_manager.database import Database
from idol_manager.game_clock import SeasonCalendar,GameDate,regular_day,contract_expiry
from idol_manager.market_service import MarketError,_new_contract,_move,active_contract


class CalendarTests(unittest.TestCase):
    def test_three_complete_210_day_seasons_and_exact_boundaries(self):
        calendar=SeasonCalendar(0,1,1,0)
        for season in range(1,4):
            dates=[GameDate(calendar.start(season)+i,calendar) for i in range(210)]
            self.assertEqual(sum(d.is_preparation for d in dates),14)
            self.assertEqual(sum(d.is_regular for d in dates),168)
            self.assertEqual(sum(d.is_maintenance for d in dates),7)
            self.assertEqual(sum(d.is_postseason for d in dates),21)
            self.assertFalse(any(d.is_offseason for d in dates))
            self.assertEqual(dates[209].after().season,season+1)
            self.assertEqual(regular_day(season,1,2,calendar=calendar),calendar.start(season)+16)
            self.assertEqual([dates[i].week for i in (0,7,14,98,105,189)],[1,2,1,1,13,1])
    def test_old_dates_preserved_before_shortened_transition(self):
        calendar=SeasonCalendar(0,1,4,623)
        self.assertEqual(calendar.length(3),203)
        self.assertEqual(GameDate(622,calendar).season,3)
        self.assertEqual(GameDate(623,calendar).season,4)
        self.assertTrue(GameDate(623,calendar).recruitment_week)
        self.assertEqual(GameDate(629,calendar).week,1)
        self.assertEqual(GameDate(630,calendar).week,2)


class PreparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.folder=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.folder.cleanup)
        cls.base=Path(cls.folder.name)/'base.sqlite3'
        svc=GameService(ROOT,cls.base,creation_mode='virtual');svc.new_game(seed=3812)
        svc.draft_session.select_agency('ador');svc.draft.start()
        while svc.draft.state().status!='completed':
            snap=svc.draft_session.snapshot()
            if snap.state.next_turn.agency_id!='ador':svc.draft_session.pick_ai_turn()
            else:svc.draft_session.pick_player(snap.candidates[0].id,expected_pick_number=snap.state.next_turn.pick_number)
        while svc.calendar.state().date.is_founding:
            day=svc.calendar.state().date
            if day.weekday()==1:
                for n in svc.market.negotiations('ador'):
                    if n['purpose']=='founding' and n['status']=='open':svc.market.offer(n['id'],n['fixed_annual'],1,request_id='fixture:'+n['id'])
            if day.weekday()==6:
                snap=svc.squads.snapshot();svc.squads.confirm_initial(svc.squads.policy.plan(snap.members).first_team_ids)
                for role in ('first_team','second_team'):
                    snap=svc.squads.snapshot();svc.squads.set_leader(role,next(p.id for p in snap.members if p.squad==role),expected_revision=snap.revision)
            svc.calendar.advance_day(expected_absolute_day=day.absolute_day)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'copy.sqlite3'
        with closing(sqlite3.connect(self.base)) as source,closing(sqlite3.connect(self.path)) as dest:source.backup(dest)
        self.svc=GameService(ROOT,self.path);self.db=self.svc.database;self.api=self.svc.market
    def day(self,n):
        with closing(self.db.connect()) as c,c:c.execute('UPDATE game_clock SET absolute_day=?',(n,))
    def dump(self):
        with closing(self.db.connect()) as c:return list(c.iterdump())
    def sign(self,*,age=17,paid=False,agency='ador',day=7):
        self.day(day)
        with self.api.write() as c:
            person=c.execute("SELECT r.person_id FROM roster_memberships r WHERE r.agency_id IS NULL AND r.career_status='unassigned' AND NOT EXISTS(SELECT 1 FROM finance_contracts x WHERE x.person_id=r.person_id) LIMIT 1").fetchone()[0]
            c.execute('UPDATE idols SET age=? WHERE person_id=?',(age,person))
            contract=_new_contract(c,person,agency,30000000 if paid else 0,2,'draft_trainee' if paid else 'free_trainee',finite_trainee=paid)
            if paid:c.execute('INSERT INTO paid_draft_contracts VALUES(?,1,1)',(contract['id'],))
            _move(c,person,agency,'trainee','trainee',contract)
        return person
    def vacancy(self,agency='ador'):
        with closing(self.db.connect()) as c,c:
            person=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id=? AND career_status='second_team' LIMIT 1",(agency,)).fetchone()[0]
        self.api.release(agency,person,'immediate',request_id='vacancy:'+agency)
    def test_same_season_age_increase_does_not_allow_debut_and_no_writes(self):
        person=self.sign(age=16)
        self.day(98)
        with closing(self.db.connect()) as c,c:c.execute('UPDATE idols SET age=17 WHERE person_id=?',(person,))
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'시즌 2부터'):self.api.start_negotiation('ador',person,'debut')
        self.assertEqual(before,self.dump())
    def test_existing_open_negotiation_cannot_bypass_wait(self):
        person=self.sign()
        with closing(self.db.connect()) as c,c:c.execute("INSERT INTO market_negotiations VALUES('old-open',1,'ador',?,'debut','open',7,'1:1')",(person,))
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'같은 시즌'):self.api.offer('old-open',30000000,1,request_id='bypass')
        self.assertEqual(before,self.dump())
    def test_inherited_contract_waits_then_preserves_salary_and_identity(self):
        person=self.sign(paid=True);self.vacancy()
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'시즌 2부터'):self.api.promote_contracted_trainee('ador',person)
        self.assertEqual(before,self.dump());self.day(217)
        with closing(self.db.connect()) as c:original=dict(active_contract(c,person))
        result=self.api.promote_contracted_trainee('ador',person)
        self.assertEqual(result,original)
        self.assertEqual(self.api.promote_contracted_trainee('ador',person),result)
    def test_next_season_fixed_debut_and_reload(self):
        person=self.sign();self.vacancy();self.day(217)
        n=self.api.start_negotiation('ador',person,'debut');result=self.api.offer(n,34000000,2,request_id='allowed')
        self.assertEqual((result['accepted'],result['probability']),(1,1.0))
        restored=GameService(ROOT,self.path)
        with closing(restored.database.connect()) as c:
            self.assertEqual(active_contract(c,person)['annual_krw'],34000000)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
    def test_next_season_still_requires_age17(self):
        person=self.sign(age=16);self.day(217);before=self.dump()
        with self.assertRaisesRegex(MarketError,'17세'):self.api.start_negotiation('ador',person,'debut')
        self.assertEqual(before,self.dump())
    def test_termination_and_fa_do_not_bypass_same_season_wait(self):
        person=self.sign(day=210)
        self.day(211);self.api.terminate_trainees('ador',[person],request_id='terminate')
        self.day(213);before=self.dump()
        with self.assertRaisesRegex(MarketError,'시즌 3부터'):self.api.start_negotiation('ador',person,'fa')
        with self.assertRaisesRegex(MarketError,'시즌 3부터'):self.api.bid('ador',person,30000000,1,request_id='bid')
        self.assertEqual(before,self.dump())
    def test_ai_does_not_debut_a_same_season_trainee(self):
        person=self.sign(agency='jyp')
        from idol_manager.maintenance_ai import run
        with closing(self.db.connect()) as c,c:run(c)
        p=next(p for p in self.api.public_people(agency='jyp') if p['id']==person)
        self.assertEqual(p['career_status'],'trainee');self.assertIn('시즌 2부터',p['debut_wait_reason'])
    def test_transfer_preserves_original_waiting_year(self):
        person=self.sign(paid=True);self.vacancy('jyp');self.day(217)
        with self.api.write() as c:
            original=active_contract(c,person)
            inherited=_new_contract(c,person,'jyp',0,1,'pro',inherit=original)
            _move(c,person,'jyp','trainee','trade',inherited)
        p=next(p for p in self.api.public_people(agency='jyp') if p['id']==person)
        self.assertEqual(p['earliest_debut_season'],2);self.assertEqual(p['debut_wait_reason'],'')
        self.api.promote_contracted_trainee('jyp',person)
    def test_fa_friday_deadline_two_day_wait_and_no_week2_new_bid(self):
        from idol_manager.annual_recruitment import intake
        from idol_manager.market_service import process_market
        self.day(210)
        with closing(self.db.connect()) as c,c:
            ranks=[r[0] for r in c.execute('SELECT id FROM agencies')]
            c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json,champion_id) VALUES(1,'completed','{}','[]',?,?)",(json.dumps(ranks),ranks[-1]));intake(c,ROOT)
        self.day(211);self.vacancy('ador');self.vacancy('jyp')
        self.day(212);api=self.svc.annual_draft;api.start()
        while (turn:=api.state()['turn']) is not None:
            person=next(p for p in api.state()['candidates'] if p['age']<17)
            api.pick(turn['agency_id'],person['id'],expected_pick=turn['pick_number'])
        self.day(213)
        person=next(p for p in self.api.public_people(available=True) if p['age']>=17 and not p.get('debut_wait_reason'))['id']
        auction=self.api.bid('ador',person,40000000,1,request_id='opening')
        self.api.bid('jyp',person,40000000,1,request_id='tie')
        self.day(214);self.api.bid('ador',person,42000000,1,request_id='friday')
        self.day(215)
        with self.assertRaisesRegex(MarketError,'금요일'):self.api.bid('jyp',person,45000000,1,request_id='too-late')
        with closing(self.db.connect()) as c,c:
            process_market(c,215,run_ai=False)
            self.assertEqual(c.execute('SELECT status FROM market_auctions WHERE id=?',(auction,)).fetchone()[0],'open')
        self.day(216)
        with closing(self.db.connect()) as c,c:
            process_market(c,216,run_ai=False)
            self.assertEqual(tuple(c.execute('SELECT status,winner FROM market_auctions WHERE id=?',(auction,)).fetchone()),('completed','ador'))
            self.assertEqual(active_contract(c,person)['annual_krw'],42000000)
        self.day(217);before=self.dump()
        with self.assertRaises(MarketError):self.api.bid('jyp',person,45000000,1,request_id='week2')
        self.assertEqual(before,self.dump())
    def test_actual_qt_preparation_labels_and_readonly_annual_page(self):
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.annual_page import AnnualDraftPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        from idol_manager.annual_recruitment import intake
        self.day(210)
        with closing(self.db.connect()) as c,c:intake(c,ROOT)
        self.day(212)
        photos=ThumbnailCache(self.svc.image_root,Path(self.temp.name)/'labels',database=self.db);self.addCleanup(photos.close)
        market=MarketPage(self.svc,photos);self.addCleanup(market.close);market.resize(1500,950);market.show();QTest.qWait(50)
        self.assertIn('시즌 준비 2주',market.info.text())
        annual=AnnualDraftPage(self.svc);self.addCleanup(annual.shutdown);self.addCleanup(annual.close);annual.resize(1500,950)
        before=self.dump();annual.show();QTest.qWait(60)
        self.assertIn('준비 1주차',annual.season.currentText());self.assertTrue(annual.start_button.isEnabled());self.assertTrue(annual.rescan_button.isEnabled());self.assertEqual(before,self.dump())
        out=ROOT/'reports/preparation2_20261219';annual.grab().save(str(out/'annual_preparation_week1.png'))
        market.grab().save(str(out/'market_preparation_week1.png'))
        self.day(217);market.reload();self.assertIn('시즌 준비 2주차',market.info.text())
        market.grab().save(str(out/'market_preparation_week2.png'))
    def test_birthday_twice_and_no_postseason_birthday(self):
        from idol_manager.development_service import apply_monday
        person=self.sign();self.day(98)
        with closing(self.db.connect()) as c,c:
            original=c.execute('SELECT age FROM idols WHERE person_id=?',(person,)).fetchone()[0]
            apply_monday(c,98);apply_monday(c,98)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(person,)).fetchone()[0],original+1)
            apply_monday(c,189)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(person,)).fetchone()[0],original+1)
            apply_monday(c,210);apply_monday(c,210)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(person,)).fetchone()[0],original+2)
    def test_transition_does_not_add_a_final_legacy_postseason_birthday(self):
        person=self.sign()
        with closing(self.db.connect()) as c,c:c.execute('UPDATE preparation_calendar SET first_season=2,start_day=203')
        self.day(182)
        from idol_manager.development_service import apply_monday
        with closing(self.db.connect()) as c,c:
            original=c.execute('SELECT age FROM idols WHERE person_id=?',(person,)).fetchone()[0]
            apply_monday(c,182)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(person,)).fetchone()[0],original)
            apply_monday(c,203)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(person,)).fetchone()[0],original+1)
    def test_recruitment70_and_draft_use_prior_finished_season(self):
        self.day(210)
        from idol_manager.annual_recruitment import intake
        with closing(self.db.connect()) as c,c:
            ranks=[r[0] for r in c.execute('SELECT id FROM agencies')]
            c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json,champion_id) VALUES(1,'completed','{}','[]',?,?)",(json.dumps(ranks),ranks[-1]))
            intake(c,ROOT);intake(c,ROOT)
            self.assertEqual(tuple(c.execute('SELECT COUNT(*),SUM(initial_age<17),SUM(initial_age>=17) FROM annual_entries WHERE intake_season=1').fetchone()),(70,30,40))
        self.day(211);self.vacancy(ranks[-1])
        self.day(212);self.svc.annual_draft.start();state=self.svc.annual_draft.state()
        self.assertEqual((state['season'],state['target_season'],len(state['turns'])),(1,2,30))
        turn=state['turn'];agency=turn['agency_id']
        person=next(p for p in state['candidates'] if p['age']>=17 and not p.get('debut_wait_reason'))
        self.svc.annual_draft.pick(agency,person['id'],expected_pick=turn['pick_number'])
        self.assertTrue(self.svc.annual_draft.offer(agency,100000000,1,expected_pick=turn['pick_number'],request_id='next-turn')['accepted'])
        self.assertEqual(self.svc.annual_draft.state()['turn']['pick_number'],turn['pick_number']+1)
    def test_actual_qt_wait_message_and_unchanged_data(self):
        person=self.sign()
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        photos=ThumbnailCache(self.svc.image_root,Path(self.temp.name)/'photos',database=self.db);self.addCleanup(photos.close)
        page=MarketPage(self.svc,photos);self.addCleanup(page.close);page.resize(1500,950);page.show();page.tabs.setCurrentIndex(5);QTest.qWait(80)
        row=next(i for i in range(page.trainee_table.rowCount()) if page.trainee_table.item(i,0).data(Qt.ItemDataRole.UserRole)==person)
        page.trainee_table.item(row,0).setCheckState(Qt.CheckState.Checked);before=self.dump()
        with patch.object(QMessageBox,'warning') as warning:QTest.mouseClick(page.debut_button,Qt.MouseButton.LeftButton)
        self.assertIn('시즌 2부터',warning.call_args.args[2]);self.assertEqual(before,self.dump())
        out=ROOT/'reports/preparation2_20261219';page.grab().save(str(out/'debut_wait_windows.png'))


class MigrationTests(unittest.TestCase):
    def test_committed_later_history_is_not_relabelled_after_an_old_rewind(self):
        source=ROOT/'reports/release_20261219/source_qa/saves/slot1/game.sqlite3'
        if not source.exists():self.skipTest('Local DB37 release QA fixture is not present')
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'copy.sqlite3'
            with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(path)) as dst:src.backup(dst)
            with closing(sqlite3.connect(path)) as c,c:
                c.execute('UPDATE game_clock SET absolute_day=190')
                c.execute("INSERT INTO finance_settlements VALUES('saved-later',1,'ador',1,1,204,'market')")
            db=Database(path)
            self.assertEqual(db.date_at(204).season,1)
            self.assertEqual(db.date_at(210).season,2)
    def test_real_db37_copies_preserve_every_existing_row_except_audited_future_deadlines(self):
        source=ROOT/'reports/release_20261219/source_qa/saves/slot1/game.sqlite3'
        if not source.exists():self.skipTest('Local DB37 release QA fixture is not present')
        original=hashlib.sha256(source.read_bytes()).hexdigest()
        for absolute_day in (9,190,208,209,224+190):
            with self.subTest(day=absolute_day),tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/'copy.sqlite3'
                with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(path)) as dst:
                    self.assertEqual(src.execute('PRAGMA user_version').fetchone()[0],37);src.backup(dst)
                with closing(sqlite3.connect(path)) as c,c:
                    c.execute('UPDATE game_clock SET absolute_day=?',(absolute_day,))
                    if absolute_day>=224:c.execute('UPDATE season_calendar SET legacy_seasons=1000000')
                    tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
                    before={t:list(c.execute('SELECT * FROM "'+t+'" ORDER BY rowid')) for t in tables}
                db=Database(path)
                with closing(db.connect()) as c:
                    from idol_manager.migrations import SCHEMA_VERSION
                    self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
                    first,start,archive=c.execute('SELECT first_season,start_day,archive_json FROM preparation_calendar').fetchone()
                    changes={r['contract_id']:r for r in json.loads(archive)['future_contract_deadlines']}
                    for table,rows in before.items():
                        after=[tuple(r) for r in c.execute('SELECT * FROM "'+table+'" ORDER BY rowid')]
                        if table=='finance_contracts':
                            columns=[r[1] for r in c.execute('PRAGMA table_info(finance_contracts)')];index=columns.index('end_day')
                            expected=[]
                            for row in rows:
                                row=list(row)
                                if row[0] in changes:row[index]=changes[row[0]]['new_end_day']
                                expected.append(tuple(row))
                            self.assertEqual(after,expected,table)
                        else:self.assertEqual(after,rows,table)
                    current=db.date_at(absolute_day)
                    self.assertEqual(current.absolute_day,absolute_day)
                    if current.is_offseason:self.assertEqual(start,210)
                    elif absolute_day<210:self.assertEqual((first,start),(2,203))
                    else:self.assertEqual((first,start),(3,427))
                    self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
                again=Database(path)
                self.assertIsNone(again.last_backup_path)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),original)
    def test_future_schema_is_rejected_without_modification(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'future.sqlite3'
            from idol_manager.migrations import SCHEMA_VERSION
            with closing(sqlite3.connect(path)) as c,c:c.execute(f'PRAGMA user_version={SCHEMA_VERSION+1}')
            before=path.read_bytes()
            with self.assertRaises(RuntimeError):Database(path)
            self.assertEqual(path.read_bytes(),before)


if __name__=='__main__':unittest.main()
