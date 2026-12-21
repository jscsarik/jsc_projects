"""Performance regressions must also preserve outputs and GUI lifecycle."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile,unittest,random,json,hashlib
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QColor
from PySide6.QtCore import QSize
from PySide6.QtTest import QTest,QSignalSpy
from idol_manager.fictional_names import FemaleNameGenerator,_allowed_names
from idol_manager.fictional_identity import _seed
from idol_manager.ui.thumbnails import ThumbnailCache
from idol_manager.ui.draft_models import BlindCandidateModel,DraftHistoryModel

class OptimizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_original_per_ordinal_rng_sequence_and_global_rng(self):
        before=random.getstate();used=set();names=[];key='performance-names'
        for i in range(200):
            g=FemaleNameGenerator(_seed(923,f'{len(key)}:{key}:{i}'))
            names.append(g.generate_unique(used).full_name);used.add(names[-1])
        self.assertEqual(hashlib.sha256(json.dumps(names,ensure_ascii=False).encode()).hexdigest(),'ca15f0bae3e7889f2bbadc4e5804fca156589b570f26bc9ec1c70facfd7d9b28')
        self.assertEqual(random.getstate(),before)

    def test_validation_cache_bounded_independent_and_custom_inputs(self):
        a=FemaleNameGenerator(1);b=FemaleNameGenerator(1)
        self.assertIsNot(a.allowed,b.allowed)
        a.allowed.clear();self.assertTrue(b.allowed)
        c=FemaleNameGenerator(1,surnames=(('김',1),),given_names=('서윤',))
        self.assertEqual(c.generate().full_name,'김서윤')
        self.assertEqual(_allowed_names.cache_info().maxsize,16)

    def test_thumbnail_notifications_coalesce_and_shutdown_ignores_late_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=ThumbnailCache(Path(tmp),Path(tmp)/'cache');spy=QSignalSpy(cache.changed)
            image=QImage(4,4,QImage.Format.Format_RGBA8888);image.fill(QColor('red'))
            for i in range(300):cache._ready(str(i),image)
            self.assertEqual(spy.count(),0);self.assertLessEqual(len(cache.memory),256)
            QTest.qWait(80);self.assertEqual(spy.count(),1)
            cache._ready('pending',image);cache.close();QTest.qWait(80)
            self.assertEqual(spy.count(),1);cache._ready('late',image)
            self.assertNotIn('late',cache.memory)
            self.assertEqual(cache.get('missing').cacheKey(),cache.placeholder.cacheKey())

    def test_unchanged_draft_snapshot_does_not_reset_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=ThumbnailCache(Path(tmp),Path(tmp)/'cache');model=BlindCandidateModel(cache)
            spy=QSignalSpy(model.modelReset);row=SimpleNamespace(id='same',name='가상')
            model.replace([row]);model.replace([row]);self.assertEqual(spy.count(),1)
            model.replace([]);self.assertEqual(spy.count(),2)
            history=DraftHistoryModel();spy2=QSignalSpy(history.modelReset)
            names={'id':'이름'};history.replace([],names);history.replace([],dict(names));self.assertEqual(spy2.count(),1)
            names['id']='외부 수정';self.assertEqual(history.names['id'],'이름');cache.close()

if __name__=='__main__':unittest.main()
