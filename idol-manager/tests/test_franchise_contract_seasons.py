"""Franchise is three contract seasons, not three renewals or appearance points."""
import os,json,sqlite3,unittest
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from pathlib import Path
from contextlib import closing
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from tests import test_season32 as fixture
from idol_manager.franchise import eligible,contract_service,display_name
from idol_manager.market_service import _new_contract,_move,active_contract,_close
from idol_manager.game_clock import season_start
from idol_manager.ui.battle_view import BattleView
from idol_manager.ui.postseason_effects import FestivalBattleView
from idol_manager.ui.territory_view import marked_name
from idol_manager.ui.thumbnails import ThumbnailCache
from idol_manager.config import ROOT

class FranchiseContractSeasonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        fixture.Season32Tests.setUpClass.__func__(cls)
    setUp=fixture.Season32Tests.setUp
    rows=fixture.Season32Tests.rows;day=fixture.Season32Tests.day
    def person(self,role='second_team'):
        return self.rows("SELECT r.person_id FROM roster_memberships r WHERE agency_id='ador' AND career_status=? AND NOT EXISTS(SELECT 1 FROM squad_leaders l WHERE l.person_id=r.person_id) ORDER BY person_id LIMIT 1",(role,))[0][0]
    def renew(self,person,season,duration=1):
        with closing(self.db.connect()) as c:day=season_start(c,season)+203
        self.day(day)
        with self.service.market.write() as c:return dict(_new_contract(c,person,'ador',30000000,duration,'pro',renew=True))
    def facts(self,person):
        with closing(self.db.connect()) as c:return contract_service(c,'ador').get(person,{})
    def games(self,person,season,count=10,agency='ador'):
        """Minimal committed regular-match records; no judgments are fabricated as gameplay."""
        from idol_manager.game_clock import regular_day_for
        with self.service.market.write() as c:
            self.service.calendar._ensure_season(c,season)
            rows=c.execute('''SELECT m.id,m.content_id,m.week,m.weekday FROM scheduled_matches m
                JOIN match_participants p ON p.match_id=m.id WHERE m.season=? AND p.agency_id=?
                AND NOT EXISTS(SELECT 1 FROM match_player_stats x WHERE x.match_id=m.id AND x.person_id=? AND x.agency_id!=?)
                ORDER BY m.match_order LIMIT ?''',(season,agency,person,agency,count)).fetchall()
            for identity,content,week,weekday in rows:
                opponent=c.execute('SELECT agency_id FROM match_participants WHERE match_id=? AND agency_id!=?',(identity,agency)).fetchone()[0]
                c.execute("INSERT OR IGNORE INTO match_results(match_id,resolution,winner_id,loser_id,summary_json) VALUES(?,'normal',?,?,'{}')",(identity,agency,opponent))
                for team,outcome,score in ((agency,'win',30),(opponent,'loss',20)):
                    c.execute('INSERT OR IGNORE INTO match_team_stats VALUES(?,?,?,0,?,?,?,0)',(identity,team,score,score,outcome,int(outcome=='win')))
                c.execute("INSERT OR IGNORE INTO match_player_stats VALUES(?,?,?,?,60,30,30,30,30,0,0,0,0,0.5,0.5,'win',0,0)",(identity,person,agency,content))
                c.execute("UPDATE scheduled_matches SET status='completed' WHERE id=?",(identity,))
                day=regular_day_for(c,season,week,weekday)
                c.execute('UPDATE game_clock SET absolute_day=MAX(absolute_day,?)',(day,))
    def test_first_season_plus_two_renewals_qualifies_in_third_not_fourth(self):
        person=self.person();self.renew(person,1)
        self.day(224);self.assertEqual(self.facts(person)['seasons'],2);self.assertFalse(self.facts(person)['eligible'])
        self.renew(person,2)
        self.assertEqual(self.facts(person)['seasons'],2);self.assertFalse(self.facts(person)['eligible'])
        self.day(448)
        for season in (1,2,3):self.games(person,season)
        facts=self.facts(person)
        self.assertEqual((facts['seasons'],facts['renewal_count']),(3,2));self.assertTrue(facts['eligible'])
        self.assertEqual(self.rows('SELECT COUNT(*) FROM match_player_stats WHERE person_id=?',(person,)),[(30,)])
        identity=self.service.profiles.get(person)['identity']
        self.assertTrue(identity['franchise']);self.assertTrue(identity['display_name'].endswith(' ♥'))
        self.assertEqual(display_name('서윤',False),'서윤');self.assertEqual(display_name('서윤',True),'서윤 ♥')
    def test_explorer_franchise_filter_combines_with_agency_name_and_is_read_only(self):
        from idol_manager.ui.profile_explorer import ProfileExplorer
        from tests.test_retirement_explorer import Photos
        person=self.person();self.renew(person,1);self.renew(person,2);self.day(448)
        for season in (1,2,3):self.games(person,season)
        with closing(self.db.connect()) as c:before=tuple(c.iterdump())
        rows=self.service.profiles.search(role='franchise')
        self.assertEqual({r['id'] for r in rows},{person})
        self.assertEqual(rows[0]['role'],'second_team')
        self.assertEqual({r['id'] for r in self.service.profiles.search(role='franchise',agency='ador',name=rows[0]['name'])},{person})
        self.assertEqual(self.service.profiles.search(role='franchise',agency='jyp'),())
        self.assertEqual(self.service.profiles.search(role='franchise',name='존재하지않는이름'),())
        photos=Photos();page=ProfileExplorer(self.service,photos);self.addCleanup(page.close)
        page.resize(1500,800);page.show()
        page.role.setCurrentIndex(page.role.findData('franchise'));QTest.qWait(80)
        self.assertEqual({r['id'] for r in page.rows},{person})
        self.assertEqual(page.role.currentText(),'프랜차이즈 ♥')
        page.agency.setCurrentIndex(page.agency.findData('jyp'))
        self.assertEqual(page.table.rowCount(),0)
        page.agency.setCurrentIndex(page.agency.findData('ador'))
        self.assertEqual(page.table.rowCount(),1)
        page.search.setText('존재하지않는이름');QTest.qWait(220)
        self.assertEqual(page.table.rowCount(),0)
        page.search.clear();QTest.qWait(220)
        self.assertEqual(page.table.rowCount(),1)
        page.role.setCurrentIndex(page.role.findData(None))
        self.assertGreater(page.table.rowCount(),1)
        with closing(self.db.connect()) as c:self.assertEqual(tuple(c.iterdump()),before)
    def test_two_year_initial_contract_needs_only_one_renewal_for_third_season(self):
        person=self.person();self.day(7)
        with self.service.market.write() as c:_new_contract(c,person,'ador',30000000,2,'pro')
        self.renew(person,2);self.day(448)
        for season in (1,2,3):self.games(person,season)
        facts=self.facts(person);self.assertTrue(facts['eligible']);self.assertEqual(facts['renewal_count'],1)
    def test_old_points_and_three_year_unrenewed_contract_cannot_grant_status(self):
        person=self.person();self.day(7)
        with self.service.market.write() as c:
            contract=_new_contract(c,person,'ador',30000000,3,'pro')
            stint=c.execute('SELECT id FROM franchise_stints WHERE person_id=? AND ended_day IS NULL',(person,)).fetchone()[0]
            c.executemany('INSERT OR IGNORE INTO franchise_seasons VALUES(?,?,?,?,?)',[(stint,s,2,1,s*224-1) for s in (1,2,3)])
        self.day(448)
        self.assertEqual(self.facts(person)['seasons'],3);self.assertFalse(self.facts(person)['eligible'])
    def test_redraft_same_agency_resets_chain_even_when_team_name_matches(self):
        person=self.person();self.day(210)
        with self.service.market.write() as c:
            old=active_contract(c,person);_close(c,old,210);_move(c,person,None,'fa','expiry',old)
        self.day(211)
        with self.service.market.write() as c:
            contract=_new_contract(c,person,'ador',30000000,2,'pro');_move(c,person,'ador','second_team','draft',contract)
        self.day(448);self.assertFalse(self.facts(person)['eligible']);self.assertEqual(self.facts(person)['seasons'],2)
        self.renew(person,3);self.day(672)
        for season in (2,3,4):self.games(person,season)
        self.assertTrue(self.facts(person)['eligible']);self.assertEqual(self.facts(person)['first_season'],2)
    def test_transfer_does_not_inherit_previous_club_seasons(self):
        person=self.person();self.day(7)
        with self.service.market.write() as c:_new_contract(c,person,'ador',30000000,2,'pro')
        self.day(240)
        with self.service.market.write() as c:
            outgoing=c.execute("SELECT r.person_id FROM roster_memberships r WHERE agency_id='jyp' AND career_status='second_team' AND NOT EXISTS(SELECT 1 FROM squad_leaders l WHERE l.person_id=r.person_id) LIMIT 1").fetchone()[0]
            _close(c,active_contract(c,outgoing),240);_move(c,outgoing,None,'fa','release')
            old=dict(active_contract(c,person));contract=_new_contract(c,person,'jyp',0,1,'pro',inherit=old);_move(c,person,'jyp','second_team','trade',contract)
        self.day(427)
        with self.service.market.write() as c:_new_contract(c,person,'jyp',30000000,1,'pro',renew=True)
        self.day(448)
        with closing(self.db.connect()) as c:
            facts=contract_service(c,'jyp')[person];self.assertEqual(facts['seasons'],2);self.assertFalse(facts['eligible']);self.assertNotIn(person,eligible(c,'ador'))
    def test_compressed_original_club_renewal_after_expiry_keeps_three_seasons(self):
        person=self.person();self.day(7)
        with self.service.market.write() as c:
            c.execute("UPDATE season_calendar SET legacy_seasons=0,policy='new_world_210' WHERE id=1")
        with self.service.market.write() as c:_new_contract(c,person,'ador',30000000,1,'pro')
        self.day(208)
        with self.service.market.write() as c:_move(c,person,None,'fa','expiry',c.execute('SELECT * FROM finance_contracts WHERE person_id=? ORDER BY start_day DESC,rowid DESC LIMIT 1',(person,)).fetchone())
        self.day(209)
        with self.service.market.write() as c:
            contract=_new_contract(c,person,'ador',30000000,1,'pro',renew=True);_move(c,person,'ador','second_team','renew',contract)
        self.renew(person,2);self.day(420)
        for season in (1,2,3):self.games(person,season)
        self.assertTrue(self.facts(person)['eligible']);self.assertEqual(self.facts(person)['seasons'],3)
    def test_gap_in_contract_seasons_is_not_continuous_and_lookup_is_read_only(self):
        person=self.person();self.renew(person,2);self.day(448)
        with closing(self.db.connect()) as c:
            before=list(c.iterdump());self.assertNotIn(person,eligible(c));self.assertEqual(before,list(c.iterdump()))
    def test_nine_regular_games_fail_tenth_completed_game_qualifies(self):
        person=self.person();self.renew(person,1);self.renew(person,2);self.day(448)
        self.games(person,1);self.games(person,2);self.games(person,3,9)
        self.assertFalse(self.facts(person)['eligible']);self.assertEqual(self.facts(person)['regular_appearances'][3],9)
        self.games(person,3,10)
        facts=self.facts(person);self.assertTrue(facts['eligible']);self.assertEqual(facts['earned_season'],3)
        with closing(self.db.connect()) as c,c:
            last=c.execute('SELECT m.id FROM scheduled_matches m JOIN match_player_stats p ON p.match_id=m.id WHERE p.person_id=? AND m.season=3 ORDER BY m.match_order DESC LIMIT 1',(person,)).fetchone()[0]
            c.execute("UPDATE scheduled_matches SET status='scheduled' WHERE id=?",(last,))
            self.assertNotIn(person,eligible(c))
            c.execute("UPDATE scheduled_matches SET status='completed' WHERE id=?",(last,))
            self.assertIn(person,eligible(c))
    def test_no_summing_bad_season_and_later_three_season_run_can_qualify(self):
        person=self.person();self.renew(person,1);self.renew(person,2);self.day(448)
        self.games(person,1,9);self.games(person,2,20);self.games(person,3,20)
        self.assertFalse(self.facts(person)['eligible'])
        self.renew(person,3);self.day(672);self.games(person,4,10)
        self.assertTrue(self.facts(person)['eligible']);self.assertEqual(self.facts(person)['earned_season'],4)
    def test_earned_status_survives_next_season_zero_games_same_renewal_chain(self):
        person=self.person();self.renew(person,1);self.renew(person,2);self.day(448)
        for season in (1,2,3):self.games(person,season)
        self.renew(person,3);self.day(672)
        facts=self.facts(person);self.assertTrue(facts['eligible']);self.assertEqual(facts['regular_appearances'][4],0);self.assertEqual(facts['earned_season'],3)
        from idol_manager.service import GameService
        restored=GameService(self.root,self.path)
        with closing(restored.database.connect()) as c:self.assertIn(person,eligible(c,'ador'))
    def test_other_agency_regular_games_do_not_fill_ten_game_requirement(self):
        person=self.person();self.renew(person,1);self.renew(person,2);self.day(448)
        self.games(person,1);self.games(person,2,9);self.games(person,2,10,'jyp');self.games(person,3)
        self.assertEqual(self.facts(person)['regular_appearances'][2],9);self.assertFalse(self.facts(person)['eligible'])
    def test_postseason_and_special_tables_are_not_counted(self):
        person=self.person();self.renew(person,1);self.renew(person,2);self.day(448)
        self.games(person,1);self.games(person,2);self.games(person,3,9)
        with closing(self.db.connect()) as c,c:
            day=c.execute('SELECT absolute_day FROM game_clock').fetchone()[0]
            c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json) VALUES(3,'seeded','{}','[]','[]')")
            c.execute("INSERT INTO final_contests(id,season,kind,round_number,game_number,absolute_day,agencies_json,content_json,required,status,result_json) VALUES('extra-post',3,'post',1,1,?,'[\"ador\",\"jyp\"]','{}',1,'completed',?)",(day,json.dumps({'players':[dict(person_id=person,agency_id='ador',base_attempts=60)]})))
            c.set_authorizer(lambda action,table,*_:sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and table in ('final_contests','special_player_stats','special_rounds') else sqlite3.SQLITE_OK)
            facts=contract_service(c,'ador')[person];self.assertEqual(facts['regular_appearances'][3],9);self.assertFalse(facts['eligible'])
    def test_regular_replay_uses_saved_franchise_flag_after_player_leaves(self):
        from idol_manager.ui.match_page import MatchPage
        from idol_manager.game_clock import regular_day_for
        person=self.person('first_team');self.renew(person,1);self.renew(person,2);self.day(448)
        for season in (1,2,3):self.games(person,season)
        self.service.calendar.ensure_current_schedule()
        with closing(self.db.connect()) as c:
            row=c.execute("SELECT m.id,m.week,m.weekday FROM scheduled_matches m JOIN match_participants p ON p.match_id=m.id WHERE m.season=3 AND p.agency_id='ador' AND m.status!='completed' AND m.participants_min=5 AND m.participants_max=5 ORDER BY m.match_order LIMIT 1").fetchone()
            identity,week,weekday=row;day=regular_day_for(c,3,week,weekday)
        self.day(day);self.service.calendar.ensure_current_schedule();result=self.service.matches.play(identity)
        with closing(self.db.connect()) as c,c:
            before=tuple(c.execute('SELECT r.input_json,m.summary_json FROM match_runs r JOIN match_results m ON m.match_id=r.match_id WHERE r.match_id=?',(identity,)).fetchone())
            _close(c,active_contract(c,person),day);c.execute('DELETE FROM squad_leaders WHERE person_id=?',(person,));_move(c,person,None,'fa','release')
            self.assertNotIn(person,eligible(c))
        photos=ThumbnailCache(self.root,Path(self.temp.name)/'saved-marker-cache');self.addCleanup(photos.close)
        page=MatchPage(self.service,photos);self.addCleanup(page.shutdown);self.addCleanup(page.close)
        page.selection=self.service.matches.selection(identity);page.names=self.service.matches.result_names(identity);page._configure_battle(result)
        self.assertTrue(page.battle.cards[person].person['franchise']);self.assertIn('♥',marked_name(page.battle.cards[person].person))
        with closing(self.db.connect()) as c:self.assertEqual(before,tuple(c.execute('SELECT r.input_json,m.summary_json FROM match_runs r JOIN match_results m ON m.match_id=r.match_id WHERE r.match_id=?',(identity,)).fetchone()))
    def test_native_five_person_leader_and_franchise_markers_and_festival_border(self):
        person=self.person();self.renew(person,1);self.renew(person,2);self.day(448)
        photos=ThumbnailCache(self.root,Path(self.temp.name)/'marker-cache');self.addCleanup(photos.close)
        people=[]
        with closing(self.db.connect()) as c:
            for club in ('ador','jyp'):
                for i,row in enumerate(c.execute('SELECT p.id,p.name,p.photo_path FROM people p JOIN roster_memberships r ON r.person_id=p.id WHERE r.agency_id=? AND r.career_status=\'first_team\' ORDER BY p.id',(club,))):
                    people.append(dict(id=row[0],name=row[1],photo_path=row[2],agency_id=club,leader=i==0,franchise=i in (0,1)))
        out=ROOT/'reports/franchise_ten_games_hearts_20261129';out.mkdir(exist_ok=True)
        for cls in (BattleView,FestivalBattleView):
            stage=cls(photos);stage.resize(1400,820);stage.configure('시즌 3 · 리더 ★ · 프랜차이즈 ♥',[('ador','ADOR'),('jyp','JYP')],people);stage.show();QTest.qWait(70)
            try:
                for p in people:
                    card=stage.cards[p['id']];label=marked_name(card.person)
                    self.assertEqual('♥' in label,p['franchise']);self.assertEqual('★' in label,p['leader']);self.assertNotIn('(프차)',label)
                stage.grab().save(str(out/(cls.__name__+'_markers.png')))
            finally:stage.close();stage.clear_animations();stage.deleteLater();self.app.processEvents()

if __name__=='__main__':unittest.main()
