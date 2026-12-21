"""Display-only debut season boundary. Actual days and records stay intact."""
import unittest
from contextlib import closing
from tests import test_profile_career_layout as fixture
from idol_manager.profile_biography import professional_entry_season
from idol_manager.game_clock import season_start

class DebutSeasonBoundary(unittest.TestCase):
    setUpClass=classmethod(fixture.ProfileCareerTests.setUpClass.__func__)
    setUp=fixture.ProfileCareerTests.setUp
    rows=fixture.ProfileCareerTests.rows;day=fixture.ProfileCareerTests.day;dump=fixture.ProfileCareerTests.dump
    person=fixture.ProfileCareerTests.person;candidate=fixture.ProfileCareerTests.candidate;start=fixture.ProfileCareerTests.start;data=fixture.ProfileCareerTests.data;team_rows=fixture.ProfileCareerTests.team_rows
    def test_regular_postseason_offseason_and_mixed_calendar_boundaries(self):
        for legacy in (0,3,1000000):
            with closing(self.db.connect()) as c,c:c.execute('UPDATE season_calendar SET legacy_seasons=?',(legacy,))
            with closing(self.db.connect()) as c:
                base=season_start(c,4)
                for offset,expected in ((0,4),(7,4),(91,4),(181,4),(182,5),(202,5),(203,5),(209,5)):
                    self.assertEqual(professional_entry_season(c,base+offset),expected,(legacy,offset))
    def test_season_four_offseason_debut_displays_five_without_changing_dates(self):
        person=self.candidate();self.start(person,'ador',637,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        self.start(person,'ador',833,kind='pro',role='second_team',reason='debut')
        self.day(845);before=self.dump();d=self.data(person)
        self.assertEqual(d['biography']['first_day'],833)
        self.assertEqual(d['contract']['start'],833)
        self.assertEqual(d['biography']['first_season'],5)
        self.assertEqual(d['trainee_debut_season'],5)
        self.assertEqual(dict(d['biography']['rows'])['프로 입단'],'시즌 5 · 프로 데뷔')
        debut=[r for r in d['career']['milestones'] if '최초 프로 데뷔' in r['title']]
        self.assertEqual([r['season'] for r in debut],[5])
        rows={r['season']:r for r in self.team_rows(person)}
        self.assertEqual(rows[4]['season_status'],'trainee');self.assertEqual(rows[5]['season_status'],'pro')
        self.assertNotIn('시즌 중 데뷔',rows[4]['status_text']);self.assertNotIn('시즌 중 데뷔',rows[5]['status_text'])
        self.assertEqual(self.rows('SELECT absolute_day FROM market_history WHERE person_id=? AND kind=\'debut\'',(person,)),[(833,)])
        self.assertEqual(before,self.dump())
    def test_postseason_debut_is_next_season_but_regular_debut_stays_current(self):
        person=self.candidate();self.start(person,'ador',7,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        self.day(182);self.service.market.release('ador',self.person(),'immediate',request_id='post-room')
        self.start(person,'ador',182,kind='pro',role='second_team',reason='debut')
        d=self.data(person);self.assertEqual(d['biography']['first_season'],2)
        self.assertEqual(d['biography']['first_day'],182)
        self.assertEqual([r['season_status'] for r in self.team_rows(person)],['trainee'])
    def test_windows_next_season_debut_labels_keep_actual_date(self):
        import os,subprocess,sys
        if os.environ.get('IDOL_DEBUT_BOUNDARY_UI_TEST')!='1':
            result=subprocess.run([sys.executable,'-m','unittest',self.id(),'-q'],env={**os.environ,'IDOL_DEBUT_BOUNDARY_UI_TEST':'1','QT_QPA_PLATFORM':'windows'},capture_output=True,text=True,errors='replace',timeout=90)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr);return
        from pathlib import Path
        from shiboken6 import isValid
        from PySide6.QtWidgets import QApplication
        from PySide6.QtTest import QTest
        from idol_manager.ui.profile_dialog import ProfileDialog
        from idol_manager.ui.thumbnails import ThumbnailCache
        from idol_manager.ui.theme import STYLE
        app=QApplication.instance() or QApplication([]);app.setStyleSheet(STYLE);self.assertEqual(app.platformName(),'windows')
        person=self.candidate();self.start(person,'ador',637,kind='free_trainee',role='trainee',reason='trainee',annual=0)
        self.start(person,'ador',833,kind='pro',role='second_team',reason='debut');self.day(845);before=self.dump()
        photos=ThumbnailCache(self.service.image_root,Path(self.temp.name)/'cache',database=self.db);self.addCleanup(photos.close)
        dialog=ProfileDialog(self.service,photos,[person]);self.addCleanup(lambda:dialog.close() if isValid(dialog) else None);dialog.resize(1400,950);dialog.show();QTest.qWait(80)
        panel=dialog.panels[0];self.assertEqual(panel.biography_cells[0][1].text(),'시즌 5 · 프로 데뷔')
        panel.tabs.setCurrentIndex(next(i for i in range(panel.tabs.count()) if panel.tabs.tabText(i)=='계약·경력'));app.processEvents()
        view=panel.career_view;self.assertEqual(view.summary.item(5,1).text(),'시즌 5 · 프로 데뷔');self.assertIn('시즌 4',view.summary.item(5,1).toolTip());self.assertIn('비시즌',view.summary.item(5,1).toolTip())
        self.assertTrue(any(view.milestones.item(i,0).text()=='시즌 5' and '최초 프로 데뷔' in view.milestones.item(i,2).text() for i in range(view.milestones.rowCount())))
        output=Path(__file__).resolve().parents[1]/'reports/profile_career';output.mkdir(exist_ok=True);dialog.grab().save(str(output/'debut_season5_windows.png'))
        self.assertEqual(before,self.dump())

if __name__=='__main__':unittest.main()
