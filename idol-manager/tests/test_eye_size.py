"""Smaller eyes preserve original spacing and released appearance pixels."""
from pathlib import Path
import unittest,json,hashlib
from PySide6.QtWidgets import QApplication
from idol_manager.pixel_art.renderer import Renderer,Appearance,raw
from idol_manager.portraits import render_pixel

class EyeSizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_all80_keep_centers_and_other_layers_with_smaller_eyes(self):
        old=Renderer(quality_rules=True,eye_fit=False);new=Renderer(quality_rules=True,eye_fit='compact')
        def bounds(image,left):
            points=[(x,y) for y in range(58,144) for x in range(0 if left else 72,72 if left else 144) if image.pixelColor(x,y).alpha()]
            return min(x for x,y in points),max(x for x,y in points),min(y for x,y in points),max(y for x,y in points)
        for face in ('F01','F02','F03','F04'):
            for eye in range(1,21):
                with self.subTest(face=face,eye=eye):
                    a=Appearance(face_id=face,eye_id=f'E{eye:02}',hair_id='H15');before=old.layers(a);after=new.layers(a)
                    for layer in (0,1,3,4):self.assertEqual(raw(before[layer]),raw(after[layer]))
                    self.assertEqual(raw(before[2].copy(0,0,144,58)),raw(after[2].copy(0,0,144,58)))
                    centers=[]
                    for left in (True,False):
                        b=bounds(before[2],left);c=bounds(after[2],left)
                        self.assertLess(c[1]-c[0],b[1]-b[0])
                        self.assertLessEqual(c[3]-c[2],b[3]-b[2])
                        # Nearest sampling can remove a one-pixel tapered tip.
                        self.assertLessEqual(abs((b[0]+b[1]-c[0]-c[1])/2),1)
                        centers.append(((b[0]+b[1])/2,(c[0]+c[1])/2))
                    self.assertGreaterEqual(centers[1][1]-centers[0][1],centers[1][0]-centers[0][0]-1)

    def test_released_stage5_24_pixel_cases_unchanged(self):
        root=Path(__file__).resolve().parents[1]
        cases=json.loads((root/'reports/virtual_stage5_20261123/exe_validation.json').read_text(encoding='utf8'))['rendered']
        for case in cases:
            with self.subTest(version=case['version'],config=case['config']):
                actual=hashlib.sha256(raw(render_pixel((case['version'],case['config'])))).hexdigest()
                self.assertEqual(actual,case['sha256'])

    def test_current_compact_render_is_deterministic(self):
        renderer=Renderer(quality_rules=True);a=Appearance(face_id='F04',hair_id='H15',eye_id='E17')
        self.assertEqual(raw(renderer.render(a)),raw(renderer.render(a)))

if __name__=='__main__':unittest.main()
