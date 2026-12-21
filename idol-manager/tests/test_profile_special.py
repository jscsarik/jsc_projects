from contextlib import closing
from pathlib import Path
import tempfile,unittest
from idol_manager.database import Database
from idol_manager.special_service import SpecialService
from idol_manager.profile_service import ProfileService
from tests import test_special_service as fixture


class SpecialProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):fixture.SpecialServiceTests.setUpClass.__func__(cls)
    def test_real_special_judgments_and_second_team_excluded_from_growth(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'profile.sqlite3';fixture.fixture.copy_db(self.template,path)
            db=Database(path);special=SpecialService(db,seed_factory=lambda:1827)
            # The retained fixture stops at old day 27; the current calendar's
            # first special Sunday includes the season-preparation week.
            from idol_manager.calendar_service import CalendarService
            from idol_manager.match_service import MatchService
            from unittest.mock import patch
            calendar=CalendarService(db);matches=MatchService(db,seed_factory=lambda:73)
            event_info=special.events()[0];due=db.regular_day(event_info['season'],event_info['week'],6)
            with patch('idol_manager.conditions.injury_probability',return_value=0),patch('idol_manager.match_service.injury_probability',return_value=0):
                while calendar.state().date.absolute_day<due:
                    for match in matches.fixtures():matches.play(match.id)
                    calendar.advance_day(expected_absolute_day=calendar.state().date.absolute_day)
            event=special.events()[0]['id'];special.start(event)
            for stage in ('upper','lower','final'):special.play(next(r['id'] for r in special.state(event)['rounds'] if r['stage']==stage))
            with closing(db.connect()) as c:
                people=[r[0] for r in c.execute('SELECT DISTINCT person_id FROM special_player_stats')];before=list(c.iterdump())
            profiles=ProfileService(db)
            for person in people:
                data=profiles.get(person);records=[r for r in data['matches'] if r['kind']=='special']
                self.assertTrue(records)
                with closing(db.connect()) as c:
                    count=c.execute("SELECT COUNT(*) FROM special_judgments WHERE person_id=? AND phase IN ('main','support')",(person,)).fetchone()[0]
                self.assertEqual(sum(e['attempts'] for r in records for e in r['judgments'] if e['phase'] in ('main','support')),count)
                for r in records:
                    if not r['growth_eligible']:
                        self.assertEqual(sum(e['growth_attempts'] for e in profiles.statistics([r])['abilities']),0)
            with closing(db.connect()) as c:self.assertEqual(before,list(c.iterdump()))
