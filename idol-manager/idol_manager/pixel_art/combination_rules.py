"""Deterministic, art-only recommendation rules. No game/SQLite imports or writes."""
import json,random
from pathlib import Path
from PySide6.QtGui import QImage,QColor,QPainter
from PySide6.QtCore import Qt

from ..storage import resource_root
ROOT=resource_root()/'assets/pixel_idols/customize_v001'
MOODS={'natural':'청순','cute':'귀여움','calm':'차분함','bright':'밝음'}

class CombinationRules:
    def __init__(self,root=ROOT,*,engine=None):
        self._engine=engine
        self.root=Path(root);self.meta=json.loads((self.root/'combination_rules.json').read_text(encoding='utf-8'))
        self._points={};self._coverage={};self._hair_points={};self.fallback_count=0
    def engine(self):
        if self._engine is None:
            from . import renderer
            self._engine=renderer
        return self._engine
    def points(self,path):
        if path not in self._points:
            image=QImage(str(self.root/path))
            if image.isNull():raise ValueError('파츠 파일 없음: '+path)
            self._points[path]={(x,y) for y in range(image.height()) for x in range(image.width()) if image.pixelColor(x,y).alpha()>=128}
        return self._points[path]
    def coverage(self,face,eye,hair):
        key=(face,eye,hair)
        if key not in self._coverage:
            dx,dy=self.meta['faces'][face]['eye_offset']
            points={(x+dx,y+dy) for x,y in self.points('eyes/'+eye+'.png') if y>=58}
            if not hasattr(self,'_quality_renderer'):
                self._quality_renderer=self.engine().Renderer(root=self.root,quality_rules=True)
            if (face,hair) not in self._hair_points:
                fitted=self._quality_renderer.fitted_hair(face,hair)
                self._hair_points[face,hair]={(x,y) for y in range(144) for x in range(144) if fitted.pixelColor(x,y).alpha()>=128}
            cover=self._hair_points[face,hair]
            sides=[{p for p in points if (p[0]<72)==left} for left in (True,False)]
            ratios=[len(s&cover)/max(1,len(s)) for s in sides]
            skin=self.points('masks/'+face+'_skin.png')
            self._coverage[key]=dict(left=ratios[0],right=ratios[1],total=len(points&cover)/max(1,len(points)),outside_skin=len(points-skin)/max(1,len(points)))
        return self._coverage[key]
    def evaluate(self,config,mood=None):
        e=self.meta['eyes'][config['eye_id']];m=self.meta['mouths'][config['mouth_id']];h=self.meta['hair'][config['hair_id']]
        et=set(e['tags']);mt=set(m['tags']);ht=set(h['tags']);score=84;reasons=[];blocked=[]
        smiling=bool(mt&{'small_smile','closed_smile','bright_smile','open_smile'})
        big=bool(mt&{'bright_smile','wide'})
        gentle=bool(mt&{'small_smile','closed_smile'}) and 'asymmetric' not in mt
        if e.get('default_excluded'):blocked.append('가는 눈과 낮은 눈썹: 수동 선택 전용')
        if m.get('default_excluded'):blocked.append('놀람·걱정·노래 표정: 기본 추천 제외')
        if 'smile' in et:
            if smiling:score+=12
            else:score-=32;blocked.append('웃는 눈과 중립·걱정 입의 표정 불일치')
        elif 'calm' in et:
            if gentle or 'neutral' in mt:score+=9
            if big:score-=23;reasons.append('차분한 눈과 큰 미소의 강도 차이')
        elif et&{'cute','bright'}:
            if smiling:score+=10
            elif 'neutral' in mt:score+=1
        elif 'natural' in et:
            if gentle:score+=10
            elif smiling:score+=6
        if 'sharp' in et:
            score-=16
            if big or 'open' in mt or 'open_smile' in mt:blocked.append('날카로운 눈과 큰 열린 입 제한')
            if gentle and config['lip_color'] in ('lip02','lip04') and 'clean' in ht:score+=22
            else:reasons.append('날카로운 눈은 부드러운 닫힌 미소·밝은 입술·정돈된 헤어 권장')
        if 'full-lip' in mt:
            score-=12
            if not et&{'cute','bright'} or config['lip_color']=='lip03':blocked.append('도톰한 입술·강한 눈/입술색 조합 제한')
            else:score+=11
        if config['lip_color']=='lip03':
            score-=5
            if et&{'sharp','sleepy'} or 'asymmetric' in mt:blocked.append('강한 입술색과 차가운 표정 조합 제한')
        else:score+=3
        if 'asymmetric' in mt:
            score-=5
            if not et&{'cute','bright','smile'}:score-=10;reasons.append('비대칭 입은 밝고 부드러운 눈과 조합 권장')
        if 'wide' in mt and not et&{'cute','bright','smile'}:blocked.append('큰 치아 미소는 밝거나 웃는 눈과 조합 권장')
        if 'volume-heavy' in ht:
            score-=5
            if config['hair_color'] in ('hair06','hair07'):blocked.append('볼륨 컬과 은회색 머리의 성숙한 연출 제한')
            if config['eye_color']=='eye01' and config['eye_id'] in ('E09','E12'):blocked.append('볼륨 컬·큰 검은 눈동자의 인형 같은 인상 제한')
        if config['hair_color'] in ('hair06','hair07'):
            if et&{'sharp','sleepy'} or not smiling:score-=12;reasons.append('은회색 머리에는 밝거나 부드러운 미소 권장')
        if 'sleepy' in et:
            score-=8
            if gentle and config['hair_color'] not in ('hair06','hair07'):score+=7
        cover=self.coverage(config['face_id'],config['eye_id'],config['hair_id']);limits=self.meta['thresholds']
        if max(cover['left'],cover['right'])>limits['max_one_eye_occlusion'] or cover['total']>limits['max_total_eye_occlusion']:
            blocked.append('헤어가 눈을 과도하게 가림');score-=30
        if cover['outside_skin']>.10:blocked.append('눈 위치가 얼굴 피부 영역 밖으로 벗어남');score-=25
        if mood=='bright' and et&{'bright','smile'} and big:score+=3
        if mood=='cute' and 'cute' in et and smiling:score+=3
        if mood=='calm' and ('calm' in et or 'smile' in et) and gentle:score+=3
        if mood=='natural' and 'natural' in et and gentle:score+=3
        tiers=[e['tier'],m['tier'],h['tier']]
        threshold=limits['rare_score'] if 'rare' in tiers else limits['secondary_score'] if 'secondary' in tiers else limits['min_score']
        score=max(0,min(100,score))
        if score<threshold:reasons.append('기본 추천 기준 미달')
        inferred='bright' if 'smile' in et and big else 'cute' if 'cute' in et and smiling else 'calm' if 'calm' in et or 'neutral' in mt else 'natural'
        return dict(score=score,threshold=threshold,allowed=not blocked and score>=threshold,mood=inferred,tags=sorted(et|mt|ht),reasons=blocked+reasons,blocked=blocked,occlusion=cover)
    def recommend(self,rng=None,*,mood='natural',skin_color=None,exclude=(),usage=None):
        if mood not in MOODS:raise ValueError('지원하지 않는 분위기')
        if skin_color is not None and skin_color not in self.meta['palette_weights']['skin']:raise ValueError('지원하지 않는 피부색')
        rng=rng or random.Random();excluded=set(exclude)
        def choose(mapping):return rng.choices(list(mapping),weights=list(mapping.values()),k=1)[0]
        def part(category):
            weights={}
            for key,entry in self.meta[category].items():
                if entry.get('default_excluded'):continue
                weight=self.meta['tier_weights'][entry['tier']]
                tags=set(entry['tags'])
                if category=='eyes' and ((mood=='cute' and 'cute' in tags) or (mood=='bright' and tags&{'bright','smile'}) or (mood=='calm' and tags&{'calm','smile'}) or (mood=='natural' and 'natural' in tags)):weight*=2
                if category=='mouths' and mood=='calm' and tags&{'small_smile','closed_smile'}:weight*=2
                if usage:weight/=1+usage.get(category,{}).get(key,0)/3
                weights[key]=weight
            return choose(weights)
        for _ in range(1000):
            c=dict(face_id=self.meta['fixed_editor_face'],hair_id=part('hair'),eye_id=part('eyes'),mouth_id=part('mouths'))
            for field,category in [('skin_color','skin'),('hair_color','hair'),('eye_color','eye'),('lip_color','lip')]:c[field]=skin_color if field=='skin_color' and skin_color is not None else choose(self.meta['palette_weights'][category])
            identity=json.dumps(c,sort_keys=True)
            signature=(c['hair_id'],c['eye_id'],c['mouth_id'])
            if identity not in excluded and signature not in excluded and (c['hair_id'],c['eye_id']) not in excluded and self.evaluate(c)['allowed']:return c
        # Late in a large batch, rare remaining heads can be missed by rejection sampling.
        # Enumerate a finite safe pool instead of weakening the rules or looping forever.
        candidates=[];weights=[]
        for hair in self.meta['hair']:
            for eye in self.meta['eyes']:
                if (hair,eye) in excluded:continue
                for mouth in self.meta['mouths']:
                    c=dict(face_id=self.meta['fixed_editor_face'],hair_id=hair,eye_id=eye,mouth_id=mouth,skin_color=skin_color or 'skin01',hair_color='hair03',eye_color='eye02',lip_color='lip02')
                    if (hair,eye,mouth) in excluded or json.dumps(c,sort_keys=True) in excluded:continue
                    if self.evaluate(c)['allowed']:
                        candidates.append(c);weights.append(self.meta['tier_weights'][self.meta['eyes'][eye]['tier']]*self.meta['tier_weights'][self.meta['hair'][hair]['tier']]*self.meta['tier_weights'][self.meta['mouths'][mouth]['tier']])
        if candidates:
            self.fallback_count+=1
            return rng.choices(candidates,weights=weights,k=1)[0]
        raise ValueError('추천 조합이 소진되었습니다. 제외 목록을 줄여 주세요.')

    def thumbnail_fingerprint(self,config):
        engine=self.engine()
        if not hasattr(self,'_quality_renderer'):self._quality_renderer=engine.Renderer(root=self.root,quality_rules=True)
        c=dict(config,skin_color='skin01',hair_color='hair03',eye_color='eye02',lip_color='lip02')
        im=self._quality_renderer.render(engine.Appearance(**c)).scaled(44,44,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation)
        canvas=QImage(44,52,QImage.Format.Format_RGBA8888);canvas.fill(QColor('#f2eaf8'));p=QPainter(canvas);p.drawImage(0,4,im);p.end()
        pixels=[(x,y) for y in range(4,39) for x in range(44)]
        gray=[round(.2126*canvas.pixelColor(x,y).red()+.7152*canvas.pixelColor(x,y).green()+.0722*canvas.pixelColor(x,y).blue()) for x,y in pixels]
        mask=[im.pixelColor(x,y-4).alpha()>=128 for x,y in pixels]
        return gray,mask
    @staticmethod
    def thumbnail_distance(a,b):
        values=[abs(x-y) for x,y,ma,mb in zip(a[0],b[0],a[1],b[1]) if ma or mb]
        return sum(values)/max(1,len(values))
    def recommend_many(self,count,*,seed=20261123,moods=('natural','cute','calm','bright'),min_thumb_distance=1.2):
        if not moods or any(m not in MOODS for m in moods):raise ValueError('추천 분위기를 확인해 주세요.')
        if not 0<=count<=len(self.meta['hair'])*len(self.meta['eyes']):raise ValueError('요청 인원이 조합 범위를 벗어납니다.')
        if min_thumb_distance<0:raise ValueError('유사도 기준은 0 이상이어야 합니다.')
        rng=random.Random(seed);excluded=set();usage={k:{} for k in ('hair','eyes','mouths')};heads={};result=[];fingerprints=[]
        self.similarity_rejections=0
        for i in range(count):
            for _ in range(200):
                c=self.recommend(rng,mood=moods[i%len(moods)],exclude=excluded,usage=usage)
                fingerprint=self.thumbnail_fingerprint(c) if min_thumb_distance else None
                if fingerprint is None or all(self.thumbnail_distance(fingerprint,old)>min_thumb_distance for old in fingerprints):break
                self.similarity_rejections+=1;excluded.add((c['hair_id'],c['eye_id'],c['mouth_id']))
            else:raise ValueError('썸네일 구분 기준을 만족하는 조합이 소진되었습니다.')
            if fingerprint is not None:fingerprints.append(fingerprint)
            head=(c['hair_id'],c['eye_id']);heads[head]=heads.get(head,0)+1
            excluded.add((c['hair_id'],c['eye_id'],c['mouth_id']))
            if heads[head]>=2:excluded.add(head)
            result.append(c)
            for key,field in [('hair','hair_id'),('eyes','eye_id'),('mouths','mouth_id')]:usage[key][c[field]]=usage[key].get(c[field],0)+1
        return result
