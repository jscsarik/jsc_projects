from .game_clock import game_date,regular_day_for,season_start,season_end
"""Once-per-entry full recovery and live fatigue reset; history is preserved."""
import json
from .game_clock import GameDate,current_game_date

V28_STATEMENTS=('''CREATE TABLE maintenance_condition_resets(game_id INTEGER NOT NULL REFERENCES game(id) ON DELETE CASCADE,
 season INTEGER NOT NULL,absolute_day INTEGER NOT NULL,summary_json TEXT NOT NULL,PRIMARY KEY(game_id,season))''',)

V33_STATEMENTS=('''CREATE TABLE season_break_condition_resets(
 game_id INTEGER NOT NULL REFERENCES game(id) ON DELETE CASCADE,season INTEGER NOT NULL,
 phase TEXT NOT NULL CHECK(phase IN('maintenance','offseason')),absolute_day INTEGER NOT NULL,
 summary_json TEXT NOT NULL,PRIMARY KEY(game_id,season,phase))''',)

def apply_reset(c,day):
    date=game_date(c,day)
    phase=({date.maintenance_start:'maintenance',0:'offseason'} if date.two_week_preparation else {91:'maintenance',203:'offseason'}).get(date.day_in_season)
    if phase is None:return False
    # V28's historical migration imports this module before the V33 table exists.
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='season_break_condition_resets'").fetchone():return False
    if c.execute('SELECT 1 FROM season_break_condition_resets WHERE game_id=1 AND season=? AND phase=?',(date.season,phase)).fetchone():return False
    cursor=c.execute('SELECT * FROM player_conditions ORDER BY person_id')
    columns=[column[0] for column in cursor.description]
    before=[dict(zip(columns,tuple(row))) for row in cursor.fetchall()]
    summary=dict(reason='season_break_full_recovery',phase=phase,players_before=before)
    c.execute('INSERT INTO season_break_condition_resets VALUES(1,?,?,?,?)',(date.season,phase,day,json.dumps(summary,ensure_ascii=False)))
    c.execute('''UPDATE player_conditions SET last_appearance_day=NULL,consecutive_days=0,
        registration_weeks=0,complete_rest_weeks=0,registration_week=?,squad_since=?,
        recovery_day=CASE WHEN injured=1 THEN ? ELSE recovery_day END,injured=0,
        forced_down_day=NULL,return_not_before=NULL''',(day//7,day,day))
    for row in before:
        if not row['injured']:continue
        details=dict(reason='season_break_full_recovery',phase=phase,injury_day=row['injury_day'],previous_recovery_day=row['recovery_day'])
        c.execute('''INSERT INTO condition_events(event_key,person_id,absolute_day,kind,occurred,details_json)
            VALUES(?,?,?,'recovery',1,?)''',(f'season-break:{date.season}:{phase}:{row["person_id"]}',row['person_id'],day,json.dumps(details,ensure_ascii=False)))
    return True

def adopt(c):
    date=current_game_date(c)
    if date:apply_reset(c,date.absolute_day)
