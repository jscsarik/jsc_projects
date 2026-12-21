"""Background extraction and fog blending, without game or database mutations."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QColor,QImage,QPixmap,QPainter
from PySide6.QtWidgets import QApplication
from idol_manager.ui.photo_influence import background_color,BackgroundColors,SoftInfluenceField


class PhotoInfluenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def photo(self,bg,center='#22dd33'):
        image=QImage(120,160,QImage.Format.Format_ARGB32);image.fill(QColor(bg))
        p=QPainter(image);p.fillRect(26,32,68,100,QColor(center));p.end();return image
    def test_perimeter_background_wins_over_large_face_and_costume_center(self):
        for color in ('#c888aa','#f4f4f4','#151515','#548ec6'):
            self.assertEqual(background_color(self.photo(color)).name(),color)
    def test_transparent_padding_is_not_a_black_background(self):
        image=QImage(120,160,QImage.Format.Format_ARGB32);image.fill(Qt.GlobalColor.transparent)
        p=QPainter(image);p.fillRect(7,7,106,146,QColor('#8899bb'));p.end()
        self.assertEqual(background_color(image).name(),'#8899bb')
    def test_color_cache_reuses_analysis_and_invalidates_changed_photo(self):
        cache=BackgroundColors(limit=2);source=QPixmap.fromImage(self.photo('#bbaa99'))
        self.assertEqual(cache.get(source).name(),'#bbaa99');cache.get(source);self.assertEqual(cache.analyses,1)
        other=QPixmap.fromImage(self.photo('#5577aa'));self.assertEqual(cache.get(other).name(),'#5577aa');self.assertEqual(cache.analyses,2)
        cache.get(QPixmap.fromImage(self.photo('#aabbcc')));self.assertEqual(len(cache.cache),2)
    def test_blend_is_smooth_and_order_independent_without_polygon_edges(self):
        points={'a':(.25,.5),'b':(.75,.5)};colors={'a':QColor('#d08090'),'b':QColor('#609fd0')}
        field=SoftInfluenceField();field.prepare(points,{},colors)
        image=field.image;mid=image.pixelColor(image.width()//2,image.height()//2)
        self.assertTrue(100<mid.red()<200);self.assertTrue(145<mid.blue()<210)
        largest=max(abs(image.pixelColor(x,20).red()-image.pixelColor(x-1,20).red()) for x in range(1,image.width()))
        self.assertLess(largest,15)
        reverse=SoftInfluenceField();reverse.prepare(dict(reversed(list(points.items()))),{},colors)
        self.assertEqual(field.image,reverse.image)
        builds=field.builds;self.assertFalse(field.prepare(points,{},colors));self.assertEqual(field.builds,builds)
    def test_scoring_expands_color_field_while_preserving_photo_source(self):
        points={'a':(.25,.5),'b':(.75,.5)};colors={'a':QColor('red'),'b':QColor('blue')}
        field=SoftInfluenceField();field.prepare(points,{},colors);before=field.image.copy()
        field.prepare(points,{'a':.12,'b':-.12},colors)
        def red_pixels(image):return sum(image.pixelColor(x,y).red()>image.pixelColor(x,y).blue() for y in range(image.height()) for x in range(image.width()))
        self.assertGreater(red_pixels(field.image),red_pixels(before)*1.3)

if __name__=='__main__':unittest.main()
