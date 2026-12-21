"""Postseason roster/growth/title rules, exclusively disposable 30-week saves."""
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import json,sqlite3,unittest,hashlib
from tests import test_season30 as fixture
from tests.test_match_ui import copy_db
from idol_manager.config import ROOT,SKILLS
from idol_manager.service import GameService
from idol_manager.database import Database
from idol_manager.finals_service import FinalsService
from idol_manager.match_types import MatchError,UnresolvedMatch
from idol_manager.development_service import capture_day
from idol_manager.postseason_operations import status_at,consecutive_appearances,appearance_history,ring_history


class PostseasonOperationTests(unittest.TestCase):
    setUpClass=classmethod(fixture.Season30Tests.setUpClass.__func__)
    def setUp(self):
        fixture.Season30Tests.setUp(self)
        self.service=GameService(ROOT,self.path);self.db=self.service.database;self.service.finals.seed_factory=lambda:82
        self.agencies=[a.id for a in self.service.agencies()];self.agencies.remove('ador');self.agencies.insert(2,'ador')
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE game_clock SET absolute_day=182');c.execute('UPDATE player_conditions SET injured=0')
            c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json) VALUES(1,'seeded','{}','[]',?)",(json.dumps(self.agencies),))
            FinalsService._series(c,1,1,self.agencies[2],self.agencies[3])
    def rows(self,sql,args=()):
        with closing(self.db.connect()) as c:return [tuple(r) for r in c.execute(sql,args)]
    def day(self,day):
        with closing(self.db.connect()) as c,c:c.execute('UPDATE game_clock SET absolute_day=?',(day,))
    def roster(self):return self.rows('SELECT * FROM roster_memberships ORDER BY person_id')
    def people(self,agency='ador',role=None):return [r[0] for r in self.rows('SELECT person_id FROM roster_memberships WHERE agency_id=?'+(' AND career_status=?' if role else " AND career_status IN ('first_team','second_team')")+' ORDER BY person_id',(agency,role) if role else (agency,))]
    def strong(self,agency='ador'):
        with closing(self.db.connect()) as c,c:
            c.execute('UPDATE abilities SET potential=100')
            c.execute('UPDATE abilities SET value=CASE WHEN person_id IN (SELECT person_id FROM roster_memberships WHERE agency_id=?) THEN 100 ELSE 0 END',(agency,))
            c.execute('UPDATE idols SET average=(SELECT AVG(value) FROM abilities WHERE person_id=idols.person_id)')
    def next_game(self,agency=None,season=1,required=None):
        row=next(r for r in self.service.finals.rows(today_only=False,season=season) if r['status']!='completed' and (agency is None or agency in json.loads(r['agencies_json'])))
        if required:
            with closing(self.db.connect()) as c,c:
                contents=json.loads(c.execute('SELECT rules_json FROM season_schedules WHERE season=?',(season,)).fetchone()[0])['contents']
                content=next(x for x in contents if x['participants_min']<=required<=x['participants_max'])
                c.execute('UPDATE final_contests SET required=?,content_json=? WHERE id=?',(required,json.dumps(content),row['id']))
            row=dict(row,required=required,content_json=json.dumps(content))
        return row
    def play(self,row,lineups=None):
        self.day(row['absolute_day']);return self.service.finals.play(row['id'],lineups=lineups)
    def grow(self,start):
        with closing(self.db.connect()) as c,c:
            for day in range(start,start+7):capture_day(c,day)
            c.execute('UPDATE game_clock SET absolute_day=?',(start+7,))
        self.service.development.settle_current()
        return self.rows("SELECT r.person_id,r.role,r.deltas_json,r.reasons_json,r.facts_json FROM development_results r JOIN development_settlements s ON s.id=r.settlement_id WHERE s.absolute_day=? AND s.kind='growth'",(start+7,))
    def finish(self,season=1,required=None):
        while not self.service.finals.season_state(season)['champion_id']:
            self.play(self.next_game(season=season,required=required))
        return self.service.finals.season_state(season)['champion_id']

    def test_nonqualifiers_all_pros_train_alive_seconds_stop_and_trainees_unchanged(self):
        nonqualified=self.agencies[4];trainee=next(r[0] for r in self.rows("SELECT person_id FROM roster_memberships WHERE career_status='unassigned'"))
        with closing(self.db.connect()) as c,c:c.execute("UPDATE roster_memberships SET agency_id=?,career_status='trainee' WHERE person_id=?",(nonqualified,trainee))
        before=self.roster();results=self.grow(182);by_id={r[0]:r for r in results}
        for agency in self.agencies[4:]:
            for person in self.people(agency):self.assertEqual(by_id[person][1],'second_team');self.assertIn('postseason_temporary_training',by_id[person][3])
        for agency in self.agencies[:4]:
            for person in self.people(agency,'second_team'):
                self.assertEqual(json.loads(by_id[person][2]),[0]*8)
                self.assertIn('postseason_alive_training_blocked',by_id[person][3])
                self.assertEqual(self.rows('SELECT COUNT(*) FROM development_trials WHERE person_id=?',(person,)),[(0,)])
        self.assertEqual(by_id[trainee][1],'trainee')
        self.assertEqual(self.roster(),before)
        self.assertEqual(self.rows('SELECT COUNT(*) FROM abilities WHERE value>potential OR value<0 OR potential>100'),[(0,)])
        with closing(self.db.connect()) as c:before=list(c.iterdump())
        self.service.development.settle_current()
        with closing(self.db.connect()) as c:self.assertEqual(before,list(c.iterdump()))

    def test_elimination_date_and_round_two_training_are_not_retroactive(self):
        self.strong();self.grow(175)  # The prior regular week retains its own rules.
        row=self.next_game('ador');self.play(row);self.play(self.next_game('ador'))
        loser=self.agencies[3]
        with closing(self.db.connect()) as c:
            self.assertEqual(status_at(c,1,loser,184)['status'],'alive')
            self.assertEqual(status_at(c,1,loser,185)['status'],'eliminated')
            self.assertEqual(status_at(c,1,self.agencies[0],195)['status'],'alive')
        results=self.grow(182);by_id={r[0]:r for r in results}
        self.assertTrue(all(by_id[p][1]=='second_team' for p in self.people(loser)))
        self.play(self.next_game('ador'));self.play(self.next_game('ador'))
        second_loser=self.agencies[1]
        with closing(self.db.connect()) as c:
            self.assertEqual(status_at(c,1,second_loser,191)['status'],'alive')
            self.assertEqual(status_at(c,1,second_loser,192)['status'],'eliminated')
        self.assertTrue(all(r[1]=='second_team' for r in self.grow(189) if r[0] in self.people(second_loser)))

    def test_all_pro_options_cross_round_two_consecutive_block_then_rest_reset(self):
        self.strong();before=self.roster();chosen=tuple(self.people('ador','first_team'))
        for _ in range(2):self.play(self.next_game('ador',required=5),{'ador':chosen})
        third=self.next_game('ador',required=5);self.assertEqual(third['round_number'],2);self.day(third['absolute_day'])
        options,count,_=self.service.finals.selection(third['id']);by_id={p['player'].id:p for p in options}
        self.assertEqual((len(options),count),(16,5));self.assertTrue(all(not by_id[p]['available'] for p in chosen))
        self.assertTrue(all('2경기 연속' in by_id[p]['unavailable_reason'] for p in chosen))
        self.assertTrue(any(p['available'] and p['squad']=='second_team' for p in options))
        with self.assertRaisesRegex(MatchError,'연속 출전 제한'):self.service.finals.play(third['id'],lineups={'ador':chosen})
        rested=tuple(p['player'].id for p in options if p['available'])[:5];self.play(third,{'ador':rested})
        fourth=self.next_game('ador');self.day(fourth['absolute_day'])
        with closing(self.db.connect()) as c:
            runs=consecutive_appearances(c,1,'ador',fourth['absolute_day']);self.assertTrue(all(runs[p]==0 for p in chosen))
            history=appearance_history(c,chosen[0],season=1,agency='ador',before_day=fourth['absolute_day'])
            self.assertEqual([r['appeared'] for r in history],[True,True,False]);self.assertEqual([r['streak'] for r in history],[1,2,0])
        self.assertEqual(before,self.roster())
        reloaded=GameService(ROOT,self.path)
        self.assertTrue(all(o['available'] for o in reloaded.finals.selection(fourth['id'])[0] if o['player'].id in chosen))

    def test_ai_obeys_rotation_and_never_moves_actual_squads(self):
        before=self.roster();self.finish()
        with closing(self.db.connect()) as c:
            for agency in self.agencies[:4]:
                for person in self.people(agency):
                    history=appearance_history(c,person,season=1,agency=agency)
                    self.assertTrue(all(r['streak']<=2 for r in history))
        self.assertEqual(before,self.roster())

    def test_shortage_blocks_without_fake_forfeit_or_prepared_input(self):
        self.strong();chosen=tuple(self.people('ador','first_team'))
        for _ in range(2):self.play(self.next_game('ador',required=5),{'ador':chosen})
        row=self.next_game('ador',required=5);self.day(row['absolute_day'])
        with closing(self.db.connect()) as c,c:
            c.execute("UPDATE roster_memberships SET agency_id=NULL,career_status='fa' WHERE agency_id='ador' AND career_status='second_team'")
        before=self.rows('SELECT * FROM final_contests ORDER BY id')
        with self.assertRaisesRegex(UnresolvedMatch,'인원이 부족'):self.service.finals.play(row['id'])
        self.assertEqual(before,self.rows('SELECT * FROM final_contests ORDER BY id'))

    def test_existing_under_strength_exception_kept_without_ignoring_rotation(self):
        self.strong();chosen=tuple(self.people('ador','first_team'))
        for _ in range(2):self.play(self.next_game('ador',required=5),{'ador':chosen})
        row=self.next_game('ador',required=5);self.day(row['absolute_day']);keep=self.people('ador','second_team')[:2]
        with closing(self.db.connect()) as c,c:
            c.executemany("UPDATE roster_memberships SET agency_id=NULL,career_status='fa' WHERE person_id=?",[(p,) for p in self.people('ador','second_team') if p not in keep])
        options,count,_=self.service.finals.selection(row['id']);self.assertEqual(count,2)
        result=self.service.finals.play(row['id'])
        self.assertEqual({p['person_id'] for p in result['summary']['players'] if p['agency_id']=='ador'},set(keep))
        self.assertTrue(all(not o['available'] for o in options if o['player'].id in chosen))

    def test_focus_training_survivor_blocked_no_spend_but_eliminated_second_eligible(self):
        self.day(183);person=self.people('ador','second_team')[0];cash=self.rows("SELECT funds_krw FROM agencies WHERE id='ador'")
        with self.assertRaisesRegex(ValueError,'생존'):self.service.training.save('ador',{person:'vocal'},confirm=True,expected_revision=0)
        self.assertEqual(cash,self.rows("SELECT funds_krw FROM agencies WHERE id='ador'"))
        agency=self.agencies[4];person=self.people(agency,'second_team')[0]
        self.service.training.save(agency,{person:'vocal'},confirm=True,expected_revision=0)
        self.assertTrue(self.service.training.state(agency)['confirmed'])

    def test_ring_recipients_no_trainees_no_runnerup_and_permanent_on_transfer(self):
        trainee=next(r[0] for r in self.rows("SELECT person_id FROM roster_memberships WHERE career_status='unassigned'"))
        with closing(self.db.connect()) as c,c:c.execute("UPDATE roster_memberships SET agency_id='ador',career_status='trainee' WHERE person_id=?",(trainee,))
        self.strong();champion=self.finish(required=1);self.assertEqual(champion,'ador');recipients=set(self.people(champion))
        self.assertEqual({r[0] for r in self.rows('SELECT person_id FROM championship_rings')},recipients);self.assertNotIn(trainee,recipients)
        played={p['person_id'] for (text,) in self.rows("SELECT result_json FROM final_contests WHERE status='completed'") for p in json.loads(text).get('players',[])}
        self.assertTrue(recipients-played);self.assertTrue((recipients-played)<={r[0] for r in self.rows('SELECT person_id FROM championship_rings')})
        self.assertEqual(self.rows('SELECT recipient_count FROM championship_ring_awards'),[(16,)])
        person=self.people(champion,'second_team')[0];destination=self.agencies[0];vacancy=self.people(destination,'second_team')[0]
        from idol_manager.market_service import _move
        with closing(self.db.connect()) as c,c:
            _move(c,vacancy,None,'fa','release');_move(c,person,destination,'second_team','trade')
        restored=GameService(ROOT,self.path)
        rings=restored.profiles.get(person)['championship_rings'];self.assertEqual(len(rings),1);self.assertEqual(rings[0]['agency_id'],champion)
        with closing(self.db.connect()) as c,c:_move(c,person,None,'retired','retire')
        self.assertEqual(restored.profiles.get(person)['championship_rings'],rings)
        with closing(self.db.connect()) as c:
            for sql in ('DELETE FROM championship_rings WHERE person_id=?','UPDATE championship_rings SET season=99 WHERE person_id=?'):
                with self.assertRaises(sqlite3.IntegrityError):c.execute(sql,(person,))
            with self.assertRaises(sqlite3.IntegrityError):c.execute('INSERT OR REPLACE INTO championship_rings VALUES (?,1)',(person,))

    def test_award_retry_atomic_failure_and_duplicate_resume(self):
        self.strong()
        while True:
            row=self.next_game('ador');series=self.rows('SELECT winner_id FROM final_series WHERE season=1 AND round_number=3')
            if row['round_number']==3 and row['game_number']==2:break
            self.play(row)
        self.day(row['absolute_day'])
        with patch('idol_manager.finance_service.close_season',side_effect=RuntimeError('simulated commit failure')):
            with self.assertRaisesRegex(RuntimeError,'simulated'):self.service.finals.play(row['id'])
        self.assertEqual(self.rows('SELECT COUNT(*) FROM championship_rings'),[(0,)])
        self.assertEqual(self.rows('SELECT champion_id FROM season_finals'),[(None,)])
        self.assertEqual(self.rows('SELECT status FROM final_contests WHERE id=?',(row['id'],)),[('prepared',)])
        self.service.finals.play(row['id']);before=self.rows('SELECT * FROM championship_rings ORDER BY person_id')
        for _ in range(3):self.service.finals.play(row['id'])
        self.assertEqual(before,self.rows('SELECT * FROM championship_rings ORDER BY person_id'))

    def test_three_seasons_rings_accumulate_without_db_reset(self):
        self.strong();person=self.people('ador')[0]
        for season in range(1,4):
            if season>1:
                self.day((season-1)*210+182)
                with closing(self.db.connect()) as c,c:
                    self.service.calendar._ensure_season(c,season)
                    c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json,final_order_json) VALUES(?,'seeded','{}','[]',?)",(season,json.dumps(self.agencies)))
                    FinalsService._series(c,season,1,self.agencies[2],self.agencies[3])
            self.finish(season)
            with closing(self.db.connect()) as c:self.assertEqual(len(ring_history(c,person)),season)
        self.assertEqual(self.rows('SELECT COUNT(*) FROM championship_ring_awards'),[(3,)])
        self.assertEqual(self.rows('PRAGMA integrity_check'),[('ok',)]);self.assertEqual(self.rows('PRAGMA foreign_key_check'),[])

    def test_db31_migration_preserves_every_old_row_and_never_backfills_current_roster(self):
        self.finish();path=self.path.parent/'legacy31.sqlite3';copy_db(self.path,path)
        from tests.migration_fixtures import historical_copy,assert_preserved
        historical_copy(path,path,31)
        with closing(sqlite3.connect(path)) as c,c:
            names=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            before={t:sorted(repr(tuple(r)) for r in c.execute('SELECT * FROM "'+t+'"')) for t in names}
        migrated=Database(path);self.assertTrue(migrated.last_backup_path.exists())
        with closing(migrated.connect()) as c:
            assert_preserved(self,migrated.last_backup_path,migrated)
            self.assertEqual(c.execute('SELECT status,recipient_count FROM championship_ring_awards').fetchone()[:],('legacy_unknown',0))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM championship_rings').fetchone()[0],0)
            from idol_manager.migrations import SCHEMA_VERSION
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
        with closing(migrated.connect()) as c:before=list(c.iterdump())
        GameService(ROOT,path).profiles.get(self.people(self.service.finals.season_state()['champion_id'])[0])
        with closing(migrated.connect()) as c:self.assertEqual(before,list(c.iterdump()))

    def test_prepared_db31_snapshot_resumes_without_rerolling_then_new_games_enforce_rotation(self):
        self.strong();chosen=tuple(self.people('ador','first_team'))
        for _ in range(2):self.play(self.next_game('ador',required=5),{'ador':chosen})
        row=self.next_game('ador',required=5);self.day(row['absolute_day']);path=self.path.parent/'prepared31.sqlite3';copy_db(self.path,path)
        from tests.migration_fixtures import historical_copy
        historical_copy(path,path,31)
        old=object.__new__(Database);old.path=path;api=FinalsService(old,seed_factory=lambda:82)
        with patch('idol_manager.finals_service.calculate_match',side_effect=RuntimeError('stop after preparation')):
            with self.assertRaisesRegex(RuntimeError,'stop after preparation'):api.play(row['id'],lineups={'ador':chosen})
        with closing(old.connect()) as c:
            frozen=tuple(c.execute('SELECT input_json,condition_json,seed FROM final_contests WHERE id=?',(row['id'],)).fetchone())
        migrated=Database(path);resumed=FinalsService(migrated)
        options,count,fixed=resumed.selection(row['id']);self.assertEqual(set(fixed),set(chosen));self.assertEqual(count,5)
        self.assertTrue(all(o['available'] for o in options if o['player'].id in chosen))
        resumed.play(row['id'])
        with closing(migrated.connect()) as c:self.assertEqual(tuple(c.execute('SELECT input_json,condition_json,seed FROM final_contests WHERE id=?',(row['id'],)).fetchone()),frozen)

    def test_public_pro_pool_preserves_franchise_and_never_reads_pa(self):
        from idol_manager.postseason_operations import public_pros
        person=self.people('ador','second_team')[0]
        with closing(self.db.connect()) as c,patch('idol_manager.franchise.eligible',return_value={person}):
            c.set_authorizer(lambda action,table,col,*_:sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and ((table,col)==('abilities','potential') or (table,col)==('idols','archetype')) else sqlite3.SQLITE_OK)
            pool=public_pros(c,'ador')
        self.assertEqual({p.id for p in pool if p.franchise},{person});self.assertEqual(len(pool),16)


if __name__=='__main__':unittest.main()
