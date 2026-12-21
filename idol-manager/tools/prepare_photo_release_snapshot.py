"""Select the verified photo-release code and existing photo assets only."""
import base64,hashlib,json,re,sys
from pathlib import Path
from prepare_github_release_snapshot import files,data,ROOT
sys.path.insert(0,str(ROOT))
from idol_manager.catalog import SUPPORTED_EXTENSIONS
VERSION=re.search(r"setApplicationVersion\(['\"]([^'\"]+)",(ROOT/'idol_manager/app.py').read_text(encoding='utf8')).group(1)
MANIFEST='release_manifest_'+VERSION.replace('.','_')+'.json'


def selected():
    result=set(files())
    result.update(p for p in (ROOT/'assets/idols').rglob('*') if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS)
    result.update((ROOT/'tests').glob('*.py'))
    for name in ('verify_photo_release.py','release_regression_check.py','verify_release_compatibility.py',
                 'verify_special_season.py','verify_postseason_season.py','simulate_game.py','followup_long_run.py',
                 'prepare_photo_release_snapshot.py','prepare_github_release_snapshot.py'):
        result.add(ROOT/'tools'/name)
    result.add(ROOT/('packaging/release_notes_'+VERSION.replace('.','')+'.txt'))
    return sorted(result)


if __name__=='__main__':
    if sys.argv[1:2]==['read']:
        allowed=set(selected())|{ROOT/MANIFEST};result=[]
        for name in sys.argv[2:]:
            path=ROOT/name;assert path in allowed
            blob=data(path)
            try:result.append(dict(path=name,content=blob.decode('utf8')))
            except UnicodeDecodeError:result.append(dict(path=name,base64=base64.b64encode(blob).decode('ascii')))
        print(json.dumps(result))
    else:
        result=[]
        for path in selected():
            blob=data(path);result.append(dict(path=path.relative_to(ROOT).as_posix(),bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest(),git_sha=hashlib.sha1(b'blob '+str(len(blob)).encode()+b'\0'+blob).hexdigest()))
        path=ROOT/MANIFEST;path.write_text(json.dumps(dict(version=VERSION,edition='photo',files=[dict(path=r['path'],sha256=r['sha256']) for r in result]),ensure_ascii=False,indent=2),encoding='utf8')
        blob=path.read_bytes();result.append(dict(path=MANIFEST,bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest(),git_sha=hashlib.sha1(b'blob '+str(len(blob)).encode()+b'\0'+blob).hexdigest()))
        print(json.dumps(result))
