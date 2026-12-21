"""Package the verified EXE and media only; never includes live saves."""
from pathlib import Path
import argparse,hashlib,importlib.metadata as metadata,json,os,re,shutil,sys,uuid,zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from idol_manager.catalog import scan_idols,SUPPORTED_EXTENSIONS
from idol_manager.bgm_catalog import scan_music
from idol_manager.migrations import SCHEMA_VERSION

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def executable_version(path):
    import ctypes
    api=ctypes.windll.version
    size=api.GetFileVersionInfoSizeW(str(path),None)
    if not size:raise ValueError('EXE 버전 정보를 읽을 수 없습니다.')
    data=ctypes.create_string_buffer(size)
    if not api.GetFileVersionInfoW(str(path),0,size,data):raise ValueError('EXE 버전 조회 실패')
    address=ctypes.c_void_p();length=ctypes.c_uint()
    if not api.VerQueryValueW(data,'\\',ctypes.byref(address),ctypes.byref(length)):raise ValueError('EXE 버전 형식 오류')
    info=ctypes.cast(address,ctypes.POINTER(ctypes.c_uint32*13)).contents
    return f'{info[2]>>16}.{info[2]&65535}.{info[3]>>16}'

def remove_staging(staging):
    import stat
    staging=Path(staging).resolve();base=(ROOT/'build').resolve()
    if staging.parent!=base or not staging.name.startswith('friend_release_'):
        raise ValueError('Invalid release staging path')
    def retry_readonly(operation,path,error):
        target=Path(path)
        if not isinstance(error,PermissionError) or target.is_symlink() or not target.resolve().is_relative_to(staging):raise error
        if not (target.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY):raise error
        os.chmod(target,stat.S_IWRITE);operation(path)
    shutil.rmtree(staging,onexc=retry_readonly)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--build-dir',type=Path,default=ROOT/'dist/release_ai_trades/IDOL_Manager');parser.add_argument('--no-publish',action='store_true');parser.add_argument('--edition',choices=('photo','virtual'),default='photo');args=parser.parse_args()
    version=re.search(r"setApplicationVersion\(['\"]([^'\"]+)", (ROOT/'idol_manager/app.py').read_text(encoding='utf-8')).group(1)
    source=args.build_dir.resolve()
    staging=ROOT/'build'/('friend_release_'+uuid.uuid4().hex);stage=staging/'IDOL_Manager'
    archive=ROOT/f'dist/IDOL_Manager-{version}-{"Photos" if args.edition=="photo" else "PrivateVirtual"}-Windows-x64.zip'
    if archive.exists():raise ValueError('이미 존재하는 배포 ZIP을 덮어쓰지 않습니다.')
    temporary=archive.with_name(archive.name+'.'+uuid.uuid4().hex+'.tmp')
    report=ROOT/'reports'/('friend_release_'+version.replace('.','_'));report.mkdir(parents=True,exist_ok=True)
    if not (source/'IDOL_Manager.exe').is_file():raise ValueError('Build the release EXE first')
    if executable_version(source/'IDOL_Manager.exe')!=version:raise ValueError('소스와 EXE 버전이 다릅니다. 빌드한 뒤 배포하세요.')
    if not (source/'VERSION.txt').exists():(source/'VERSION.txt').write_text(version,encoding='utf-8')
    if (source/'VERSION.txt').read_text(encoding='utf-8-sig').strip()!=version:raise ValueError('Unexpected EXE version')
    forbidden={'.db','.sqlite','.sqlite3','.py','.pyc','.log'}
    for p in source.rglob('*'):
        if p.is_file() and (p.suffix.lower() in forbidden or p.is_symlink() or (args.edition!='photo' and 'assets/idols/' in p.relative_to(source).as_posix())):raise ValueError('Unexpected build file: '+str(p))
    shutil.copytree(source,stage)
    # Collect notices from the actual build environment, independently of old
    # dist folders that may have been safely cleaned since the last release.
    licenses=stage/'LICENSES';licenses.mkdir(exist_ok=True);packages=[]
    for name in ('pyside6_essentials','pyside6_addons','shiboken6','pyinstaller'):
        distribution=metadata.distribution(name)
        packages.append(dict(name=name,version=distribution.version,license=distribution.metadata.get('License-Expression') or distribution.metadata.get('License','')))
        for item in distribution.files or []:
            if '/licenses/' in str(item).replace('\\','/'):
                source_license=Path(distribution.locate_file(item))
                if source_license.is_file():shutil.copy2(source_license,licenses/(name+'_'+source_license.name))
    python_license=Path(sys.base_prefix)/'LICENSE.txt'
    if python_license.is_file():shutil.copy2(python_license,licenses/'PYTHON_LICENSE.txt')
    for source_license in (ROOT/'packaging/licenses').glob('*.txt'):shutil.copy2(source_license,licenses/source_license.name)
    (stage/'THIRD_PARTY_NOTICES.txt').write_text(json.dumps(packages,ensure_ascii=False,indent=2)+'\n\nPython/Qt/PySide/Shiboken/PyInstaller 런타임을 포함합니다. 관련 라이선스 원문은 LICENSES 폴더에 있습니다.\n기획사 로고·타이틀·음악을 포함한 비공개 시험 배포판이며 공개 배포 승인을 의미하지 않습니다.\n',encoding='utf8')
    media=[]
    for category in (('idols',) if args.edition=='photo' else ())+('agencies','title','audio'):
        allowed={'.mp3','.wav'} if category=='audio' else SUPPORTED_EXTENSIONS
        for p in sorted((ROOT/'assets'/category).rglob('*')):
            if not p.is_file() or p.suffix.lower() not in allowed:continue
            if p.is_symlink():raise ValueError('Linked media is not packaged')
            relative=p.relative_to(ROOT);target=stage/'_internal'/relative
            target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
            if digest(p)!=digest(target):raise ValueError('Media copy mismatch')
            media.append(dict(path=relative.as_posix(),sha256=digest(p)))
    (stage/'README_실행안내.txt').write_text(f'''IDOL Manager {version} · Windows x64 배포판

1. ZIP 파일을 폴더 전체로 압축 해제하세요.
2. IDOL_Manager 폴더 안의 IDOL_Manager.exe를 실행하세요.
3. 시작 화면의 새 게임에서 슬롯 1 또는 슬롯 2를 선택하세요.

Python을 별도로 설치할 필요가 없습니다.
압축 파일 안에서 바로 실행하지 마세요.
EXE만 옮기지 말고 _internal과 LICENSES 등 같은 폴더의 파일을 함께 유지하세요.
{'기존 아이돌 사진을 사용하는 사진 기반 배포판입니다. 신규 픽셀 비주얼을 기본 적용하지 않습니다.' if args.edition=='photo' else '픽셀 아이돌을 사용하는 가상 모드 배포판입니다.'}
기획사 로고, 타이틀 및 음악이 포함됩니다.
개인 세이브, 개발용 DB, 백업, 테스트 자료는 포함하지 않았습니다.

이번 버전: 기존 사진 기반 신규 게임, 시즌 준비 2주 일정, 연습생 훈련소와 잠재력 격차별 성장, AI 예산·육성·기존 성향 연결, 항목별 예상 지출을 포함합니다.
기존 세이브는 저장된 사진/가상 모드를 유지합니다. 이미지나 게임 화면 디자인을 새로 제작하지 않았습니다.
저장 구조는 DB{SCHEMA_VERSION}입니다. 기존 저장본의 진행 중인 일정은 보존하고 저장된 전환 정책에 따라 다음 시즌부터 새 일정을 적용합니다.
저장본을 불러올 때 필요한 버전 변환 전에 백업을 생성합니다. DB{SCHEMA_VERSION}로 저장된 파일은 이를 지원하지 않는 이전 실행 파일에서 열 수 없습니다.
은퇴 이후 능력치 변화 방지는 이번 실행 파일부터 적용됩니다. 과거 은퇴자의 수치를 자동으로 되돌리지는 않습니다.

저장 데이터와 사용자 설정은 각 PC의 %LOCALAPPDATA%\\IDOL_Manager에 저장됩니다.
시작 화면은 불러오기 / 새 게임이며 저장 슬롯은 2칸입니다.
처음 실행하는 PC는 빈 슬롯에서 시작합니다.
이미 같은 게임을 사용한 PC라면 해당 PC의 기존 슬롯이 표시될 수 있습니다.
새 게임을 만들 때 사용 중인 슬롯을 선택하면 덮어쓰기 확인을 주의해서 읽으세요.

BGM은 게임 상단의 ♪ BGM에서 음소거·볼륨·재생을 조절할 수 있습니다.
사용자가 추가하는 사진·음악은 %LOCALAPPDATA%\\IDOL_Manager\\user_assets에 넣을 수 있습니다.
기존 저장 파일은 별도로 가져오기 기능을 사용할 때만 선택하세요.
''',encoding='utf-8-sig')
    files=[]
    for p in sorted(stage.rglob('*')):
        if not p.is_file():continue
        rel=p.relative_to(stage)
        if p.suffix.lower() in forbidden or any(x.lower() in ('saves','backups','reports','tests','diagnostics','cache','user_assets') for x in rel.parts):raise ValueError('Private payload: '+str(rel))
        files.append(dict(path=rel.as_posix(),bytes=p.stat().st_size,sha256=digest(p)))
    (stage/'SHA256SUMS.txt').write_text(''.join(f["sha256"]+'  '+f["path"]+'\n' for f in files),encoding='utf-8')
    with zipfile.ZipFile(temporary,'x') as z:
        for p in sorted(stage.rglob('*')):
            if p.is_file():
                compression=zipfile.ZIP_STORED if p.suffix.lower() in {'.jpg','.jpeg','.png','.webp','.mp3'} else zipfile.ZIP_DEFLATED
                z.write(p,'IDOL_Manager/'+p.relative_to(stage).as_posix(),compress_type=compression,compresslevel=6)
    with zipfile.ZipFile(temporary) as z:
        if z.testzip() is not None:raise ValueError('ZIP CRC failure')
    os.replace(temporary,archive)
    from tools.publish_latest import publish_versioned_release
    published=None if args.no_publish else publish_versioned_release(archive)
    summary=dict(version=version,archive=str(archive),bytes=archive.stat().st_size,sha256=digest(archive),
        images=scan_idols(stage/'_internal').image_count,people=len(scan_idols(stage/'_internal').people),
        bgm={k:len(v) for k,v in scan_music(stage/'_internal',extra_folder=report/'empty_music').items()},
        files=len(files)+1,crc='PASS',private_payload='NONE',published=published)
    (report/'manifest.json').write_text(json.dumps(dict(summary=summary,files=files,original_media=media),ensure_ascii=False,indent=2),encoding='utf-8')
    archive.with_suffix('.zip.sha256').write_text(summary['sha256']+'  '+archive.name+'\n',encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))
    remove_staging(staging)

if __name__=='__main__':main()
