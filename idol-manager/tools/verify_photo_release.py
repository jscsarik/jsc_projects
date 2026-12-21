"""Launch source/frozen photo release in an explicitly isolated QA profile."""
from pathlib import Path
import argparse,json,os,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--exe',type=Path);parser.add_argument('--profile',type=Path,required=True);parser.add_argument('--resume',action='store_true');args=parser.parse_args()
    profile=args.profile.resolve();allowed=(ROOT/'reports/release_20261219').resolve()
    assert profile.is_relative_to(allowed) and profile!=allowed
    if not args.resume and profile.exists() and any(profile.rglob('*.sqlite3')):
        raise ValueError('새 게임 검사는 비어 있는 별도 테스트 프로필에서만 실행합니다.')
    profile.mkdir(parents=True,exist_ok=True);(profile/'config').mkdir(exist_ok=True)
    (profile/'start-menu-qa.json').write_text(json.dumps(dict(qa_only=True,kind='photo_release',resume=args.resume)),encoding='utf8')
    (profile/'config/bgm_settings.json').write_text('{"enabled":false,"muted":true}',encoding='utf8')
    env=os.environ.copy();env['IDOL_MANAGER_USER_DATA']=str(profile);env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
    if args.exe:
        command=[str(args.exe.resolve()),'--self-check'];env['PATH']=os.pathsep.join([os.environ.get('SystemRoot','C:/Windows'),str(Path(os.environ.get('SystemRoot','C:/Windows'))/'System32')])
    else:command=[str(ROOT/'.venv/Scripts/python.exe'),str(ROOT/'main.py'),'--self-check']
    process=subprocess.Popen(command,cwd=profile,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
    (profile/'qa-process.json').write_text(json.dumps(dict(pid=process.pid,command=command)),encoding='utf8')
    try:code=process.wait(timeout=300)
    except subprocess.TimeoutExpired:
        if os.name=='nt':subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
        if process.poll() is None:process.kill()
        process.wait(timeout=15);raise
    if code:raise RuntimeError('사진 버전 실행 검사 실패: '+str(code)+' · '+str(profile/'logs'))
    result=json.loads((profile/'logs/photo-release-check.json').read_text(encoding='utf8'))
    assert result['success'],result
    assert result['frozen']==bool(args.exe)
    if args.exe:assert Path(result['resource_root']).is_relative_to(args.exe.resolve().parent)
    (profile/('resume-validation.json' if args.resume else 'validation.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(dict(success=True,frozen=result['frozen'],steps=result['steps'],annual=result.get('annual')),ensure_ascii=True))


if __name__=='__main__':main()
