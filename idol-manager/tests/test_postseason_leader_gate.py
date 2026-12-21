"""Unified postseason dates must not require hidden squad-leader controls."""
import os,json,hashlib,unittest
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QMessageBox
from idol_manager.config import ROOT
from idol_manager.service import GameService
from idol_manager.initial_setup import initial_setup_reason
from idol_manager.bgm import BgmManager
from idol_manager.ui.main_window import MainWindow
from tests.test_bgm import FakeAudio
from tests.test_match_ui import copy_db
from tests import test_postseason_operations as fixture

OUT=ROOT/'reports/postseason_leader_gate_20261129'

class PostseasonLeaderGateTests(unittest.TestCase):
    setUpClass=classmethod(fixture.PostseasonOperationTests.setUpClass.__func__)
    setUp=fixture.PostseasonOperationTests.setUp
    day=fixture.PostseasonOperationTests.day
    rows=fixture.PostseasonOperationTests.rows

    def test_only_alive_postseason_bypasses_regular_leader_gate(self):
        with closing(self.db.connect()) as c,c:
            c.execute("DELETE FROM squad_leaders WHERE agency_id='ador' AND squad='second_team'")
            self.assertEqual(initial_setup_reason(c),'')
            c.execute("DELETE FROM squad_leaders WHERE agency_id='ador'")
            self.assertEqual(initial_setup_reason(c),'')
            c.execute('UPDATE game_clock SET absolute_day=7')
            self.assertIn('리더',initial_setup_reason(c))
            c.execute('UPDATE game_clock SET absolute_day=182')
            ranks=list(self.agencies);ranks.remove('ador');ranks.append('ador')
            c.execute('UPDATE season_finals SET final_order_json=?',(json.dumps(ranks),))
            self.assertIn('리더',initial_setup_reason(c))
            c.execute('UPDATE season_finals SET final_order_json=?',(json.dumps(self.agencies),))
            opponent=self.agencies[3]
            for row in c.execute('SELECT id FROM final_contests ORDER BY absolute_day LIMIT 2').fetchall():
                c.execute("UPDATE final_contests SET status='completed',result_json=? WHERE id=?",(json.dumps({'order':[opponent,'ador']}),row[0]))
            c.execute('UPDATE game_clock SET absolute_day=186')
            self.assertIn('리더',initial_setup_reason(c))

    def test_slot1_snapshot_native_day_button_without_secondary_leader(self):
        source=ROOT/'reports/retirement_slot1_20261129/readonly_snapshot.sqlite3'
        if not source.exists():self.skipTest('Private slot snapshot is not included in the source repository.')
        OUT.mkdir(exist_ok=True);before_hash=hashlib.sha256(source.read_bytes()).hexdigest()
        target=OUT/'slot1_qt_test.sqlite3';copy_db(source,target)
        service=GameService(ROOT,target)
        with closing(service.database.connect()) as c:
            start=c.execute('SELECT absolute_day FROM game_clock').fetchone()[0]
            self.assertEqual(start,637)
            self.assertIsNone(c.execute("SELECT 1 FROM squad_leaders WHERE agency_id='ador' AND squad='second_team'").fetchone())
            self.assertEqual(initial_setup_reason(c),'')
            original_roster=[tuple(r) for r in c.execute('SELECT * FROM roster_memberships ORDER BY person_id')]
            original_results=[tuple(r) for r in c.execute('SELECT id,result_json,events_json FROM final_contests ORDER BY id')]
        app=QApplication.instance() or QApplication([])
        warnings=[]
        with patch.object(QMessageBox,'warning',side_effect=lambda *args:warnings.append(str(args[2]))),patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            bgm=BgmManager(ROOT,OUT/'bgm.json',backend_factory=FakeAudio,transition_ms=0,fade_ms=0);bgm.set_enabled(False)
            window=MainWindow(service,bgm=bgm)
            try:
                window.resize(1450,1000);window.show();window.show_squads();QTest.qWait(120)
                self.assertTrue(QTest.qWaitForWindowExposed(window,5000))
                self.assertTrue(window.squad_page.postseason_unified)
                self.assertEqual(window.calendar_state.advance_block_reason,'')
                QTest.mouseClick(window.day_button,Qt.MouseButton.LeftButton)
                for _ in range(100):
                    if window.calendar_state.date.absolute_day==start+1:break
                    QTest.qWait(20)
                self.assertEqual(window.calendar_state.date.absolute_day,start+1,warnings)
                self.assertEqual(warnings,[])
                window.grab().save(str(OUT/'slot1_tuesday_windows.png'))
            finally:window.close();app.processEvents()
        with closing(service.database.connect()) as c:
            self.assertEqual(original_roster,[tuple(r) for r in c.execute('SELECT * FROM roster_memberships ORDER BY person_id')])
            self.assertEqual(original_results,[tuple(r) for r in c.execute('SELECT id,result_json,events_json FROM final_contests ORDER BY id')])
            self.assertIsNone(c.execute("SELECT 1 FROM squad_leaders WHERE agency_id='ador' AND squad='second_team'").fetchone())
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
        self.assertEqual(before_hash,hashlib.sha256(source.read_bytes()).hexdigest())

if __name__=='__main__':unittest.main()
