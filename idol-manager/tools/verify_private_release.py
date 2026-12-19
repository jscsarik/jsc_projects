"""Launch actual source/frozen application in a marked disposable profile."""
from pathlib import Path
import argparse,json,os,sys,subprocess,hashlib
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from idol_manager.virtual_world import ASSET_VERSION,CUSTOMIZED_ASSET_VERSION,LEGACY_CUSTOMIZED_ASSET_VERSION,GENERATED_ASSET_VERSION,PREVIOUS_CUSTOMIZED_ASSET_VERSION,PREVIOUS_GENERATED_ASSET_VERSION,COMPACT_CUSTOMIZED_ASSET_VERSION,COMPACT_GENERATED_ASSET_VERSION
from idol_manager.portraits import render_pixel,pixel_engine

def main():
    p=argparse.ArgumentParser();p.add_argument('--exe',type=Path);p.add_argument('--profile',type=Path,required=True);p.add_argument('--resume',action='store_true');p.add_argument('--diagnostics-only',action='store_true');args=p.parse_args()
    profile=args.profile.resolve();allowed=[(ROOT/'reports/virtual_stage5_20261123').resolve(),Path.home()/'Documents/Codex/IDOLManager_PrivateQA_20261123',Path.home()/'AppData/Local/IDOLManager_PrivateQA_20261123']
    assert any(profile.is_relative_to(a) and profile!=a for a in allowed),'Disposable profile outside allowed QA roots'
    profile.mkdir(parents=True,exist_ok=True)
    cases=[]
    for i in range(6):
        config=dict(face_id=f'F{i%4+1:02}',hair_id=f'H{[1,9,15,16,19,20][i]:02}',eye_id=f'E{[1,9,15,19,20,3][i]:02}',mouth_id=f'M{[1,2,3,7,10,20][i]:02}',skin_color=f'skin{i%5+1:02}',hair_color=f'hair{i%7+1:02}',eye_color=f'eye{i%4+1:02}',lip_color=f'lip{i%4+1:02}')
        for version in (ASSET_VERSION,LEGACY_CUSTOMIZED_ASSET_VERSION,PREVIOUS_CUSTOMIZED_ASSET_VERSION,PREVIOUS_GENERATED_ASSET_VERSION,COMPACT_CUSTOMIZED_ASSET_VERSION,COMPACT_GENERATED_ASSET_VERSION,CUSTOMIZED_ASSET_VERSION,GENERATED_ASSET_VERSION):cases.append([version,config])
    target=dict(face_id='F04',hair_id='H15',eye_id='E17',mouth_id='M01',skin_color='skin01',hair_color='hair04',eye_color='eye01',lip_color='lip01')
    for version in (ASSET_VERSION,LEGACY_CUSTOMIZED_ASSET_VERSION,PREVIOUS_CUSTOMIZED_ASSET_VERSION,PREVIOUS_GENERATED_ASSET_VERSION,COMPACT_CUSTOMIZED_ASSET_VERSION,COMPACT_GENERATED_ASSET_VERSION,CUSTOMIZED_ASSET_VERSION,GENERATED_ASSET_VERSION):cases.append([version,target])
    expected=[hashlib.sha256(pixel_engine().raw(render_pixel(case))).hexdigest() for case in cases]
    options=dict(qa_only=True,kind='virtual_release',resume=args.resume,diagnostics_only=args.diagnostics_only,render_cases=cases)
    compatibility=profile/'compatibility_inputs.json'
    if compatibility.exists():options['compatibility']=json.loads(compatibility.read_text(encoding='utf8'))
    (profile/'start-menu-qa.json').write_text(json.dumps(options,ensure_ascii=False),encoding='utf8')
    (profile/'config').mkdir(exist_ok=True);(profile/'config/bgm_settings.json').write_text('{"enabled":false,"muted":true}',encoding='utf8')
    env=os.environ.copy();env['IDOL_MANAGER_USER_DATA']=str(profile);env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
    if args.exe:
        command=[str(args.exe.resolve()),'--self-check','--virtual'];env['PATH']=os.pathsep.join([os.environ.get('SystemRoot','C:/Windows'),str(Path(os.environ.get('SystemRoot','C:/Windows'))/'System32')])
    else:command=[str(ROOT/'.venv/Scripts/python.exe'),str(ROOT/'main.py'),'--self-check','--virtual']
    done=subprocess.run(command,cwd=profile,env=env,timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
    result=json.loads((profile/'logs/release-check.json').read_text(encoding='utf8'))
    assert result['success'] and done.returncode==0,result
    assert [r['sha256'] for r in result['rendered']]==expected,'Source/frozen RGBA mismatch'
    assert result['frozen']==bool(args.exe)
    if args.exe:assert Path(result['resource_root']).is_relative_to(args.exe.resolve().parent)
    result['source_rgba_cases_equal']=len(expected);result['project_source_pythonpath_removed']=True
    filename='resume-validation.json' if args.resume else 'validation.json'
    (profile/filename).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(dict(success=True,profile=str(profile),frozen=result['frozen'],rgba_equal=len(expected),steps=result['steps']),ensure_ascii=True))

if __name__=='__main__':main()
