"""Standalone 144px fresh composition. Never uses a finished portrait as base."""
from dataclasses import dataclass
from pathlib import Path
import json,math
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage,QColor,QPainter

from ..storage import resource_root
ROOT=resource_root()/'assets/pixel_idols/customize_v001'

@dataclass(frozen=True)
class Appearance:
    face_id:str='F01'
    hair_id:str='H01'
    eye_id:str='E01'
    mouth_id:str='M01'
    skin_color:str='skin01'
    hair_color:str='hair01'
    eye_color:str='eye02'
    lip_color:str='lip01'

def raw(image):
    converted=image.convertToFormat(QImage.Format.Format_RGBA8888)
    return bytes(converted.constBits())

def adjust_hair_rows(image,knots):
    """Fit selected hairstyles with nearest-pixel sampling; keep crown anchored."""
    out=QImage(144,144,QImage.Format.Format_RGBA8888);out.fill(Qt.GlobalColor.transparent)
    for y in range(144):
        dx=dy=0
        for (y0,x0,d0),(y1,x1,d1) in zip(knots,knots[1:]):
            if y0<=y<=y1:
                t=(y-y0)/(y1-y0);dx=round(x0+(x1-x0)*t);dy=round(d0+(d1-d0)*t);break
        sy=max(0,min(143,y+dy))
        for x in range(144):
            sx=x-dx if x<72 else x+dx
            if 0<=sx<144:out.setPixelColor(x,y,image.pixelColor(sx,sy))
    return out


def seal_hair_contour(image,skin,policy):
    """Extend the existing shaded side lock to the cheek; cover stray ear edges."""
    out=image.copy()
    def bounds(y):
        xs=[x for x in range(38,107) if skin.pixelColor(x,y).alpha()>=128]
        return (min(xs),max(xs)) if xs else None
    upper,lower=bounds(60),bounds(76)
    for y in range(policy['start_y'],policy['end_y']+1):
        face=bounds(y)
        if face is None:continue
        if 60<y<76:
            t=(y-60)/16;face=tuple(round(a+(b-a)*t) for a,b in zip(upper,lower))
        for left,target in ((True,face[0]+1),(False,face[1]-1)):
            points=[x for x in (range(72) if left else range(73,144)) if image.pixelColor(x,y).alpha()>=128]
            if not points:continue
            inner=max(points) if left else min(points)
            if (left and inner>=target) or (not left and inner<=target):continue
            # Stretch the shaded side lock instead of a detached thin strand.
            outer=min(points) if left else max(points)
            for x in range(min(outer,target),max(outer,target)+1):
                t=(x-outer)/(target-outer) if target!=outer else 0
                sx=round(outer+(inner-outer)*t)
                if image.pixelColor(sx,y).alpha()<128:sx=min(points,key=lambda px:abs(px-sx))
                out.setPixelColor(x,y,image.pixelColor(sx,y))
    return out


def fit_hair_to_face(image,skin,policy):
    """Nearest-pixel row mapping of side curtains; never scales the face/features."""
    out=image.copy();center=72;start=policy['start_y'];full=policy['full_y'];hold=policy['hold_y'];held=(0,0)
    def bounds(y):
        xs=[x for x in range(38,107) if skin.pixelColor(x,y).alpha()>=128]
        return (min(xs),max(xs)) if xs else None
    for y in range(start,144):
        left=[x for x in range(center) if image.pixelColor(x,y).alpha()>=128]
        right=[x for x in range(center+1,144) if image.pixelColor(x,y).alpha()>=128]
        if y<=hold:
            face=bounds(y)
            if face is None:continue
            gain=max(0,min(1,(y-start)/max(1,full-start)))
            shifts=(min(policy['max_shift_px'],max(0,max(left)-face[0]-policy['overlap_px'])) if left else 0,
                    min(policy['max_shift_px'],max(0,face[1]-policy['overlap_px']-min(right))) if right else 0)
            shifts=tuple(round(v*gain) for v in shifts)
            if y==hold:held=shifts
        else:shifts=held
        for points,shift,is_left in [(left,shifts[0],True),(right,shifts[1],False)]:
            if not points or not shift:continue
            outer,inner=(min(points),max(points)) if is_left else (max(points),min(points))
            width=abs(inner-outer)+1
            # A loose thin strand moves intact; dense curtains keep the outer
            # edge and retain their original shaded inner rim through resampling.
            if width<=policy['min_curtain_width']:
                new_outer=outer-shift if is_left else outer+shift
                new_inner=inner-shift if is_left else inner+shift
            else:
                shift=min(shift,width-policy['min_curtain_width'])
                new_outer=outer;new_inner=inner-shift if is_left else inner+shift
            for x in points:out.setPixelColor(x,y,QColor(0,0,0,0))
            lo,hi=sorted((new_outer,new_inner))
            for x in range(max(0,lo),min(143,hi)+1):
                fraction=(x-new_outer)/(new_inner-new_outer) if new_inner!=new_outer else 0
                source=max(0,min(143,round(outer+fraction*(inner-outer))))
                out.setPixelColor(x,y,image.pixelColor(source,y))
    if policy.get('row_fit'):out=adjust_hair_rows(out,policy['row_fit'])
    if policy.get('seal_contour'):out=seal_hair_contour(out,skin,policy['seal_contour'])
    return out


def fit_eyes_to_face_legacy(eyes,skin):
    """Keep each eye inside the cheek contour using nearest pixels.

    Prefer a small inward move; reduce width only when moving cannot fit.
    Never clip a pupil or change any skin, mouth, or hair pixels.
    """
    out=QImage(144,144,QImage.Format.Format_RGBA8888);out.fill(Qt.GlobalColor.transparent)
    painter=QPainter(out)
    # Fit the eyes only; preserve original eyebrows above the eye region.
    painter.drawImage(0,0,eyes.copy(0,0,144,58))
    for left in (True,False):
        x0,x1=(0,72) if left else (72,144)
        points=[(x,y) for y in range(58,144) for x in range(x0,x1) if eyes.pixelColor(x,y).alpha()]
        if not points:continue
        lo=min(x for x,y in points);hi=max(x for x,y in points);top=min(y for x,y in points);bottom=max(y for x,y in points)
        patch=eyes.copy(lo,top,hi-lo+1,bottom-top+1);best=None
        for scale in (1.0,.95,.90,.85):
            width=max(1,round(patch.width()*scale));candidate=patch.scaled(width,patch.height(),Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.FastTransformation)
            for shift in range(5):
                dx=lo+round((patch.width()-width)/2)+(shift if left else -shift)
                outside=sum(1 for y in range(candidate.height()) for x in range(candidate.width()) if top+y>=58 and candidate.pixelColor(x,y).alpha() and not skin.pixelColor(dx+x,top+y).alpha())
                cost=outside*10000+round((1-scale)*100)*5+shift
                if best is None or cost<best[0]:best=(cost,dx,candidate)
            if best[0]<10000:break
        painter.drawImage(best[1],top,best[2])
    painter.end();return out


def fit_eyes_to_face(eyes,skin,*,inset=0,eye_top=58):
    """Smaller eyes about their original centers; no inward translation.

    Keep pixel-center parity so the distance between eye centers is unchanged.
    Shrink both dimensions with nearest pixels. Eyebrows are untouched.
    """
    out=QImage(144,144,QImage.Format.Format_RGBA8888);out.fill(Qt.GlobalColor.transparent)
    painter=QPainter(out);painter.drawImage(0,0,eyes.copy(0,0,144,eye_top))
    def dimension(size,scale):
        choices=range(1 if size%2 else 2,size+1,2)
        return min(choices,key=lambda n:(abs(n-size*scale),n))
    for x0,x1 in ((0,72),(72,144)):
        points=[(x,y) for y in range(eye_top,144) for x in range(x0,x1) if eyes.pixelColor(x,y).alpha()]
        if not points:continue
        lo=min(x for x,y in points);hi=max(x for x,y in points)
        top=min(y for x,y in points);bottom=max(y for x,y in points)
        patch=eyes.copy(lo,top,hi-lo+1,bottom-top+1)
        width=dimension(patch.width(),.90);height=dimension(patch.height(),.90)
        candidate=patch.scaled(width,height,Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.FastTransformation)
        opaque=[(x,y) for y in range(height) for x in range(width) if candidate.pixelColor(x,y).alpha()]
        if not opaque:
            painter.drawImage(lo,top,patch);continue
        # A tapered edge may disappear during nearest sampling. Compensate
        # that transparent border so the visible eye center also stays fixed.
        dx=round((lo+hi-min(x for x,y in opaque)-max(x for x,y in opaque))/2)
        dy=round((top+bottom-min(y for x,y in opaque)-max(y for x,y in opaque))/2)
        painter.drawImage(dx+(inset if x0==0 else -inset),dy,candidate)
    painter.end();return out


class Renderer:
    def __init__(self,root=ROOT,*,quality_rules=False,eye_fit=None):
        self.root=Path(root)
        self.eye_fit=('balanced' if quality_rules else False) if eye_fit is None else eye_fit
        self.quality_rules=quality_rules
        self.quality_meta=json.loads((self.root/'combination_rules.json').read_text(encoding='utf-8')) if quality_rules else None
        fit_path=self.root/'hair_fit.json'
        self.hair_fit=json.loads(fit_path.read_text(encoding='utf-8')) if quality_rules and fit_path.exists() else None
        self._fit_cache={}
        self.meta=json.loads((self.root/'parts.json').read_text(encoding='utf-8'))
        self.palette=json.loads((self.root/'palette.json').read_text(encoding='utf-8'))
    def image(self,name):
        image=QImage(str(self.root/name)).convertToFormat(QImage.Format.Format_RGBA8888)
        if image.isNull() or image.width()!=144 or image.height()!=144:raise ValueError(f'Bad source PNG: {name}')
        return image
    def fitted_hair(self,face_id,hair_id):
        if not self.hair_fit or face_id not in self.hair_fit['faces']:return self.image(f'hair/{hair_id}.png')
        hair_path=self.root/f'hair/{hair_id}.png';skin_path=self.root/f'masks/{face_id}_skin.png'
        key=(face_id,hair_id,hair_path.stat().st_mtime_ns,skin_path.stat().st_mtime_ns)
        if key not in self._fit_cache:
            policy=dict(self.hair_fit);policy.update(self.hair_fit['hair_overrides'].get(hair_id,{}))
            self._fit_cache[key]=fit_hair_to_face(self.image(f'hair/{hair_id}.png'),self.image(f'masks/{face_id}_skin.png'),policy)
            if len(self._fit_cache)>128:self._fit_cache={key:self._fit_cache[key]}
        return self._fit_cache[key].copy()
    def validate(self,a):
        for field,key in [('face_id','base_ids'),('hair_id','hair_ids'),('eye_id','eye_ids'),('mouth_id','mouth_ids')]:
            if getattr(a,field) not in self.meta[key]:raise ValueError(f'Unknown {field}')
        for field,category in [('skin_color','skin'),('hair_color','hair'),('eye_color','eye'),('lip_color','lip')]:
            value=getattr(a,field)
            if value not in self.palette or self.palette[value]['category']!=category:raise ValueError(f'Bad {field}')
    def tint(self,image,mask,color):
        # Same palette mapping, median and Python rounding as the original.
        # Reading RGBA bytes and mapping each distinct RGB once avoids tens of
        # thousands of QColor allocations for every thumbnail.
        source=image.convertToFormat(QImage.Format.Format_RGBA8888)
        data=bytes(source.constBits());mask_rgba=mask.convertToFormat(QImage.Format.Format_RGBA8888) if mask is not None else None
        mask_data=bytes(mask_rgba.constBits()) if mask_rgba is not None else None
        selected=[i for i in range(0,len(data),4) if data[i+3] and (mask_data is None or mask_data[i+3])]
        out=source.copy()
        if not selected:return out
        # Median reference color with per-channel shadow/highlight preservation.
        channels=[[data[offset+i] for offset in selected] for i in range(3)]
        reference=[sorted(ch)[len(ch)//2] for ch in channels]
        target=QColor(self.palette[color]['hex']).getRgb()[:3]
        lightness=sorted(data[i]*0.2126+data[i+1]*0.7152+data[i+2]*0.0722 for i in selected)
        reference_light=lightness[len(lightness)//2]
        mapped={};pixels=out.bits()
        for offset in selected:
            original=tuple(data[offset:offset+3])
            if original in mapped:pixels[offset:offset+3]=mapped[original];continue
            rgb=[]
            # Hair/iris/lip colors must not retain the old brown/red hue when
            # selecting a blue/gray palette entry. Keep luminance detail while
            # replacing hue; skin keeps its original warm/blush channel detail.
            if self.palette[color]['category']=='skin':
                source_channels=original;refs=reference
            else:
                l=original[0]*0.2126+original[1]*0.7152+original[2]*0.0722
                source_channels=[l]*3;refs=[reference_light]*3
            for value,ref,to in zip(source_channels,refs,target):
                if value<=ref:v=to*value/max(1,ref)
                else:v=to+(255-to)*(value-ref)/max(1,255-ref)
                rgb.append(max(0,min(255,round(v))))
            mapped[original]=bytes(rgb);pixels[offset:offset+3]=mapped[original]
        return out
    def layers(self,a):
        self.validate(a)
        base=self.tint(self.image(f'bases/{a.face_id}.png'),self.image(f'masks/{a.face_id}_skin.png'),a.skin_color)
        eye_source=self.image(f'eyes/{a.eye_id}.png')
        if (self.root/f'masks/{a.eye_id}_skin.png').is_file():
            eye_source=self.tint(eye_source,self.image(f'masks/{a.eye_id}_skin.png'),a.skin_color)
        native=self.meta.get('native_palette',{})
        eyes=eye_source if native.get('eyes',{}).get(a.eye_id)==a.eye_color else self.tint(eye_source,self.image(f'masks/{a.eye_id}_iris.png'),a.eye_color)
        mouth_source=self.image(f'mouths/{a.mouth_id}.png')
        if (self.root/f'masks/{a.mouth_id}_skin.png').is_file():
            mouth_source=self.tint(mouth_source,self.image(f'masks/{a.mouth_id}_skin.png'),a.skin_color)
        mouth=mouth_source if native.get('mouths',{}).get(a.mouth_id)==a.lip_color else self.tint(mouth_source,self.image(f'masks/{a.mouth_id}_lip.png'),a.lip_color)
        hair_source=self.fitted_hair(a.face_id,a.hair_id)
        hair=hair_source if native.get('hair',{}).get(a.hair_id)==a.hair_color else self.tint(hair_source,None,a.hair_color)
        if self.quality_meta:
            offsets=self.quality_meta['faces'][a.face_id]
            def shifted(image,offset):
                out=QImage(144,144,QImage.Format.Format_RGBA8888);out.fill(Qt.GlobalColor.transparent)
                painter=QPainter(out);painter.drawImage(offset[0],offset[1],image);painter.end();return out
            eyes=shifted(eyes,offsets['eye_offset']);mouth=shifted(mouth,offsets['mouth_offset'])
        if self.eye_fit and a.eye_id not in self.meta.get('preserve_eye_pixels',[]):
            skin=self.image(f'masks/{a.face_id}_skin.png')
            if self.eye_fit in ('compact','balanced'):
                eyes=fit_eyes_to_face(eyes,skin,inset=1 if self.eye_fit=='balanced' else 0,eye_top=self.meta.get('eye_top',{}).get(a.eye_id,58))
            else:eyes=fit_eyes_to_face_legacy(eyes,skin)
        # One unified hair asset, with an INTERNAL occlusion backplate. Its face
        # cutout was originally shaped for a particular portrait; without this,
        # a different jaw/neck exposes background crescents through the hair.
        # No second hair file/ID/control is introduced. The plate is placed
        # behind the clean base and therefore never paints over skin/features.
        plate=QImage(144,144,QImage.Format.Format_RGBA8888);plate.fill(Qt.GlobalColor.transparent)
        # Narrow common jaw/neck support, not a solid rectangle between twin
        # tails. Otherwise sparse tied hair creates horizontal dark bars.
        support_ids=[a.face_id] if a.face_id==self.meta.get('editor_fixed_face') else [f for f in self.meta['base_ids'] if f!=self.meta.get('editor_fixed_face')]
        supports=[self.image(f'masks/{f}_skin.png') for f in support_ids]
        for y in range(70,117):
            left=[x for x in range(72) if hair.pixelColor(x,y).alpha()]
            right=[x for x in range(73,144) if hair.pixelColor(x,y).alpha()]
            if not left or not right:continue
            lo,hi=max(left),min(right)
            lc=hair.pixelColor(lo,y);rc=hair.pixelColor(hi,y)
            # Match the local inner-hair shadow; the newly exposed strip should
            # not turn into a bright flat patch beside the face.
            shadow=lc if lc.lightness()<rc.lightness() else rc
            skin_x=[x for x in range(38,107) if any(m.pixelColor(x,y).alpha() for m in supports)]
            if not skin_x:continue
            for x in range(max(lo,min(skin_x)-3),min(hi,max(skin_x)+3)+1):plate.setPixelColor(x,y,shadow)
        return [plate,base,eyes,mouth,hair]
    def render(self,a):
        layers=self.layers(a);out=QImage(144,144,QImage.Format.Format_RGBA8888);out.fill(Qt.GlobalColor.transparent)
        p=QPainter(out)
        for layer in layers:p.drawImage(0,0,layer)
        p.end();return out
    def save(self,a,path):
        image=self.render(a);path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        if not image.save(str(path),'PNG'):raise OSError(path)
        return image

def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--settings',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();Renderer().save(Appearance(**json.loads(args.settings.read_text(encoding='utf-8'))),args.output)

if __name__=='__main__':main()
