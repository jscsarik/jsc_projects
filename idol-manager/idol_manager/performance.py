"""Opt-in, bounded local timings; no names, SQL text, parameters or save contents."""
import ctypes
import functools
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import platform
import sqlite3
import threading
import time
from PySide6.QtCore import QObject,QTimer


def enable(application,paths):
    if getattr(application,'_performance_monitor',None):return
    logger=logging.getLogger('idol.performance');logger.setLevel(logging.INFO);logger.propagate=False
    handler=RotatingFileHandler(paths.logs/'performance.log',maxBytes=1024*1024,backupCount=2,encoding='utf8')
    logger.addHandler(handler)
    def record(event,**values):logger.info(json.dumps(dict(event=event,**values),ensure_ascii=False))
    def memory():
        if os.name!='nt':return {}
        class M(ctypes.Structure):
            _fields_=[('cb',ctypes.c_ulong),('faults',ctypes.c_ulong)]+[(k,ctypes.c_size_t) for k in ('peak','rss','peak_pool','pool','peak_nonpool','nonpool','pagefile','peak_pagefile')]
        m=M();m.cb=ctypes.sizeof(m);kernel=ctypes.windll.kernel32;kernel.GetCurrentProcess.restype=ctypes.c_void_p
        query=ctypes.windll.psapi.GetProcessMemoryInfo;query.argtypes=[ctypes.c_void_p,ctypes.POINTER(M),ctypes.c_ulong]
        if query(kernel.GetCurrentProcess(),ctypes.byref(m),m.cb):return dict(rss_mib=round(m.rss/1048576,2),peak_rss_mib=round(m.peak/1048576,2))
        return {}
    totals={'sql_calls':0,'sql_ms':0.}
    class Connection(sqlite3.Connection):
        def execute(self,*args,**kwargs):
            start=time.perf_counter()
            try:return super().execute(*args,**kwargs)
            finally:totals['sql_calls']+=1;totals['sql_ms']+=(time.perf_counter()-start)*1000
        def executemany(self,*args,**kwargs):
            start=time.perf_counter()
            try:return super().executemany(*args,**kwargs)
            finally:totals['sql_calls']+=1;totals['sql_ms']+=(time.perf_counter()-start)*1000
    original_connect=sqlite3.connect
    def connect(*args,**kwargs):
        if len(args)<6:kwargs.setdefault('factory',Connection)
        return original_connect(*args,**kwargs)
    sqlite3.connect=connect
    def instrument(cls,name):
        original=getattr(cls,name)
        @functools.wraps(original)
        def timed(*args,**kwargs):
            start=time.perf_counter();cpu=time.process_time();ok=False
            try:
                value=original(*args,**kwargs);ok=True;return value
            finally:
                record(cls.__name__+'.'+name,ms=round((time.perf_counter()-start)*1000,2),cpu_ms=round((time.process_time()-cpu)*1000,2),gui_thread=threading.current_thread() is threading.main_thread(),ok=ok)
        setattr(cls,name,timed)
    from .service import GameService
    from .draft_session import DraftSession
    from .profile_service import ProfileService
    from .match_service import MatchService
    from .save_slots import SlotManager
    from .ui.main_window import MainWindow
    for cls,name in ((GameService,'new_game'),(DraftSession,'select_agency'),(ProfileService,'search'),(ProfileService,'get'),(MatchService,'play'),(SlotManager,'save_active'),(SlotManager,'prepare_open'),(MainWindow,'__init__')):
        instrument(cls,name)
    class Monitor(QObject):
        def __init__(self):
            super().__init__(application);self.last=time.perf_counter();self.sample=self.last;self.cpu=time.process_time()
            self.timer=QTimer(self);self.timer.setInterval(50);self.timer.timeout.connect(self.beat);self.timer.start()
        def beat(self):
            now=time.perf_counter();gap=now-self.last;self.last=now
            if gap>.25:record('gui_delay',ms=round(gap*1000,2))
            if now-self.sample>=5:
                cpu=time.process_time();record('sample',cpu_percent_one_core=round(100*(cpu-self.cpu)/(now-self.sample),2),**memory(),**totals)
                self.sample=now;self.cpu=cpu
        def close(self):
            self.timer.stop();record('exit',**memory(),**totals);handler.flush();handler.close();logger.removeHandler(handler)
    application._performance_monitor=Monitor();application.aboutToQuit.connect(application._performance_monitor.close)
    record('startup',os=platform.platform(),processor=platform.processor(),logical_cpus=os.cpu_count(),python=platform.python_version(),frozen=bool(getattr(__import__('sys'),'frozen',False)),**memory())
