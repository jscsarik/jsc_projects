"""Versioned two-week preparation; never reinterpret already played dates."""
import json
from .game_clock import calendar_for,current_game_date,SeasonCalendar


def install(c):
    c.execute('''CREATE TABLE preparation_calendar(
        game_id INTEGER PRIMARY KEY CHECK(game_id=1),
        first_season INTEGER NOT NULL CHECK(first_season>=1),
        start_day INTEGER NOT NULL CHECK(start_day>=0),rollout_day INTEGER NOT NULL,
        archive_json TEXT NOT NULL)''')
    for name in ('squad_leader_insert_guard','squad_leader_update_guard'):
        row=c.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",(name,)).fetchone()
        if not row:continue
        sql=row[0].replace('season_day(absolute_day) BETWEEN 91 AND 97','is_maintenance(absolute_day)')
        sql=sql.replace('season_day(absolute_day)<7','is_preparation(absolute_day)')
        sql=sql.replace('season_day(absolute_day) BETWEEN 205 AND 209','roster_management(absolute_day)')
        if sql!=row[0]:c.execute('DROP TRIGGER '+name);c.execute(sql)
    day=current_game_date(c)
    if day is None:return
    old=calendar_for(c)
    planned=max(c.execute('SELECT COALESCE(MAX(season),0) FROM season_schedules').fetchone()[0],
                c.execute('SELECT COALESCE(MAX(season),0) FROM final_contests').fetchone()[0])
    first=max(day.season,planned)+1
    start=old.start(first)
    # A not-yet-entered offseason can safely become the next season's opening.
    # An already-started offseason finishes on its saved calendar, once only.
    if first==day.season+1 and not day.is_offseason:
        candidate=old.start(day.season)+203
        evidence=(('market_history','absolute_day'),('development_settlements','absolute_day'),
                  ('finance_settlements','absolute_day'),('condition_events','absolute_day'),
                  ('annual_intakes','appeared_day'),('age_milestones','completed_day'))
        # A previously rewound save may contain later, already committed events.
        # Never relabel those historical dates as a different season.
        if not any(c.execute(f'SELECT 1 FROM {table} WHERE {column}>=? LIMIT 1',(candidate,)).fetchone() for table,column in evidence):start=candidate
    modern=SeasonCalendar(old.legacy_seasons,old.offseason_schedule_first,first,start)
    changes=[]
    for identity,end,season in c.execute('''SELECT x.id,x.end_day,t.end_season FROM finance_contracts x
        JOIN market_terms t ON t.contract_id=x.id WHERE t.end_season IS NOT NULL AND x.end_day>?''',(day.absolute_day,)).fetchall():
        expected=old.start(season)+(210 if season<=old.legacy_seasons else 208)
        if season+1<first or end!=expected:continue
        target=modern.start(season+1)+2
        changes.append(dict(contract_id=identity,old_end_day=end,new_end_day=target,end_season=season))
        c.execute('UPDATE finance_contracts SET end_day=? WHERE id=?',(target,identity))
    c.execute('INSERT INTO preparation_calendar VALUES(1,?,?,?,?)',
              (first,start,day.absolute_day,json.dumps(dict(policy='preserve_played_dates',future_contract_deadlines=changes),ensure_ascii=False)))


def initialize_new_world(c):
    c.execute("INSERT OR REPLACE INTO preparation_calendar VALUES(1,1,0,0,'{}')")
