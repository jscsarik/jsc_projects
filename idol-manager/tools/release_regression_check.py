"""Run each regression module in an isolated, bounded disposable process."""
import argparse
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor,as_completed
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]
OUT=Path(os.environ.get('IDOL_MANAGER_RELEASE_AUDIT_DIR',ROOT/'reports/release_20261214'/os.environ.get('RELEASE_CHECK_GROUP',''))).resolve()


def child(module):
    sys.path.insert(0,str(ROOT))
    # Never permit a test to modify a production user save or project DB.
    connect=sqlite3.connect
    def guarded(path,*args,**kwargs):
        value=str(path).replace('\\','/').lower()
        protected=('/appdata/local/idol_manager/' in value or '/idol_manager/data/' in value)
        if protected and 'mode=ro' not in value:raise RuntimeError('Regression test attempted production DB write')
        return connect(path,*args,**kwargs)
    sqlite3.connect=guarded
    from PySide6.QtWidgets import QApplication
    app=QApplication.instance() or QApplication([])
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromName(module))
    summary=dict(module=module,tests=result.testsRun,success=result.wasSuccessful(),
        failures=[dict(test=str(t),trace=e) for t,e in result.failures],errors=[dict(test=str(t),trace=e) for t,e in result.errors],
        skipped=[dict(test=str(t),reason=e) for t,e in result.skipped])
    (OUT/(module+'.json')).write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    from PySide6.QtCore import QCoreApplication,QEvent
    import gc
    app.closeAllWindows()
    for widget in app.topLevelWidgets():widget.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    app.processEvents();gc.collect()
    return 0 if result.wasSuccessful() else 1


@contextmanager
def native_test_lock():
    """One exposed Qt test process at a time across concurrent audit runs."""
    if os.name!='nt' or os.environ.get('RELEASE_QT_PLATFORM','offscreen')!='windows':
        yield;return
    import msvcrt
    path=ROOT/'reports'/'.native_regression.lock';path.parent.mkdir(exist_ok=True)
    with path.open('a+b') as handle:
        handle.seek(0);handle.write(b'0');handle.flush()
        while True:
            try:
                handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1);break
            except OSError:time.sleep(.1)
        try:yield
        finally:
            handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)


def run(module,timeout):
    env=os.environ.copy();env['QT_QPA_PLATFORM']=os.environ.get('RELEASE_QT_PLATFORM','offscreen');env['PYTHONIOENCODING']='utf-8'
    env['IDOL_MANAGER_USER_DATA']=str(OUT/'isolated_profiles'/module)
    start=time.monotonic()
    with native_test_lock(),(OUT/(module+'.log')).open('w',encoding='utf8') as log:
        start=time.monotonic()
        p=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--child',module],cwd=ROOT,env=env,
            stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        (OUT/(module+'.process.json')).write_text(json.dumps(dict(pid=p.pid,module=module)),encoding='utf8')
        try:
            code=p.wait(timeout=timeout);status='PASS' if code==0 else 'FAIL'
        except subprocess.TimeoutExpired:
            # Windows venv launchers may own a second Python process. Terminate
            # this exact subprocess tree, never other Python or game processes.
            if os.name=='nt':
                subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=log,stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW,timeout=15)
            if p.poll() is None:p.kill()
            p.wait(timeout=15);status='TIMEOUT';code=None
    data=dict(module=module,status=status,returncode=code,seconds=round(time.monotonic()-start,2))
    path=OUT/(module+'.json')
    if path.exists():data.update(json.loads(path.read_text(encoding='utf8')))
    print(module,status,flush=True)
    if status!='PASS':
        print((OUT/(module+'.log')).read_text(encoding='utf8',errors='replace')[-16000:],flush=True)
    return data


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--child');parser.add_argument('--timeout',type=int,default=60)
    parser.add_argument('--modules',nargs='*');parser.add_argument('--workers',type=int,default=3);args=parser.parse_args();OUT.mkdir(parents=True,exist_ok=True)
    if args.child:raise SystemExit(child(args.child))
    modules=args.modules or ['tests.'+p.stem for p in sorted((ROOT/'tests').glob('test_*.py'))]
    results=[]
    with ThreadPoolExecutor(max_workers=max(1,args.workers)) as pool:
        for future in as_completed([pool.submit(run,m,args.timeout) for m in modules]):
            results.append(future.result())
            (OUT/'regression.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(dict(modules=len(results),passed=sum(r['status']=='PASS' for r in results),
        tests=sum(r.get('tests',0) for r in results),issues=[r['module'] for r in results if r['status']!='PASS'])))
    raise SystemExit(0 if all(r['status']=='PASS' for r in results) else 1)
