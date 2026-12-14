"""Cached perimeter colors and a small, normalized color mist. Presentation only."""
import math,time
from collections import OrderedDict
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor,QImage


def background_color(source):
    """Dominant outer-background cluster, excluding the central face/body.

    Read original thumbnails, before the portrait's feather mask is applied.
    Neutral backgrounds stay neutral; no palette snapping or uniqueness rule.
    """
    image=source.scaled(32,40,Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.SmoothTransformation)
    clusters={}
    for y in range(image.height()):
        for x in range(image.width()):
            if 6<=x<26 and 7<=y<33:continue
            c=image.pixelColor(x,y)
            if c.alpha()<96:continue
            # Corners and side strips are more likely background than the hair
            # at top center or the costume at bottom center.
            weight=2 if x<6 or x>=26 else 1
            key=(c.red()//32,c.green()//32,c.blue()//32)
            bucket=clusters.setdefault(key,[0,0,0,0])
            bucket[0]+=weight;bucket[1]+=c.red()*weight;bucket[2]+=c.green()*weight;bucket[3]+=c.blue()*weight
    if not clusters:return QColor('#b7b1bd')
    dominant=max(clusters.values(),key=lambda b:b[0])
    return QColor(*(round(v/dominant[0]) for v in dominant[1:]))


class BackgroundColors:
    def __init__(self,limit=64):self.cache=OrderedDict();self.limit=limit;self.analyses=0
    def get(self,source):
        key=source.cacheKey()
        if key not in self.cache:
            self.cache[key]=background_color(source.toImage());self.analyses+=1
            while len(self.cache)>self.limit:self.cache.popitem(last=False)
        self.cache.move_to_end(key)
        return QColor(self.cache[key])


class SoftInfluenceField:
    """Separable Gaussian weights blend ALL colors without polygon clips.

    The tiny cached image is smoothly upscaled by Qt. Photo pixels are drawn
    afterward at their full cached resolution and never blurred or colorized.
    """
    def __init__(self):self.key=None;self.image=QImage();self.builds=0;self.last_ms=0.
    def prepare(self,points,bias,colors,*,low=False,high=False):
        width,height=(56,36) if low else (88,56) if high else (72,46)
        key=(width,height,tuple((i,p,round(bias.get(i,0),6),colors[i].rgb()) for i,p in points.items()))
        if key==self.key:return False
        start=time.perf_counter();self.key=key
        if not points:self.image=QImage();return False
        temperature=.040
        maximum=max((bias.get(i,0) for i in points),default=0.)
        actors=[]
        for identity,(x,y) in points.items():
            c=colors[identity]
            wx=[math.exp(-((px+.5)/width-x)**2/temperature) for px in range(width)]
            wy=[math.exp((bias.get(identity,0)-maximum-((py+.5)/height-y)**2)/temperature) for py in range(height)]
            actors.append((wx,wy,c.red(),c.green(),c.blue()))
        data=bytearray(width*height*4);offset=0
        for y in range(height):
            rows=[(wx,wy[y],r,g,b) for wx,wy,r,g,b in actors]
            for x in range(width):
                total=red=green=blue=0.
                for wx,wy,r,g,b in rows:
                    weight=wx[x]*wy;total+=weight;red+=weight*r;green+=weight*g;blue+=weight*b
                inv=1/max(total,1e-30)
                # A light translucent veil keeps black/white backgrounds soft,
                # while preserving their actual neutral or colored character.
                data[offset]=min(255,round(red*inv));data[offset+1]=min(255,round(green*inv));data[offset+2]=min(255,round(blue*inv));data[offset+3]=175
                offset+=4
        self.image=QImage(data,width,height,width*4,QImage.Format.Format_RGBA8888).copy()
        self.builds+=1;self.last_ms=(time.perf_counter()-start)*1000
        return True
