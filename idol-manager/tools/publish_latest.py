"""Atomically publish a complete local ZIP; Drive Desktop handles syncing."""
from pathlib import Path,PurePosixPath
import argparse,hashlib,json,os,re,shutil,uuid,zipfile
ROOT=Path(__file__).resolve().parents[1]

def validate_archive(path):
    forbidden={'saves','backups','data','.venv','venv','__pycache__','cache','reports','tests','diagnostics','user_assets'}
    with zipfile.ZipFile(path) as z:
        names=set(z.namelist())
        required={'IDOL_Manager/IDOL_Manager.exe','IDOL_Manager/VERSION.txt',
                  'IDOL_Manager/_internal/config/generation.json','IDOL_Manager/_internal/config/season_schedule.json'}
        if not required<=names:raise ValueError('실행 파일·버전 또는 필수 설정이 없는 배포 ZIP입니다.')
        for name in names:
            parts=PurePosixPath(name.replace('\\','/')).parts
            if not parts or parts[0]!='IDOL_Manager' or '..' in parts or any(p.lower() in forbidden for p in parts):raise ValueError('배포 금지 경로: '+name)
            if name.lower().endswith(('.db','.sqlite','.sqlite3','.sqlite3-wal','.sqlite3-shm','.db-wal','.db-shm','.py','.pyc','.log')):raise ValueError('배포 금지 파일: '+name)
        if z.testzip() is not None:raise ValueError('ZIP 무결성 검사 실패')
        return z.read('IDOL_Manager/VERSION.txt').decode('utf-8-sig').strip()

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()

def publish(archive,directory=None,*,filename='IDOL_Manager_Latest.zip'):
    if filename not in ('IDOL_Manager_Latest.zip','IDOL_Manager_PrivateTest_Latest.zip') and not re.fullmatch(r'IDOL_Manager-\d+\.\d+\.\d+-(?:Photos|PrivateVirtual)-Windows-x64\.zip',filename):
        raise ValueError('지원하지 않는 배포 파일명입니다.')
    source=Path(archive).resolve();directory=Path(directory or ROOT/'releases').resolve()
    directory.mkdir(parents=True,exist_ok=True)
    target=directory/filename
    if source==target:raise ValueError('원본 ZIP과 게시 대상이 같을 수 없습니다.')
    temporary=directory/f'.{Path(filename).stem}.{uuid.uuid4().hex}.tmp'
    try:
        shutil.copyfile(source,temporary)
        version=validate_archive(temporary)
        checksum=digest(temporary)
        if checksum!=digest(source):raise ValueError('ZIP 복사 해시 불일치')
        # Same-directory replacement: a failed copy/check never touches Latest.
        os.replace(temporary,target)
        return dict(path=str(target),version=version,sha256=checksum,bytes=target.stat().st_size)
    finally:temporary.unlink(missing_ok=True)

def publish_release(archive,*,root=ROOT):
    """Keep the local release and explicitly mirror it into Drive Desktop's mount."""
    root=Path(root)
    config=root/'packaging'/'publish_destination.json'
    destination=Path(json.loads(config.read_text(encoding='utf-8'))['google_drive_directory'])
    if not destination.is_absolute() or not destination.parent.is_dir():
        raise OSError('Google Drive 배포 폴더에 접근할 수 없습니다: '+str(destination.parent))
    local=publish(archive,root/'releases')
    drive=publish(local['path'],destination)
    if local['sha256']!=drive['sha256']:raise ValueError('Google Drive 배포 해시 불일치')
    return dict(**local,google_drive=drive)


def publish_versioned_release(archive,*,root=ROOT):
    """Add a named version without changing or replacing older distributions."""
    archive=Path(archive);root=Path(root);name=archive.name
    if not re.fullmatch(r'IDOL_Manager-\d+\.\d+\.\d+-(?:Photos|PrivateVirtual)-Windows-x64\.zip',name):raise ValueError('버전 번호가 포함된 배포 파일명만 허용합니다.')
    if validate_archive(archive)!=name.split('-')[1]:raise ValueError('ZIP 파일명과 내부 버전이 다릅니다.')
    drive=Path(json.loads((root/'packaging/publish_destination.json').read_text(encoding='utf8'))['google_drive_directory'])
    directories=(root/'releases',drive)
    if not all(p.is_dir() for p in directories):raise OSError('기존 배포 폴더에 접근할 수 없습니다.')
    checksum=digest(archive)
    for directory in directories:
        target=directory/name
        if target.exists() and digest(target)!=checksum:raise ValueError('같은 버전의 다른 배포본은 덮어쓰지 않습니다: '+str(target))
    copies=[publish(archive,directory,filename=name) for directory in directories]
    for directory in directories:(directory/(name+'.sha256')).write_text(checksum+'  '+name+'\n',encoding='utf8')
    return dict(local=copies[0],google_drive=copies[1],cloud_sync_confirmed=False)


def publish_private_release(archive,*,root=ROOT):
    """Publish separately from the preserved normal Latest; never create a Drive mount."""
    root=Path(root);local_dir=root/'releases'
    if not local_dir.is_dir():raise OSError('기존 releases 폴더가 없습니다.')
    with zipfile.ZipFile(archive) as z:
        names=set(z.namelist());base='IDOL_Manager/_internal/assets/pixel_idols/customize_v001/'
        required={base+folder+'/'+prefix+f'{i:02}.png' for folder,prefix in (('hair','H'),('eyes','E'),('mouths','M')) for i in range(1,21)}
        required|={base+name for name in ('parts.json','palette.json','hair_fit.json','combination_rules.json')}
        required|={'IDOL_Manager/_internal/base_library.zip','IDOL_Manager/THIRD_PARTY_NOTICES.txt'}
        if not required<=names or any('/assets/idols/' in n.lower() for n in names):raise ValueError('가상 배포 리소스 누락 또는 실사 이미지 포함')
    local=publish(archive,local_dir,filename='IDOL_Manager_PrivateTest_Latest.zip')
    config=root/'packaging/publish_destination.json';drive=None
    if config.is_file():
        destination=Path(json.loads(config.read_text(encoding='utf8'))['google_drive_directory'])
        if destination.is_absolute() and destination.is_dir():drive=publish(archive,destination,filename='IDOL_Manager_PrivateTest_Latest.zip')
    return dict(**local,google_drive=drive,cloud_sync_confirmed=False)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('archive',type=Path);args=parser.parse_args()
    print(json.dumps(publish_release(args.archive),ensure_ascii=False))
