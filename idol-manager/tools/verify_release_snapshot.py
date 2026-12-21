"""Validate the exact runtime source/resources selected for GitHub packaging."""
from pathlib import Path
import hashlib,json,sys
from prepare_github_release_snapshot import data as release_data
ROOT=Path(__file__).resolve().parents[1]
manifest=json.loads((ROOT/(sys.argv[1] if len(sys.argv)>1 else 'release_manifest_0_38_0.json')).read_text(encoding='utf8'))
for item in manifest['files']:
    # The build removes developer reference paths from parts.json, while
    # preserving every rendering field and the original artwork files.
    data=release_data(ROOT/item['path'])
    assert hashlib.sha256(data).hexdigest()==item['sha256'],item['path']
print('Verified release snapshot:',len(manifest['files']),'files')
