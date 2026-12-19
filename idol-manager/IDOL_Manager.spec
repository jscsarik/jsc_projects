# PyInstaller onedir. Include existing idol photos for the photo release.
from pathlib import Path
import os,sys,json
# Avoid collecting incompatible DLLs from unrelated developer tools (Poppler ICU).
os.environ['PATH']=os.pathsep.join([str(Path(sys.executable).parent),sys.base_prefix,
    str(Path(os.environ['SystemRoot'])/'System32'),os.environ['SystemRoot']])
from PyInstaller.utils.hooks import collect_submodules
root=Path(SPECPATH)
pixel=root/'assets/pixel_idols/customize_v001'
pixel_data=[(str(p),str(p.parent.relative_to(root))) for folder in ('bases','hair','eyes','mouths','masks') for p in sorted((pixel/folder).glob('*.png'))]
# Runtime metadata only: do not publish developer absolute source paths.
metadata=root/'build/virtual_pixel_metadata';metadata.mkdir(parents=True,exist_ok=True)
parts=json.loads((pixel/'parts.json').read_text(encoding='utf8'))
for key in ('source_reference','expansion_sources'):parts.pop(key,None)
(metadata/'parts.json').write_text(json.dumps(parts,ensure_ascii=False,indent=2),encoding='utf8')
pixel_data += [(str(metadata/'parts.json'),'assets/pixel_idols/customize_v001')]
pixel_data += [(str(pixel/name),'assets/pixel_idols/customize_v001') for name in ('palette.json','hair_fit.json','combination_rules.json')]

a=Analysis([str(root/'main.py')],pathex=[str(root)],binaries=[],
    datas=pixel_data+[(str(root/'config'),'config')]+[(str(root/folder),folder) for folder in ('assets/idols','assets/agencies','assets/title','assets/audio/bgm/title') if (root/folder).is_dir()],hiddenimports=collect_submodules('idol_manager'),
    hookspath=[],runtime_hooks=[],excludes=['apsw','unittest','pytest','tkinter'],noarchive=False)
# The game does not render PDF or provide a virtual keyboard. Avoid unrelated
# image/input plugins and their optional Qt modules in the redistributable.
unused={'qpdf.dll','qt6pdf.dll','qtvirtualkeyboardplugin.dll','qt6virtualkeyboard.dll'}
a.binaries=[entry for entry in a.binaries if Path(entry[0]).name.lower() not in unused]
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='IDOL_Manager',debug=False,
    bootloader_ignore_signals=False,strip=False,upx=False,console=False,disable_windowed_traceback=False,
    version=str(root/'packaging/windows_version.txt'),icon=str(root/'assets/title/logo.ico'))
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='IDOL_Manager')
