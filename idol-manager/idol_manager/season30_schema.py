"""DB31: keep every old absolute date; switch only after saved season(s)."""
import json

def install(c):
    c.execute('CREATE TABLE season_calendar(id INTEGER PRIMARY KEY CHECK(id=1),legacy_seasons INTEGER NOT NULL CHECK(legacy_seasons>=0),policy TEXT NOT NULL)')
    c.execute('CREATE TABLE calendar31_archive(id INTEGER PRIMARY KEY CHECK(id=1),details_json TEXT NOT NULL)')
    has_game=c.execute('SELECT 1 FROM game LIMIT 1').fetchone()
    clock=c.execute('SELECT absolute_day FROM game_clock WHERE game_id=1').fetchone()
    legacy=(clock[0]//224+1 if clock else 1) if has_game else 0
    if has_game:
        planned=c.execute('SELECT MAX(season) FROM season_schedules').fetchone()[0]
        finals=c.execute('SELECT MAX(season) FROM final_contests').fetchone()[0]
        legacy=max(legacy,planned or 0,finals or 0)
    c.execute('INSERT INTO season_calendar VALUES (1,?,?)',(legacy,'finish_saved_seasons_then_210'))
    from .game_clock import SeasonCalendar
    calendar=SeasonCalendar(legacy);changes=[]
    if legacy:
        # Only planned future deadlines with explicit contract-season metadata.
        # Completed/past contracts, IDs, salaries, records and current clock stay put.
        for identity,end,season in c.execute('''SELECT x.id,x.end_day,t.end_season FROM finance_contracts x
            JOIN market_terms t ON t.contract_id=x.id WHERE t.end_season>? AND x.end_day>?''',(legacy,legacy*224)).fetchall():
            expected=(season-1)*224+210
            if end!=expected:continue
            target=calendar.start(season)+208
            changes.append(dict(contract_id=identity,old_end_day=end,new_end_day=target,end_season=season))
            c.execute('UPDATE finance_contracts SET end_day=? WHERE id=?',(target,identity))
    c.execute('INSERT INTO calendar31_archive VALUES (1,?)',(json.dumps(dict(legacy_seasons=legacy,future_contract_deadlines=changes),ensure_ascii=False),))
    # Existing vacancy rules used raw modulo 224 inside a stored trigger.
    for name in ('squad_leader_insert_guard','squad_leader_update_guard'):
        row=c.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",(name,)).fetchone()
        if not row:continue
        sql=row[0].replace('absolute_day%224','season_day(absolute_day)').replace('absolute_day>=224','season_of(absolute_day)>1')
        token='(SELECT absolute_day%7 FROM game_clock WHERE game_id=1)=0 OR'
        sql=sql.replace(token,token+''' EXISTS(SELECT 1 FROM game_clock WHERE game_id=1 AND season_of(absolute_day)>(SELECT legacy_seasons FROM season_calendar WHERE id=1) AND season_day(absolute_day) BETWEEN 205 AND 209) OR''',1)
        if sql!=row[0]:c.execute('DROP TRIGGER '+name);c.execute(sql)

def initialize_new_world(c):
    c.execute("UPDATE season_calendar SET legacy_seasons=0,policy='new_world_210' WHERE id=1")
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='preparation_calendar'").fetchone():
        from .preparation_calendar import initialize_new_world as initialize_preparation
        initialize_preparation(c)
    if hasattr(c,'season_calendar'):
        from .game_clock import calendar_for
        from .database import bind_calendar
        del c.season_calendar
        bind_calendar(c,calendar_for(c))
