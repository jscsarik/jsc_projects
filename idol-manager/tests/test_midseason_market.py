import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QMessageBox
from tests import test_preparation2 as preparation_fixture
ROOT=preparation_fixture.ROOT
from idol_manager.market_service import active_contract,MarketError
from idol_manager.midseason_market import open_window,process,eligible,before_advance,minimum,core_priorities


class MidseasonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):preparation_fixture.PreparationTests.setUpClass.__func__(cls)
    def setUp(self):
        preparation_fixture.PreparationTests.setUp(self)
        # Test-only incumbents, with valid multi-season contracts. No user DB.
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE game_clock SET absolute_day=307')
            c.execute("UPDATE finance_contracts SET end_day=1000 WHERE kind='pro'")
            c.execute("UPDATE market_terms SET end_season=4 WHERE contract_id IN(SELECT id FROM finance_contracts WHERE kind='pro')")
            c.execute('UPDATE agencies SET funds_krw=5000000000')
            c.execute('UPDATE idols SET age=25')
            self.person=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='belift' AND career_status='second_team' ORDER BY person_id LIMIT 1").fetchone()[0]
            from idol_manager.market_service import _new_contract
            c.execute('UPDATE game_clock SET absolute_day=100')
            _new_contract(c,self.person,'belift',60000000,4,'pro',renew=True)
            c.execute('UPDATE game_clock SET absolute_day=307')
        self.mid=self.svc.midseason_market
    def day(self,n):preparation_fixture.PreparationTests.day(self,n)
    def dump(self):return preparation_fixture.PreparationTests.dump(self)
    def open(self):
        self.day(307)
        with closing(self.db.connect()) as c,c:open_window(c,307)
        self.day(308)
    def vacancy(self,agency='ador'):
        with closing(self.db.connect()) as c,c:
            p=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id=? AND career_status='second_team' LIMIT 1",(agency,)).fetchone()[0]
            c.execute('UPDATE finance_contracts SET end_day=307 WHERE person_id=?',(p,))
            c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='fa' WHERE person_id=?",(p,))
    def applications(self,agencies=('ador',),duration=2):
        with closing(self.db.connect()) as c,c:
            for agency in agencies:c.execute('INSERT INTO midseason_applications VALUES(2,?,?,?)',(self.person,agency,duration))
    def test_cutoff_age_and_snapshot_immutable(self):
        with closing(self.db.connect()) as c,c:c.execute('UPDATE idols SET age=18 WHERE person_id=?',(self.person,))
        self.open()
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE idols SET age=19 WHERE person_id=?',(self.person,))
            with self.assertRaisesRegex(MarketError,'18세'):eligible(c,2,self.person)
            with self.assertRaises(sqlite3.IntegrityError):c.execute("UPDATE midseason_players SET reason='' WHERE person_id=?",(self.person,))
        # Snapshot creation and reads do not reroll or write.
        before=self.dump();self.mid.state();self.mid.state();self.assertEqual(before,self.dump())
    def test_current_acquisition_and_trainee_excluded(self):
        from idol_manager.market_service import _history
        with closing(self.db.connect()) as c,c:
            _history(c,self.person,None,'belift','fa')
            trainee=c.execute("SELECT person_id FROM roster_memberships WHERE career_status='trainee' LIMIT 1").fetchone()[0] if c.execute("SELECT 1 FROM roster_memberships WHERE career_status='trainee'").fetchone() else None
        self.open()
        with closing(self.db.connect()) as c:
            with self.assertRaisesRegex(MarketError,'이번 시즌'):eligible(c,2,self.person)
            if trainee:
                with self.assertRaisesRegex(MarketError,'연습생'):eligible(c,2,trainee)
    def test_protection_and_late_application(self):
        self.open()
        own=next(p for p in self.mid.state()['players'] if p['agency_id']=='ador')
        self.mid.act('ador',own['person_id'],'protect',request_id='p')
        self.mid.act('ador',own['person_id'],'protect',request_id='p')
        with closing(self.db.connect()) as c:
            with self.assertRaisesRegex(MarketError,'보호'):eligible(c,2,own['person_id'])
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'화요일'):self.mid.act('ador',self.person,'apply',request_id='bad')
        self.assertEqual(before,self.dump());self.day(309);self.vacancy()
        self.mid.act('ador',self.person,'apply',duration=2,request_id='a')
        self.mid.act('ador',self.person,'apply',duration=2,request_id='a')
        self.assertEqual(len(self.mid.state()['applications']),1)
        with self.assertRaisesRegex(MarketError,'월요일'):self.mid.act('ador',own['person_id'],'protect',request_id='late')
    def test_auction_new_salary_and_old_salary_compensation(self):
        self.open();self.vacancy('ador');self.vacancy('cube');self.applications(('ador','cube'))
        self.day(310)
        # Let cube open; the player must explicitly make the final higher offer.
        with closing(self.db.connect()) as c,c:
            c.execute("INSERT INTO midseason_auctions VALUES(2,?,'cube',60000000,1,'ador',0,'open','')",(self.person,))
        before=self.dump()
        with self.assertRaisesRegex(MarketError,'최소 연봉'):self.mid.act('ador',self.person,'bid',annual=61000000,duration=2,version=0,request_id='low')
        self.assertEqual(before,self.dump())
        with patch('idol_manager.market_service.public_people',return_value=[{'market':60000000}]):
            self.mid.act('ador',self.person,'bid',annual=80000000,duration=2,version=0,request_id='bid')
        a=self.mid.state()['auctions'][0];self.assertEqual((a['winner'],a['annual'],a['status']),('ador',80000000,'decided'))
        with closing(self.db.connect()) as c:before_cash=dict(c.execute('SELECT id,funds_krw FROM agencies'))
        self.day(311)
        with closing(self.db.connect()) as c,c:process(c)
        with closing(self.db.connect()) as c:
            contract=active_contract(c,self.person)
            self.assertEqual((contract['agency_id'],contract['annual_krw'],contract['start_season'],contract['end_season']),('ador',80000000,2,3))
            self.assertEqual(c.execute("SELECT funds_krw FROM agencies WHERE id='ador'").fetchone()[0],before_cash['ador']-20000000)
            self.assertEqual(c.execute("SELECT funds_krw FROM agencies WHERE id='belift'").fetchone()[0],before_cash['belift']+20000000)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
        before=self.dump()
        with closing(self.db.connect()) as c,c:process(c)
        self.assertEqual(before,self.dump())
        from idol_manager.service import GameService
        reloaded=GameService(ROOT,self.path)
        self.assertEqual(reloaded.midseason_market.state()['auctions'][0]['status'],'transferred')
    def test_one_year_and_atomic_failure(self):
        self.open();self.vacancy();self.applications(duration=1);self.day(310)
        with closing(self.db.connect()) as c,c:process(c)
        self.day(311)
        with closing(self.db.connect()) as c,c:
            # Force a failure after journals to prove the whole transfer rolls back.
            before=list(c.iterdump())
            with patch('idol_manager.market_service._new_contract',side_effect=MarketError('test failure')):process(c)
            self.assertEqual(active_contract(c,self.person)['agency_id'],'belift')
            self.assertEqual(c.execute("SELECT COUNT(*) FROM finance_ledger WHERE kind='midseason_compensation'").fetchone()[0],0)
            c.execute("UPDATE midseason_auctions SET status='decided',reason='' WHERE person_id=?",(self.person,))
            process(c)
            self.assertEqual(active_contract(c,self.person)['end_season'],2)
    def test_sunday_formation_and_gate(self):
        self.open();self.day(314)
        with closing(self.db.connect()) as c:
            before=dict(c.execute("SELECT person_id,career_status FROM roster_memberships WHERE agency_id='ador'"))
            with self.assertRaisesRegex(MarketError,'1군 5명'):before_advance(c)
        snap=self.svc.squads.snapshot();ids=tuple(p.id for p in snap.members if p.squad=='second_team')[:5]
        self.mid.form(ids,expected_revision=snap.revision)
        with closing(self.db.connect()) as c,c:
            after=dict(c.execute("SELECT person_id,career_status FROM roster_memberships WHERE agency_id='ador'"))
            self.assertEqual(set(before),set(after));self.assertEqual(sum(s=='first_team' for s in after.values()),5)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM squad_leaders WHERE agency_id='ador'").fetchone()[0],2)
            before_advance(c)
    def test_ui_and_unified_roster(self):
        self.open()
        from idol_manager.ui.midseason_market_page import MidseasonMarketPage
        from idol_manager.ui.squad_page import SquadPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        people={p['id']:p for p in self.api.public_people()};names={a.id:a.name for a in self.svc.agencies()}
        from idol_manager.ui.theme import STYLE
        widget=MidseasonMarketPage(self.svc);widget.setStyleSheet(STYLE);widget.resize(1400,700);widget.reload(people,names,'ador');widget.show();self.app.processEvents()
        self.assertTrue(widget.protect.isEnabled());self.assertFalse(widget.apply.isEnabled())
        own=widget.protection.currentData()
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):widget.protect.click()
        self.assertEqual(self.mid.state()['protected'][0]['person_id'],own)
        out=ROOT/'reports'/'midseason_market';out.mkdir(parents=True,exist_ok=True);widget.grab().save(str(out/'market_monday.png'))
        widget.close()
        photos=ThumbnailCache(ROOT,Path(self.temp.name)/'thumbnails',database=self.db)
        squad=SquadPage(self.svc,photos);squad.setStyleSheet(STYLE);squad.resize(1400,1000);squad.reload();squad.show();self.app.processEvents()
        self.assertTrue(squad.maintenance_unified)
        self.assertIn('통합 프로',squad.summary.text())
        self.assertFalse(squad.moves_group.isVisible())
        self.day(314);squad.reload();self.app.processEvents()
        from PySide6.QtCore import Qt
        wanted=[i for i,p in enumerate(squad.model.rows) if p.squad=='second_team'][:5]
        for i in wanted:squad.model.setData(squad.model.index(i,0),Qt.CheckState.Checked,Qt.ItemDataRole.CheckStateRole)
        self.assertTrue(squad.confirm_button.isEnabled())
        squad.grab().save(str(out/'squad_sunday.png'))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):squad.confirm_button.click()
        with closing(self.db.connect()) as c:self.assertTrue(c.execute("SELECT 1 FROM midseason_formations WHERE season=2 AND agency_id='ador'").fetchone())
        squad.close();self.app.processEvents()
    def test_existing_game_cannot_be_replaced(self):
        self.open();before=self.dump()
        with self.assertRaises(ValueError):self.svc.new_game(seed=3981)
        self.assertEqual(before,self.dump())
    def test_five_regular_appearances_excludes_but_four_does_not(self):
        from idol_manager.midseason_market import counts
        with closing(self.db.connect()) as c,c:
            self.svc.calendar._ensure_season(c,2)
            other=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='belift' AND career_status='second_team' AND person_id!=? LIMIT 1",(self.person,)).fetchone()[0]
            matches=c.execute("SELECT m.id,m.content_id FROM scheduled_matches m JOIN match_participants t ON t.match_id=m.id WHERE m.season=2 AND m.week<=12 AND t.agency_id='belift' ORDER BY m.match_order LIMIT 5").fetchall()
            for i,m in enumerate(matches):
                loser=c.execute("SELECT agency_id FROM match_participants WHERE match_id=? AND agency_id!='belift'",(m['id'],)).fetchone()[0]
                c.execute("INSERT INTO match_results(match_id,resolution,winner_id,loser_id,summary_json) VALUES(?,'normal','belift',?,'{}')",(m['id'],loser))
                c.execute("INSERT INTO match_team_stats VALUES(?,'belift',1,0,1,'win',1,0)",(m['id'],))
                for p in (self.person,other) if i<4 else (self.person,):
                    c.execute('''INSERT INTO match_player_stats VALUES(?,?,?,?,60,30,30,30,30,0,0,0,0,0.5,0.5,'win',0,0)''',(m['id'],p,'belift',m['content_id']))
            self.assertEqual((counts(c,2)[self.person],counts(c,2)[other]),(5,4))
        self.open()
        with closing(self.db.connect()) as c:
            with self.assertRaisesRegex(MarketError,'5경기'):eligible(c,2,self.person)
            self.assertEqual(eligible(c,2,other)['appearances'],4)
    def test_minimum_and_ai_preferences(self):
        self.assertEqual(minimum(60000000),63000000)
        self.day(294)
        with closing(self.db.connect()) as c:
            prefs=core_priorities(c,'belift');self.assertTrue(prefs);self.assertLessEqual(len(prefs),8)
            self.assertEqual(core_priorities(c,'ador'),{})
    def test_no_applicants_keeps_owner_contract_and_finances(self):
        self.open();self.day(310)
        with closing(self.db.connect()) as c,c:process(c)
        self.day(311);before=self.dump()
        with closing(self.db.connect()) as c,c:
            process(c)
            self.assertEqual(c.execute('SELECT agency_id FROM roster_memberships WHERE person_id=?',(self.person,)).fetchone()[0],'belift')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM midseason_auctions').fetchone()[0],0)
        self.assertEqual(before,self.dump())
    def test_ai_applies_only_to_public_weakness_improvement(self):
        self.open();self.vacancy('cube');self.day(309)
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE abilities SET value=80,potential=100')
            c.execute("UPDATE abilities SET value=10 WHERE skill='vocal'")
            c.execute("UPDATE abilities SET value=60 WHERE person_id IN(SELECT person_id FROM roster_memberships WHERE agency_id='cube')")
            c.execute("UPDATE abilities SET value=20 WHERE skill='vocal' AND person_id IN(SELECT person_id FROM roster_memberships WHERE agency_id='cube')")
            c.execute('UPDATE abilities SET value=30 WHERE person_id=?',(self.person,))
            c.execute("UPDATE abilities SET value=70 WHERE skill='vocal' AND person_id=?",(self.person,))
            process(c)
            self.assertEqual([r[0] for r in c.execute("SELECT person_id FROM midseason_applications WHERE agency_id='cube'")],[self.person])
        before=self.dump()
        with closing(self.db.connect()) as c,c:process(c)
        self.assertEqual(before,self.dump())
    def test_unified_registration_with_full_second_team(self):
        self.open()
        with closing(self.db.connect()) as c,c:
            person=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='first_team' AND person_id NOT IN(SELECT person_id FROM squad_leaders) LIMIT 1").fetchone()[0]
            c.execute('UPDATE finance_contracts SET end_day=308 WHERE person_id=?',(person,))
            c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='fa' WHERE person_id=?",(person,))
        self.applications();self.day(310)
        with closing(self.db.connect()) as c,c:process(c)
        self.day(311)
        with closing(self.db.connect()) as c,c:
            process(c)
            self.assertEqual(c.execute('SELECT career_status FROM roster_memberships WHERE person_id=?',(self.person,)).fetchone()[0],'pro_pending')
            self.assertEqual(c.execute("SELECT COUNT(*) FROM roster_memberships WHERE agency_id='ador' AND career_status='second_team'").fetchone()[0],11)
            from idol_manager.market_service import _vacancies
            self.assertEqual(_vacancies(c,'belift'),1)
        self.day(314);snap=self.svc.squads.snapshot();ids=tuple([p.id for p in snap.members if p.squad=='first_team']+[self.person])
        self.mid.form(ids,expected_revision=snap.revision)
        with closing(self.db.connect()) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM roster_memberships WHERE agency_id='ador' AND career_status='first_team'").fetchone()[0],5)
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
    def test_embedded_market_ui_bid_and_duration(self):
        self.open();self.vacancy();self.vacancy('cube');self.applications(('ador','cube'));self.day(310)
        with closing(self.db.connect()) as c,c:
            c.execute("INSERT INTO midseason_auctions VALUES(2,?,'cube',60000000,1,'ador',0,'open','')",(self.person,))
        from idol_manager.ui.market_page import MarketPage
        from idol_manager.ui.thumbnails import ThumbnailCache
        from idol_manager.ui.theme import STYLE
        from PySide6.QtCore import Qt
        photos=ThumbnailCache(ROOT,Path(self.temp.name)/'market_thumbnails',database=self.db)
        page=MarketPage(self.svc,photos);page.setStyleSheet(STYLE);page.resize(1500,950);page.show()
        page.tabs.setCurrentWidget(page.midseason_tab);self.app.processEvents();w=page.midseason_tab
        row=next(i for i in range(w.table.rowCount()) if w.table.item(i,0).data(Qt.ItemDataRole.UserRole)==self.person)
        w.table.setCurrentCell(row,0);w.table.selectRow(row);w.amount.setValue(8000);w.duration.setValue(2)
        self.assertTrue(w.bid.isEnabled())
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):w.bid.click()
        a=self.mid.state()['auctions'][0]
        self.assertEqual((a['annual'],a['duration'],a['winner']),(80000000,2,'ador'))
        page.grab().save(str(ROOT/'reports/midseason_market/market_auction.png'))
        page.close();self.app.processEvents()
    def test_calendar_cutoff_and_full_maintenance_week(self):
        # Isolated calendar fixture: resolved first-half fixtures, no real save.
        with closing(self.db.connect()) as c,c:
            self.svc.calendar._ensure_season(c,2)
            c.execute("UPDATE scheduled_matches SET status='completed' WHERE season=2 AND week<=12")
            c.execute("UPDATE special_events SET status='completed' WHERE season=2 AND week<=12")
            age=c.execute('SELECT age FROM idols WHERE person_id=?',(self.person,)).fetchone()[0]
        d=self.svc.calendar.advance_day(expected_absolute_day=307)
        self.assertEqual(d.absolute_day,308);self.assertTrue(d.is_maintenance)
        with closing(self.db.connect()) as c:
            self.assertEqual(c.execute('SELECT age FROM midseason_players WHERE person_id=?',(self.person,)).fetchone()[0],age)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(self.person,)).fetchone()[0],age+1)
        for day in range(308,314):self.svc.calendar.advance_day(expected_absolute_day=day)
        snap=self.svc.squads.snapshot()
        self.mid.form(tuple(p.id for p in snap.members if p.squad=='first_team'),expected_revision=snap.revision)
        d=self.svc.calendar.advance_day(expected_absolute_day=314)
        self.assertEqual((d.absolute_day,d.week,d.is_regular),(315,13,True))
        with closing(self.db.connect()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM midseason_windows').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT age FROM idols WHERE person_id=?',(self.person,)).fetchone()[0],age+1)
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())


if __name__=='__main__':unittest.main()
