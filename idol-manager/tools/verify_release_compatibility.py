"""Migrate historical project snapshots only; never opens live save slots."""
from contextlib import closing
import hashlib,json,sqlite3,sys,time,os,argparse
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from idol_manager.database import Database
from idol_manager.migrations import SCHEMA_VERSION
OUT=Path(os.environ.get('IDOL_MANAGER_COMPAT_REPORT_DIR',ROOT/'reports/release_20261214/compatibility')).resolve()


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def fingerprint(c,table,columns):
    names=','.join('"'+n.replace('"','""')+'"' for n in columns)
    sql='SELECT '+names+' FROM "'+table.replace('"','""')+'" ORDER BY '+','.join(str(i+1) for i in range(len(columns)))
    digest=hashlib.sha256();count=0
    for row in c.execute(sql):digest.update(repr(tuple(row)).encode());digest.update(b'\n');count+=1
    return dict(rows=count,sha256=digest.hexdigest())


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--sources',nargs='*',type=Path);args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True);reports=[]
    sources=[ROOT/'reports/fictional_identity_stage1_20261122/source_snapshot.sqlite3',
        ROOT/'diagnostics/virtual_stage2_20261122/regular_ui.sqlite3',
        ROOT/'reports/virtual_stage3_game_20261123/game_after_edit.sqlite3']
    if args.sources:sources=[p.resolve() for p in args.sources]
    if not all(p.is_relative_to(ROOT) and p.is_file() for p in sources):raise ValueError('Compatibility inputs must be existing project snapshots')
    protected={'people','idols','abilities','match_results','match_player_stats','match_events',
        'special_player_stats','final_contests','individual_awards','person_stage_names','person_appearances','person_appearance_revisions','fictional_identities'}
    for source in sources:
        source_hash=sha(source)
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as c:
            version=c.execute('PRAGMA user_version').fetchone()[0];target=OUT/f'db{version}_{time.time_ns()}_copy.sqlite3'
            with closing(sqlite3.connect(target)) as dest:c.backup(dest)
        with closing(sqlite3.connect(target)) as c:
            tables={name:[r[1] for r in c.execute('PRAGMA table_info("'+name+'")')] for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
            before={name:fingerprint(c,name,cols) for name,cols in tables.items()}
            c.row_factory=sqlite3.Row
            original_contracts={r['id']:dict(r) for r in c.execute('SELECT * FROM finance_contracts')}
        db=Database(target)
        with closing(db.connect()) as c:
            after={name:fingerprint(c,name,cols) for name,cols in tables.items()}
            changed=[name for name in before if before[name]!=after[name]]
            for name in protected & tables.keys():assert before[name]==after[name],(version,name)
            # DB31 already records explicit future expiry-day conversions when
            # moving from 224-day to 210-day seasons. Verify precisely that
            # existing policy; all other contract fields/rows must match.
            archive=c.execute('SELECT details_json FROM calendar31_archive WHERE id=1').fetchone()
            adjustments=json.loads(archive[0]).get('future_contract_deadlines',[]) if archive and version<31 else []
            prep=c.execute('SELECT archive_json FROM preparation_calendar WHERE game_id=1').fetchone()
            if prep and version<38:adjustments+=json.loads(prep[0]).get('future_contract_deadlines',[])
            for item in adjustments:
                row=original_contracts[item['contract_id']]
                assert row['end_day']==item['old_end_day']
                row['end_day']=item['new_end_day']
            assert original_contracts=={r['id']:dict(r) for r in c.execute('SELECT * FROM finance_contracts')}
            assert c.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
            assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert not c.execute('PRAGMA foreign_key_check').fetchall()
        assert sha(source)==source_hash
        reports.append(dict(from_version=version,to_version=SCHEMA_VERSION,source_snapshot=str(source),copy=str(target),
            original_snapshot_unchanged=True,protected_records_unchanged=True,changed_tables=changed,
            existing_calendar_deadline_adjustments=adjustments,
            compared_tables=len(tables),integrity='ok',foreign_keys='ok',migration_backup=str(db.last_backup_path),
            tables={name:dict(before=before[name],after=after[name]) for name in before}))
        print('DB',version,'->',SCHEMA_VERSION,'verified; changed tables:',changed,flush=True)
    future=OUT/'future.sqlite3'
    with closing(sqlite3.connect(future)) as c:c.execute('PRAGMA user_version='+str(SCHEMA_VERSION+1))
    old=sha(future)
    try:Database(future)
    except RuntimeError:pass
    else:raise AssertionError('Future DB was not rejected')
    assert sha(future)==old
    (OUT/'results.json').write_text(json.dumps(dict(success=True,checks=reports,future_rejected_without_changes=True),ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':main()
