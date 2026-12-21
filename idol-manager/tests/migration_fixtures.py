"""Remove only the new extension when reconstructing old schemas in temp DBs."""
from contextlib import contextmanager,closing

def historical_copy(source_path,destination_path,version):
    """Reconstruct an actual v1..42 schema in a disposable test DB only."""
    import sqlite3
    from idol_manager import migrations as m
    if not 1<=version<=42:raise ValueError('Historical fixture supports v1..42')
    with closing(sqlite3.connect(':memory:')) as old,closing(sqlite3.connect(source_path)) as source:
        old.row_factory=sqlite3.Row
        for number in range(1,min(version,25)+1):
            if number==13:m.rebuild_contracts(old)
            for statement in getattr(m,f'V{number}_STATEMENTS'):old.execute(statement)
            if number==3:
                for statement in m.V3_PLAYER_STATEMENTS:old.execute(statement)
            if number==4:
                for operation in ('INSERT','UPDATE'):old.execute(m._capacity_trigger(operation))
            if number==5:m._migrate_game_clock_v5(old)
            if number==10:m.leader_guards(old)
        extensions={26:('franchise','V26_STATEMENTS'),28:('maintenance_conditions','V28_STATEMENTS'),
            29:('virtual_world','V29_STATEMENTS'),30:('customization','V30_STATEMENTS'),
            32:('postseason_operations','V32_STATEMENTS'),33:('maintenance_conditions','V33_STATEMENTS'),
            35:('offseason_policy','V35_STATEMENTS'),42:('trainee_camp','V42_STATEMENTS')}
        installers={27:('squad_calendar','install_vacancy_guard'),31:('season30_schema','install'),
            36:('offseason_policy','install_week_schedule'),38:('preparation_calendar','install'),
            39:('midseason_market','install'),40:('trainee_roster','install'),41:('trainee_roster','install_guards')}
        import importlib
        for number in range(26,version+1):
            if number in extensions:
                module,constant=extensions[number]
                for statement in getattr(importlib.import_module('idol_manager.'+module),constant):old.execute(statement)
            if number in installers:
                module,function=installers[number]
                getattr(importlib.import_module('idol_manager.'+module),function)(old)
        triggers=old.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'").fetchall()
        for name,_ in triggers:old.execute(f'DROP TRIGGER "{name}"')
        tables=[r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for table in tables:
            columns=[r[1] for r in old.execute(f'PRAGMA table_info("{table}")')]
            names=','.join('"'+col+'"' for col in columns)
            old.execute(f'DELETE FROM "{table}"')
            rows=source.execute(f'SELECT {names} FROM "{table}"').fetchall()
            old.executemany(f'INSERT INTO "{table}" ({names}) VALUES ({",".join("?" for _ in columns)})',rows)
        for _,sql in triggers:old.execute(sql)
        old.execute(f'PRAGMA user_version={version}');old.commit()
        with closing(sqlite3.connect(destination_path)) as destination:old.backup(destination)

@contextmanager
def fail_new_game(db):
    with closing(db.connect()) as c,c:c.execute("CREATE TRIGGER qa_replace_failure BEFORE INSERT ON idols BEGIN SELECT RAISE(ABORT,'injected');END")
    try:yield
    finally:
        with closing(db.connect()) as c,c:c.execute('DROP TRIGGER qa_replace_failure')
def drop_development(c):
    drop_finance(c)
    for table in ('development_trials','development_results','development_days','development_settlements','development_runtime'):c.execute(f'DROP TABLE IF EXISTS {table}')


def drop_finance(c):
    drop_market(c)
    from idol_manager.finance_schema import FINANCE_TABLES
    c.execute('DROP TRIGGER IF EXISTS finance_pro_debut')
    c.execute('DROP INDEX IF EXISTS finance_roles_period')
    for table in FINANCE_TABLES:c.execute(f'DROP TABLE IF EXISTS {table}')

def drop_founding(c):
    for table in ('ai_trade_messages','ai_trade_windows','ai_trade_checks'):c.execute(f'DROP TABLE IF EXISTS {table}')
    row=c.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name='finance_pro_debut'").fetchone()
    if row and 'founding_setup' in row[0]:
        c.execute('DROP TRIGGER finance_pro_debut')
        c.execute(row[0].replace("AND NOT EXISTS(SELECT 1 FROM founding_setup WHERE game_id=1 AND status IN ('pending','active'))",''))
    for table in ('trainee_rounds','trainee_submission_keys','trainee_results','trainee_applications','trainee_sheets','trainee_weeks','trainee_rng','founding_contracts','founding_setup'):
        c.execute(f'DROP TABLE IF EXISTS {table}')

def drop_market(c):
    drop_founding(c)
    for table in ('annual_turns','annual_pool','annual_sessions','annual_secrets','annual_entries','annual_intakes','annual_runtime','annual_assets'):
        c.execute(f'DROP TABLE IF EXISTS {table}')
    for trigger in ('health_range_insert','health_range_update'):c.execute(f'DROP TRIGGER IF EXISTS {trigger}')
    for table in ('award_outcomes','individual_awards','season_awards','award_regular_rosters','award_match_selections'):
        c.execute(f'DROP TABLE IF EXISTS {table}')
    from idol_manager.market_schema import MARKET_TABLES
    c.execute('DROP TRIGGER IF EXISTS market_no_pro_to_trainee')
    c.execute('DROP INDEX IF EXISTS unique_periodic_finance')
    c.execute('DROP INDEX IF EXISTS market_contract_person_period')
    for table in MARKET_TABLES:c.execute(f'DROP TABLE IF EXISTS {table}')


def current_rows(table,rows):
    """Only the explicitly approved v15 health cap changes legacy idol rows."""
    if table=='idols':return sorted((r[0],r[1],min(90,r[2]),*r[3:]) for r in rows)
    return rows


def drop_finals(c):
    drop_development(c)
    for operation in ('insert','update'):c.execute(f'DROP TRIGGER IF EXISTS squad_leader_{operation}_guard')
    # Restore the old Monday guard, since legacy migration fixtures may keep v5.
    for operation in ('INSERT','UPDATE'):
        c.execute(f'''CREATE TRIGGER squad_leader_{operation.lower()}_guard BEFORE {operation} ON squad_leaders BEGIN
            SELECT CASE WHEN (SELECT absolute_day%7 FROM game_clock WHERE game_id=1)!=0 THEN RAISE(ABORT,'Monday only') END;
            SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM roster_memberships WHERE person_id=NEW.person_id AND agency_id=NEW.agency_id AND career_status=NEW.squad)
                THEN RAISE(ABORT,'Invalid leader') END; END''')
    for table in ('final_contests','final_series','season_honors','season_finals','calendar_v9_archive'):c.execute(f'DROP TABLE IF EXISTS {table}')


def migrated_rows(c,table,rows,columns=None):
    """Expected legacy values after the documented v15/v25 conversions only."""
    import json
    from idol_manager.season32_schema import DATE_COLUMNS,map_day,json_dates
    columns=columns or [r[1] for r in c.execute(f'PRAGMA table_info("{table}")')]
    result=[]
    for row in rows:
        values=[]
        for column,value in zip(columns,row):
            if column in DATE_COLUMNS:value=map_day(value)
            elif column.endswith('_json') and value is not None:
                try:
                    before=json.loads(value);after=json_dates(before)
                    if before!=after:value=json.dumps(after,ensure_ascii=False)
                except (ValueError,TypeError):pass
            if table=='idols' and column=='health':value=min(value,90)
            values.append(value)
        result.append(tuple(values))
    return sorted(result)


def assert_preserved(test,old_path,database,*,tables=None):
    """Compare every historical column, permitting only documented conversions."""
    import sqlite3,json
    from pathlib import Path
    with closing(sqlite3.connect(Path(old_path).resolve().as_uri()+'?mode=ro',uri=True)) as old,closing(database.connect()) as new:
        version=old.execute('PRAGMA user_version').fetchone()[0]
        names=tables or [r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        adjustments=[]
        for table,column,threshold,key in [('calendar31_archive','details_json',31,'future_contract_deadlines'),('preparation_calendar','archive_json',38,'future_contract_deadlines')]:
            if version<threshold:
                row=new.execute('SELECT '+column+' FROM '+table+' LIMIT 1').fetchone()
                if row:adjustments+=json.loads(row[0]).get(key,[])
        for table in names:
            columns=[r[1] for r in old.execute('PRAGMA table_info("'+table+'")')]
            selected=','.join('"'+name+'"' for name in columns)
            before=[tuple(r) for r in old.execute('SELECT '+selected+' FROM "'+table+'"')]
            expected=migrated_rows(new,table,before,columns) if version<25 else sorted(before)
            if table in ('development_runtime','finance_runtime') and version<24:
                index=columns.index('rules_json');updated=[]
                for row in expected:
                    values=list(row);rules=json.loads(values[index])
                    if table=='development_runtime':
                        if version<22:
                            rules['version']='development-2-training';rules['weekly_basic']['second_team_skills']=3
                        rules.update(annual_age_increase=2,age_increase_regular_weeks=[12,24])
                    elif version<22:rules['optional_focus_training']='tuesday_confirmation_paid_once'
                    values[index]=json.dumps(rules,ensure_ascii=False);updated.append(tuple(values))
                expected=sorted(updated)
            if table=='game_clock' and version<25 and old.execute("SELECT 1 FROM sqlite_master WHERE name='founding_setup'").fetchone():
                setup=old.execute("SELECT prep_day FROM founding_setup WHERE status IN ('pending','active')").fetchone()
                if setup:
                    expected=[tuple(setup[0] if col=='absolute_day' else value for col,value in zip(columns,r)) for r in expected]
            if table=='finance_contracts' and adjustments:
                expected=[list(r) for r in expected];id_index=columns.index('id');end_index=columns.index('end_day')
                for item in adjustments:
                    for r in expected:
                        if r[id_index]==item['contract_id']:
                            test.assertEqual(r[end_index],item['old_end_day']);r[end_index]=item['new_end_day']
                expected=sorted(tuple(r) for r in expected)
            actual=sorted(tuple(r) for r in new.execute('SELECT '+selected+' FROM "'+table+'"'))
            def canonical(records):
                result=[]
                for row in records:
                    values=list(row)
                    for i,col in enumerate(columns):
                        if col.endswith('_json') and values[i] is not None:
                            try:values[i]=json.dumps(json.loads(values[i]),sort_keys=True,ensure_ascii=False)
                            except (ValueError,TypeError):pass
                    result.append(tuple(values))
                return sorted(result)
            test.assertEqual(canonical(expected),canonical(actual),table)
