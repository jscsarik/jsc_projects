"""Select approved runtime/build files only; omit live data and diagnostics."""
import base64,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def files():
    result=[]
    for folder,pattern in (('idol_manager','*.py'),('config','*'),('assets/agencies','*'),('assets/title','*'),('assets/audio','*'),('packaging/licenses','*.txt')):
        result.extend(p for p in (ROOT/folder).rglob(pattern) if p.is_file() and '__pycache__' not in p.parts)
    pixel=ROOT/'assets/pixel_idols/customize_v001'
    for folder in ('bases','hair','eyes','mouths','masks'):result.extend((pixel/folder).glob('*.png'))
    result.extend(pixel/name for name in ('parts.json','palette.json','hair_fit.json','combination_rules.json'))
    for name in ('main.py','IDOL_Manager.spec','requirements.txt','requirements-build.txt','packaging/windows_version.txt','packaging/release_notes_0380.txt',
        'tools/make_game_icon.py','tools/build_start_menu.ps1','tools/package_friend_release.py','tools/publish_latest.py','tools/verify_private_release.py','tools/verify_release_snapshot.py',
        'tests/__init__.py','tests/game_fixtures.py','tests/test_development.py'):
        path=ROOT/name
        if path.exists():result.append(path)
    return sorted(set(result))


def data(path):
    if path.as_posix().endswith('customize_v001/parts.json'):
        obj=json.loads(path.read_text(encoding='utf8'))
        for key in ('source_reference','expansion_sources'):obj.pop(key,None)
        return json.dumps(obj,ensure_ascii=False,indent=2).encode('utf8')
    return path.read_bytes()


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='read':
        records=[]
        for name in sys.argv[2:]:
            path=ROOT/name
            assert path in files() or name=='release_manifest_0_38_0.json'
            blob=data(path)
            try:records.append(dict(path=name,content=blob.decode('utf8')))
            except UnicodeDecodeError:records.append(dict(path=name,base64=base64.b64encode(blob).decode('ascii')))
        print(json.dumps(records))
    else:
        records=[]
        for path in files():
            blob=data(path);records.append(dict(path=path.relative_to(ROOT).as_posix(),bytes=len(blob),
                sha256=hashlib.sha256(blob).hexdigest(),git_sha=hashlib.sha1(b'blob '+str(len(blob)).encode()+b'\0'+blob).hexdigest()))
        (ROOT/'release_manifest_0_38_0.json').write_text(json.dumps(dict(version='0.38.0',files=[dict(path=r['path'],sha256=r['sha256']) for r in records]),ensure_ascii=False,indent=2),encoding='utf8')
        path=ROOT/'release_manifest_0_38_0.json';blob=path.read_bytes();records.append(dict(path=path.name,bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest(),git_sha=hashlib.sha1(b'blob '+str(len(blob)).encode()+b'\0'+blob).hexdigest()))
        print(json.dumps(records))
