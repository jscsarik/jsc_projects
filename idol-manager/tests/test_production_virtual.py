"""Default production creation versus persisted legacy/virtual metadata."""
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import tempfile,unittest,random
from idol_manager.service import GameService
from idol_manager.database import Database
from idol_manager.domain import Person
from idol_manager.catalog import ScanResult
from idol_manager.config import load_settings
from idol_manager.storage import UserPaths
from idol_manager.save_slots import SlotManager

class ProductionVirtualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.path=self.root/'game.sqlite3'

    def test_default_service_no_photos200_and_reload_no_reroll(self):
        with patch('idol_manager.service.scan_idols',side_effect=AssertionError('scan forbidden')):
            svc=GameService(self.root/'missing',self.path);svc.new_game(seed=20261123)
            with closing(svc.database.connect()) as c:before=list(c.iterdump());self.assertEqual(c.execute('SELECT COUNT(*) FROM people').fetchone()[0],200)
            restored=GameService(self.root/'missing',self.path,creation_mode='photo')
            self.assertTrue(restored.virtual_mode)
            with closing(restored.database.connect()) as c:self.assertEqual(before,list(c.iterdump()))

    def test_slot_default_virtual_without_test_flag(self):
        paths=UserPaths(self.root/'profile');paths.ensure()
        manager=SlotManager(paths,self.root/'missing');manager.create(1,approved=True)
        restored=GameService(self.root/'missing',paths.slot(1).save)
        self.assertTrue(restored.virtual_mode)
        self.assertEqual(len(restored.scan.people),200)

    def test_legacy_load_ignores_new_default_and_never_scans_or_rewrites(self):
        db=Database(self.path)
        # Even pixel-looking paths/names do not determine the world's mode.
        people=tuple(Person(str(i),'기존 이름'+str(i),'legacy:'+str(i),'pixel:'+str(i)) for i in range(2))
        db.create_game(people,load_settings(),random.Random(5))
        with closing(db.connect()) as c:before=list(c.iterdump())
        with patch('idol_manager.service.scan_idols',side_effect=AssertionError('load scan')):
            svc=GameService(self.root/'missing',self.path)
        self.assertFalse(svc.virtual_mode)
        with closing(svc.database.connect()) as c:self.assertEqual(before,list(c.iterdump()))
        self.assertEqual(svc.scan.people,people)

    def test_explicit_photo_creation_remains_supported(self):
        people=tuple(Person(str(i),'사진 인물'+str(i),'photo:'+str(i),'photos/'+str(i)+'.png') for i in range(2))
        with patch('idol_manager.service.scan_idols',return_value=ScanResult(people,0,())):
            svc=GameService(self.root,self.path,creation_mode='photo');svc.new_game()
        self.assertFalse(svc.virtual_mode)
        with closing(svc.database.connect()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM fictional_identities').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM person_appearances').fetchone()[0],0)

if __name__=='__main__':unittest.main()
