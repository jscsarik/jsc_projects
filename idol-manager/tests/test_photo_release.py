import json,tempfile,unittest,zipfile
from pathlib import Path
from idol_manager.app import new_game_mode
from tools.publish_latest import publish_versioned_release


class PhotoReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.local=self.root/'releases';self.drive=self.root/'drive/releases'
        self.local.mkdir();self.drive.mkdir(parents=True);(self.root/'packaging').mkdir()
        (self.root/'packaging/publish_destination.json').write_text(json.dumps(dict(google_drive_directory=str(self.drive))),encoding='utf8')
        self.archive=self.root/'IDOL_Manager-0.38.1-Photos-Windows-x64.zip'
        with zipfile.ZipFile(self.archive,'w') as z:
            for name,value in [('IDOL_Manager.exe',b'MZ-test'),('VERSION.txt',b'0.38.1'),('_internal/config/generation.json',b'{}'),('_internal/config/season_schedule.json',b'{}')]:z.writestr('IDOL_Manager/'+name,value)
    def test_default_photo_and_explicit_virtual_are_separate(self):
        self.assertEqual(new_game_mode(['IDOL_Manager.exe']),'photo')
        self.assertEqual(new_game_mode(['IDOL_Manager.exe','--virtual']),'virtual')
        self.assertEqual(new_game_mode(['IDOL_Manager.exe','--virtual-test']),'virtual_test')
    def test_versioned_publish_preserves_latest_and_previous_versions(self):
        for folder in (self.local,self.drive):
            (folder/'IDOL_Manager_Latest.zip').write_bytes(b'old-latest')
            (folder/'IDOL_Manager-0.38.0-Photos-Windows-x64.zip').write_bytes(b'old-version')
        result=publish_versioned_release(self.archive,root=self.root)
        for folder in (self.local,self.drive):
            self.assertEqual((folder/self.archive.name).read_bytes(),self.archive.read_bytes())
            self.assertEqual((folder/'IDOL_Manager_Latest.zip').read_bytes(),b'old-latest')
            self.assertEqual((folder/'IDOL_Manager-0.38.0-Photos-Windows-x64.zip').read_bytes(),b'old-version')
        self.assertEqual(result['local']['sha256'],result['google_drive']['sha256'])
        publish_versioned_release(self.archive,root=self.root)
    def test_same_version_different_content_is_not_overwritten(self):
        (self.drive/self.archive.name).write_bytes(b'previous-verified-version')
        with self.assertRaises(ValueError):publish_versioned_release(self.archive,root=self.root)
        self.assertFalse((self.local/self.archive.name).exists())
        self.assertEqual((self.drive/self.archive.name).read_bytes(),b'previous-verified-version')
    def test_filename_version_mismatch_is_rejected(self):
        target=self.archive.with_name('IDOL_Manager-0.38.2-Photos-Windows-x64.zip');target.write_bytes(self.archive.read_bytes())
        with self.assertRaises(ValueError):publish_versioned_release(target,root=self.root)
        self.assertFalse((self.drive/target.name).exists())
    def test_existing_save_metadata_wins_over_new_game_preference(self):
        from contextlib import closing
        from idol_manager.service import GameService
        from idol_manager.config import ROOT
        photo=GameService(ROOT,self.root/'photo.sqlite3',creation_mode='photo');photo.new_game()
        with closing(photo.database.connect()) as c:original=tuple(tuple(r) for r in c.execute('SELECT id,name,name_key,photo_path FROM people ORDER BY id'))
        reloaded=GameService(ROOT,photo.database.path,creation_mode='virtual')
        self.assertFalse(reloaded.virtual_mode)
        with closing(reloaded.database.connect()) as c:self.assertEqual(original,tuple(tuple(r) for r in c.execute('SELECT id,name,name_key,photo_path FROM people ORDER BY id')))
        virtual=GameService(ROOT,self.root/'virtual.sqlite3',creation_mode='virtual');virtual.new_game(seed=381)
        self.assertTrue(GameService(ROOT,virtual.database.path,creation_mode='photo').virtual_mode)
