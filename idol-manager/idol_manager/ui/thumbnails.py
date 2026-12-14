from collections import OrderedDict
import hashlib
from pathlib import Path
import uuid
import weakref
from shiboken6 import isValid

from PySide6.QtCore import QObject, QRunnable, QSize, QThreadPool, Signal, Qt,QTimer
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPixmap,QIcon
from ..portraits import is_pixel_source,pixel_spec,pixel_cache_key,render_pixel,mark_pixel

PHOTO_CACHE_ROLE=Qt.ItemDataRole.UserRole+37
def update_item_photo(item,pixmap):
    """Do not trigger another paint for an unchanged cached thumbnail."""
    if item.data(PHOTO_CACHE_ROLE)==pixmap.cacheKey():return False
    item.setData(PHOTO_CACHE_ROLE,pixmap.cacheKey());item.setIcon(QIcon(pixmap));return True


class ThumbnailSignals(QObject):
    ready = Signal(str, QImage)


class ThumbnailJob(QRunnable):
    def __init__(self, key: str, source: Path, target: Path, signals: ThumbnailSignals, image_size=None,pixel=None):
        super().__init__()
        self.key, self.source, self.target, self.signals = key, source, target, signals
        self.image_size=image_size or QSize(88,104)
        self.pixel=pixel

    def run(self):
        image = QImage()
        try:
            image = QImage(str(self.target))
            if image.isNull():
                if self.pixel is not None:
                    native=self.target.parent.parent/'pixel_portraits'/(pixel_cache_key(self.pixel,QSize(144,144))+'.png')
                    image=QImage(str(native))
                    if image.isNull():
                        image=render_pixel(self.pixel);native.parent.mkdir(parents=True,exist_ok=True)
                        temp=native.with_name(native.stem+'.'+uuid.uuid4().hex+'.tmp')
                        try:
                            if image.save(str(temp),'PNG'):temp.replace(native)
                        finally:temp.unlink(missing_ok=True)
                else:
                    reader = QImageReader(str(self.source))
                    reader.setAutoTransform(True)
                    size = reader.size()
                    if size.isValid():
                        reader.setScaledSize(size.scaled(self.image_size, Qt.AspectRatioMode.KeepAspectRatio))
                    image = reader.read()
                if not image.isNull():
                    image = image.scaled(self.image_size, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.FastTransformation if self.pixel is not None else Qt.TransformationMode.SmoothTransformation)
                    temporary = self.target.with_name(f"{self.key}.{uuid.uuid4().hex}.tmp")
                    try:
                        self.target.parent.mkdir(parents=True, exist_ok=True)
                        if image.save(str(temporary), "PNG"):
                            temporary.replace(self.target)
                    finally:
                        temporary.unlink(missing_ok=True)
        except (OSError, RuntimeError, ValueError):
            pass  # Unreadable photos/cache directories must not prevent roster use.
        self.signals.ready.emit(self.key, image)


class ThumbnailCache(QObject):
    changed = Signal()
    instances=weakref.WeakSet()

    @classmethod
    def invalidate_person(cls,database_path,person):
        for cache in list(cls.instances):
            if not isValid(cache):
                cls.instances.discard(cache);continue
            if cache.database is not None and cache.database.path==database_path:
                cache.specs.pop('pixel:'+person,None);cache.changed.emit()

    def __init__(self, root: Path, cache_dir: Path, parent=None, *, image_size=None,database=None):
        super().__init__(parent)
        self.root, self.cache_dir = root, cache_dir
        self.image_size=image_size or QSize(88,104)
        self.database=database;self.pixel_keys=set();self.specs={};self.instances.add(self)
        self.memory = OrderedDict()
        self.pending = set()
        # An icon refresh visits the whole table. Re-queuing evicted thumbnails
        # from that callback creates an endless decode/changed/evict cycle once
        # the table exceeds the memory cache. Completed tiny PNGs can be read
        # without scheduling another completion notification.
        self.completed = set()
        self.signals = ThumbnailSignals(self)
        self.signals.ready.connect(self._ready)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self._closing=False
        self.notify_timer=QTimer(self);self.notify_timer.setSingleShot(True);self.notify_timer.setInterval(40);self.notify_timer.timeout.connect(self.changed.emit)
        self.placeholder = QPixmap(44, 52)
        self.placeholder.fill(QColor("#e8edf4"))
        painter = QPainter(self.placeholder)
        painter.setPen(QColor("#8493a5"))
        painter.drawText(self.placeholder.rect(), Qt.AlignmentFlag.AlignCenter, "사진\n없음")
        painter.end()

    def get(self, relative_path: str) -> QPixmap:
        if self._closing:return self.placeholder
        if not relative_path:return self.placeholder
        if is_pixel_source(relative_path):
            try:
                spec=self.specs.get(relative_path)
                if spec is None:
                    spec=pixel_spec(self.database,relative_path)
                    if spec is None:return self.placeholder
                    self.specs[relative_path]=spec
                key=pixel_cache_key(spec,self.image_size);self.pixel_keys.add(key)
            except (ValueError,OSError):return self.placeholder
            if key in self.memory:self.memory.move_to_end(key);return self.memory[key]
            if key in self.completed:
                pixmap=QPixmap(str(self.cache_dir/f'{key}.png'))
                if pixmap.isNull():return self.placeholder
                pixmap.setDevicePixelRatio(2.0);mark_pixel(pixmap);self.memory[key]=pixmap
                while len(self.memory)>256:self.memory.popitem(last=False)
                return pixmap
            if key not in self.pending:
                self.pending.add(key)
                self.pool.start(ThumbnailJob(key,None,self.cache_dir/f'{key}.png',self.signals,self.image_size,pixel=spec))
            return self.placeholder
        source = self.root / relative_path
        try:
            stat = source.stat()
        except OSError:
            return self.placeholder
        size_key='' if self.image_size==QSize(88,104) else f'|{self.image_size.width()}x{self.image_size.height()}'
        key = hashlib.sha256(f"v1{size_key}|{relative_path}|{stat.st_mtime_ns}|{stat.st_size}".encode()).hexdigest()
        if key in self.memory:
            self.memory.move_to_end(key)
            return self.memory[key]
        if key in self.completed:
            pixmap=QPixmap(str(self.cache_dir / f"{key}.png"))
            if pixmap.isNull():return self.placeholder
            pixmap.setDevicePixelRatio(2.0)
            self.memory[key]=pixmap
            while len(self.memory)>256:self.memory.popitem(last=False)
            return pixmap
        if key not in self.pending:
            self.pending.add(key)
            self.pool.start(ThumbnailJob(key, source, self.cache_dir / f"{key}.png", self.signals,self.image_size))
        return self.placeholder

    def _ready(self, key: str, image: QImage):
        if self._closing:return
        self.pending.discard(key)
        self.completed.add(key)
        pixmap = self.placeholder
        if not image.isNull():
            pixmap = QPixmap.fromImage(image)
            pixmap.setDevicePixelRatio(2.0)
            if key in self.pixel_keys:mark_pixel(pixmap)
        self.memory[key] = pixmap
        while len(self.memory) > 256:
            self.memory.popitem(last=False)
        # Refresh once per short batch instead of once per image completion.
        if not self.notify_timer.isActive():self.notify_timer.start()

    def close(self):
        self._closing=True;self.notify_timer.stop();self.pool.clear()
        self.pool.waitForDone()
        self.pending.clear()
