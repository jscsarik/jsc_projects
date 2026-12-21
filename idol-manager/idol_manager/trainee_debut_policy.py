"""Read-only waiting-period check shared by UI, player and AI services."""
from .game_clock import current_game_date,game_date


def debut_eligibility(c,person):
    day=current_game_date(c)
    member=c.execute('SELECT career_status FROM roster_memberships WHERE person_id=?',(person,)).fetchone()
    if not day or not member:return None,''
    if member[0] in ('first_team','second_team','pro_pending'):return None,''
    if c.execute('SELECT 1 FROM professional_history WHERE person_id=? UNION ALL SELECT 1 FROM market_careers WHERE person_id=? AND debut_season IS NOT NULL',(person,person)).fetchone():return None,''
    rows=c.execute('''SELECT x.start_day,t.start_season,t.source FROM finance_contracts x
        LEFT JOIN market_terms t ON t.contract_id=x.id
        WHERE x.person_id=? AND x.kind IN('draft_trainee','free_trainee') AND x.start_day<=?
        AND (t.root_id IS NULL OR t.root_id=x.id) ORDER BY x.start_day DESC,x.rowid DESC''',(person,day.absolute_day)).fetchall()
    # Actual signings outrank forward-only accounting seeds and transfers.
    signed=next((r for r in rows if r['source']=='signed'),None)
    if signed is None:
        # Unknown historical entry dates must not be invented from a payroll seed.
        return None,''
    year=signed['start_season'] or game_date(c,signed['start_day']).season
    earliest=year+1
    return earliest,(f'시즌 {year}에 연습생으로 계약한 아이돌은 같은 시즌에 프로 데뷔할 수 없습니다. 시즌 {earliest}부터 17세 이상일 때 데뷔할 수 있습니다.' if day.season<earliest else '')
