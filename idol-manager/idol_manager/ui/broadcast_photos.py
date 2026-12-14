"""Use the game's existing asynchronous thumbnail pipeline with a bounded LRU."""
from pathlib import Path
from PySide6.QtCore import QObject,Signal,QSize
from .thumbnails import ThumbnailCache

class BroadcastThumbnailCache(ThumbnailCache):
    def _trim(self):
        while len(self.memory)>16 or sum(p.width()*p.height()*4 for p in self.memory.values())>48*1024*1024:
            self.memory.popitem(last=False)
    def _ready(self,*args):
        super()._ready(*args);self._trim()
    def get(self,*args):
        result=super().get(*args);self._trim();return result

class BroadcastPhotos(QObject):
    changed=Signal()
    def __init__(self,root,cache_dir,database,parent=None):
        super().__init__(parent)
        self.cache=BroadcastThumbnailCache(root,cache_dir,self,image_size=QSize(720,960),database=database)
        self.cache.changed.connect(self._refresh)
        self.paths=();self.loaded={};self.closed=False
    def preload(self,paths,level):
        if self.closed:return
        self.cache.image_size=QSize(360,480) if level in ('off','low') else QSize(720,960)
        self.paths=tuple(dict.fromkeys(p for p in paths if p))
        self.loaded={}
        self._refresh()
    def _refresh(self):
        if self.closed:return
        # Source stat/disk reads happen on configure/batched ready, never paint.
        for path in self.paths:
            p=self.cache.get(path)
            self.loaded[path]=None if p.cacheKey()==self.cache.placeholder.cacheKey() else p
        self.changed.emit()
    def get(self,path,low=False):
        return self.loaded.get(path)
    def bytes_used(self):
        return sum(p.width()*p.height()*4 for p in self.cache.memory.values())
    def close(self):
        self.closed=True;self.cache.close();self.loaded.clear()
