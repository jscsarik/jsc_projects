"""Explicit QA fixture inside an already isolated photo-release profile only."""
from contextlib import closing
import json,sqlite3
from PySide6.QtCore import Qt,QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QMessageBox
from .service import GameService
from .game_clock import calendar_for,season_start
from .save_slots import atomic_json

def check(service,paths,parent,capture,*,resume=False):
    path=paths.root/'camp_release_qa.sqlite3';report=paths.root/'camp_release_identity.json'
    assert path.resolve().is_relative_to(paths.root.resolve())
    if resume:
        saved=json.loads(report.read_text(encoding='utf-8'));svc=GameService(service.image_root,path)
        state=svc.trainee_camp.state('ador');assert state['confirmed'] and state['results']==saved['results']
        assert svc.finance.dashboard('ador')['cash']==saved['cash_after']
        return dict(reloaded=True,participants=len(state['results']))
    assert not path.exists()
    with closing(service.database.connect()) as source,closing(sqlite3.connect(path)) as target:source.backup(target)
    svc=GameService(service.image_root,path)
    with closing(svc.database.connect()) as c,c:
        from .market_service import _new_contract,_move
        ids=[r[0] for r in c.execute("""SELECT r.person_id FROM roster_memberships r JOIN idols i ON i.person_id=r.person_id
            WHERE r.career_status='unassigned' AND i.age<26 AND NOT EXISTS(SELECT 1 FROM professional_history h WHERE h.person_id=r.person_id)
            ORDER BY r.person_id LIMIT 5""")]
        assert len(ids)==5
        for p in ids:
            contract=_new_contract(c,p,'ador',0,1,'free_trainee');_move(c,p,'ador','trainee','trainee',contract)
        day=calendar_for(c).maintenance_start(1)+season_start(c,1);c.execute('UPDATE game_clock SET absolute_day=?',(day,))
    from .ui.trainee_camp_dialog import TraineeCampDialog
    dialog=TraineeCampDialog(svc,'ador',None,parent);dialog.show();app=QApplication.instance();app.processEvents()
    for row in range(3):dialog.table.item(row,0).setCheckState(Qt.CheckState.Checked)
    assert dialog.confirm.isEnabled();capture('camp_selection',dialog)
    before=svc.finance.dashboard('ador')['cash']
    def confirm():
        box=app.activeModalWidget()
        if isinstance(box,QMessageBox):QTest.mouseClick(box.button(QMessageBox.StandardButton.Yes),Qt.MouseButton.LeftButton)
    QTimer.singleShot(100,confirm);QTest.mouseClick(dialog.confirm,Qt.MouseButton.LeftButton);app.processEvents()
    assert dialog.state['confirmed'];results=dialog.state['results'];assert len(results)==3
    after=svc.finance.dashboard('ador')['cash'];assert before-after==6000000
    capture('camp_result',dialog);dialog.close();dialog.deleteLater()
    svc.trainee_camp.send('ador',[r['person_id'] for r in results]);assert svc.finance.dashboard('ador')['cash']==after
    with closing(svc.database.connect()) as c,c:
        for result in results:
            caps={r[0]:r[1] for r in c.execute('SELECT skill,potential FROM abilities WHERE person_id=?',(result['person_id'],))}
            from .config import SKILLS
            for skill,start,end in zip(SKILLS,result['before'],result['after']):
                gap=caps[skill]-start
                assert end-start in ((1,2) if gap>=20 else (0,1,2) if gap>10 else (0,1) if gap>0 else (0,))
        from .trainee_camp import plan_ai
        plan_ai(c)
        ai=[dict(r) for r in c.execute("SELECT agency_id,cost,participants_json FROM trainee_camps WHERE agency_id!='ador'")]
        assert all(0<len(json.loads(r['participants_json']))<=5 and r['cost']==len(json.loads(r['participants_json']))*2000000 for r in ai)
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and not c.execute('PRAGMA foreign_key_check').fetchall()
    atomic_json(report,dict(results=results,cash_after=after,ai=ai))
    return dict(participants=3,cost=6000000,ai_agencies=len(ai),repeated_payment=False,integrity='ok')
