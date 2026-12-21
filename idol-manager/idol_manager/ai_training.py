"""Once-per-Tuesday AI focus plans, inside the calendar transaction."""
from .config import SKILLS
from .game_clock import current_game_date
from .finance_service import debt
from .annual_policy import style_for
from .training_service import week_start,save_sheet,FOCUS_COST
from .training_policy import choose


def available_budget(c,agency,day,style):
    from .ai_finance import available_budget as shared_budget
    if debt(c,agency):return 0
    return shared_budget(c,agency,day,style)


def plan(c,root):
    from .trainee_camp import plan_ai
    plan_ai(c,root)
    day=current_game_date(c)
    if not day or day.is_founding or day.weekday()!=1 or not(day.is_regular or day.is_postseason):return
    player=c.execute('SELECT agency_id FROM player_settings WHERE game_id=1').fetchone()
    if not player:return
    for agency, in c.execute('SELECT id FROM agencies WHERE id!=? ORDER BY id',(player[0],)).fetchall():
        from .postseason_operations import training_status
        status=training_status(c,agency,day.absolute_day)
        if status and status['status']=='alive':continue
        sheet=c.execute('SELECT confirmed,revision FROM training_sheets WHERE week_start=? AND agency_id=?',(week_start(day),agency)).fetchone()
        if sheet and sheet['confirmed']:continue
        players=[]
        for r in c.execute("SELECT r.person_id,r.career_status,i.age FROM roster_memberships r JOIN idols i ON i.person_id=r.person_id WHERE r.agency_id=? AND r.career_status IN ('first_team','second_team') ORDER BY r.person_id",(agency,)).fetchall():
            # Explicit public columns: PA and secret prospect data never enter policy.
            skills=dict(c.execute('SELECT skill,value FROM abilities WHERE person_id=?',(r['person_id'],)))
            players.append(dict(id=r['person_id'],age=r['age'],career_status=r['career_status'],skills=[skills[s] for s in SKILLS]))
        style=style_for(root,agency)
        from .recruitment_philosophy import identity
        choices=choose(players,available_budget(c,agency,day,style),style,cost=FOCUS_COST,identity=identity(c,agency))
        save_sheet(c,agency,choices,confirm=True,expected_revision=sheet['revision'] if sheet else 0)
