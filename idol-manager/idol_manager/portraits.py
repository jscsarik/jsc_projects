"""Common portrait source adapter; approved pixel renderer is reused verbatim."""
from contextlib import closing
from functools import lru_cache
import hashlib,json
from .virtual_world import ASSET_VERSION,CUSTOMIZED_ASSET_VERSION,LEGACY_CUSTOMIZED_ASSET_VERSION,GENERATED_ASSET_VERSION,PREVIOUS_CUSTOMIZED_ASSET_VERSION,PREVIOUS_GENERATED_ASSET_VERSION,COMPACT_CUSTOMIZED_ASSET_VERSION,COMPACT_GENERATED_ASSET_VERSION,saved_appearance

PIXEL_PREFIX='pixel:'

def is_pixel_source(value):return isinstance(value,str) and value.startswith(PIXEL_PREFIX)

@lru_cache(maxsize=1)
def pixel_engine():
    from .pixel_art import renderer
    return renderer

@lru_cache(maxsize=1)
def pixel_rules():
    from .pixel_art.combination_rules import CombinationRules
    return CombinationRules(engine=pixel_engine())


def pixel_spec(database,source):
    if database is None or not is_pixel_source(source):return None
    with closing(database.connect()) as c:
        saved=saved_appearance(c,source[len(PIXEL_PREFIX):])
    if saved is None:return None
    version,config=saved
    if version not in (ASSET_VERSION,CUSTOMIZED_ASSET_VERSION,LEGACY_CUSTOMIZED_ASSET_VERSION,GENERATED_ASSET_VERSION,PREVIOUS_CUSTOMIZED_ASSET_VERSION,PREVIOUS_GENERATED_ASSET_VERSION,COMPACT_CUSTOMIZED_ASSET_VERSION,COMPACT_GENERATED_ASSET_VERSION):raise ValueError('지원하지 않는 픽셀 에셋 버전입니다: '+version)
    return version,config

def pixel_cache_key(spec,size):
    payload=json.dumps(dict(version=spec[0],config=spec[1],size=[size.width(),size.height()]),sort_keys=True)
    return hashlib.sha256(('pixel-nearest-v1:'+payload).encode()).hexdigest()

def render_pixel(spec):
    engine=pixel_engine()
    balanced=spec[0] in (CUSTOMIZED_ASSET_VERSION,GENERATED_ASSET_VERSION)
    compact=spec[0] in (COMPACT_CUSTOMIZED_ASSET_VERSION,COMPACT_GENERATED_ASSET_VERSION)
    legacy_fit=spec[0] in (PREVIOUS_CUSTOMIZED_ASSET_VERSION,PREVIOUS_GENERATED_ASSET_VERSION)
    quality=spec[0] in (CUSTOMIZED_ASSET_VERSION,LEGACY_CUSTOMIZED_ASSET_VERSION,PREVIOUS_CUSTOMIZED_ASSET_VERSION,COMPACT_CUSTOMIZED_ASSET_VERSION)
    return engine.Renderer(quality_rules=quality,eye_fit='balanced' if balanced else 'compact' if compact else legacy_fit).render(engine.Appearance(**spec[1]))


def mark_pixel(pixmap,pixel=True):
    pixmap._idol_pixel_art=pixel
    return pixmap

def portrait_transform(pixmap):
    from PySide6.QtCore import Qt
    return Qt.TransformationMode.FastTransformation if getattr(pixmap,'_idol_pixel_art',False) else Qt.TransformationMode.SmoothTransformation
