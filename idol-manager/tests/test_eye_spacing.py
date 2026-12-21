"""The middle spacing changes positions, not eye shapes or other layers."""
from pathlib import Path
import unittest,json,hashlib
from PySide6.QtWidgets import QApplication
from idol_manager.pixel_art.renderer import Renderer,Appearance,raw
from idol_manager.portraits import render_pixel

class EyeSpacingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_all80_are_exact_one_pixel_inward_with_same_eye_pixels(self):
        previous=Renderer(quality_rules=True,eye_fit='compact');current=Renderer(quality_rules=True)
        def bounds(image,left):
            points=[(x,y) for y in range(58,144) for x in range(0 if left else 72,72 if left else 144) if image.pixelColor(x,y).alpha()]
            return min(x for x,y in points),max(x for x,y in points),min(y for x,y in points),max(y for x,y in points)
        for face in ('F01','F02','F03','F04'):
            for eye in range(1,21):
                with self.subTest(face=face,eye=eye):
                    config=Appearance(face_id=face,eye_id=f'E{eye:02}',hair_id='H15');a=previous.layers(config);b=current.layers(config)
                    for layer in (0,1,3,4):self.assertEqual(raw(a[layer]),raw(b[layer]))
                    self.assertEqual(raw(a[2].copy(0,0,144,58)),raw(b[2].copy(0,0,144,58)))
                    for left in (True,False):
                        old=bounds(a[2],left);new=bounds(b[2],left);shift=1 if left else -1
                        self.assertEqual(new,(old[0]+shift,old[1]+shift,old[2],old[3]))
                        self.assertEqual(raw(a[2].copy(old[0],old[2],old[1]-old[0]+1,old[3]-old[2]+1)),raw(b[2].copy(new[0],new[2],new[1]-new[0]+1,new[3]-new[2]+1)))

    def test_0_37_10_released_42_renderings_unchanged(self):
        qa=Path(__file__).resolve().parents[1]/'reports/eye_size_20261123/validation.json'
        cases=json.loads(qa.read_text(encoding='utf8'))['rendered']
        for case in cases:
            with self.subTest(version=case['version'],config=case['config']):
                self.assertEqual(hashlib.sha256(raw(render_pixel((case['version'],case['config'])))).hexdigest(),case['sha256'])

if __name__=='__main__':unittest.main()
