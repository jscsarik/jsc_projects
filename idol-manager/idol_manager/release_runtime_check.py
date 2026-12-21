"""Explicit, marker-protected private-release QA. Never runs for ordinary users."""
from contextlib import closing
import json,sys,hashlib,traceback,random,sqlite3
from PySide6.QtCore import QTimer,Qt
from PySide6.QtWidgets import QApplication,QDialogButtonBox,QMessageBox
from PySide6.QtTest import QTest
from .portraits import pixel_spec,render_pixel,pixel_engine,pixel_cache_key
from .save_slots import atomic_json

def attach(ctl,paths,options):
    assert options.get('qa_only') is True and paths.root.joinpath('start-menu-qa.json').is_file()
    app=QApplication.instance();ctl.exit_decision=lambda:'save';result=dict(success=False,frozen=bool(getattr(sys,'frozen',False)),executable=sys.executable,resource_root=str(ctl.root),platform=app.platformName(),steps=[])
    errors=[];timer=QTimer(ctl);timer.setInterval(100)
    def click(button):QTest.mouseClick(button,Qt.MouseButton.LeftButton)
    def capture(name,widget):widget.grab().save(str(paths.logs/(name+'.png')))
    def pixels(spec):return hashlib.sha256(pixel_engine().raw(render_pixel(spec))).hexdigest()
    def dialog_action(fn):
        def callback():
            try:fn(app.activeModalWidget())
            except Exception:
                errors.append(traceback.format_exc())
                if app.activeModalWidget():app.activeModalWidget().reject()
        QTimer.singleShot(180,callback)
    def steps():
        from .virtual_world import ASSET_VERSION,CUSTOMIZED_ASSET_VERSION,LEGACY_CUSTOMIZED_ASSET_VERSION
        render_cases=options.get('render_cases',[])
        result['rendered']=[dict(version=case[0],config=case[1],sha256=pixels(case)) for case in render_cases]
        result['renderer_module']=pixel_engine().__name__
        if options.get('compatibility'):
            from .service import GameService
            from pathlib import Path
            checks=[]
            for filename in options['compatibility']:
                target=Path(filename).resolve();assert target.is_relative_to(paths.root.resolve())
                try:
                    svc=GameService(ctl.root,target)
                    with closing(svc.database.connect()) as c:
                        checks.append(dict(path=str(target),version=c.execute('PRAGMA user_version').fetchone()[0],virtual=svc.virtual_mode,integrity=c.execute('PRAGMA integrity_check').fetchone()[0],foreign_keys=len(c.execute('PRAGMA foreign_key_check').fetchall())))
                except Exception as e:checks.append(dict(path=str(target),rejected=str(e)))
            result['compatibility']=checks
        if options.get('diagnostics_only'):
            result['success']=True;return
        if options.get('resume'):
            saved=json.loads((paths.root/'qa_identity.json').read_text(encoding='utf8'))
            click(ctl.title.load_button);app.processEvents();click(ctl.title.cards[0].load)
            while not ctl.game or ctl.game.job is not None:yield None
            w=ctl.game;w.draft_page._paused=True;w.draft_page.ai_timer.stop();svc=w.service
            state=svc.customization.state(saved['person_id'])
            assert state['stage_name']==saved['stage_name'] and state['revision']==saved['revision']
            assert pixels(state['appearance'])==saved['pixels'];result['restarted_identity_preserved']=True
            w.profiles.open(saved['person_id'])
            while w.profiles.photos.pending:yield None
            capture('restarted_profile',w.profiles.dialog);w.profiles.dialog.close()
            with closing(svc.database.connect()) as c:assert c.execute('SELECT COUNT(*) FROM match_results').fetchone()[0]>=1
            result['success']=True;click(w.new_button)
            while ctl.game:yield None
            return
        click(ctl.title.new_button);app.processEvents();capture('empty_slots',ctl.title);click(ctl.title.cards[0].new)
        while not ctl.game or ctl.game.job is not None:yield None
        w=ctl.game;w.draft_page._paused=True;w.draft_page.ai_timer.stop();svc=w.service
        with closing(svc.database.connect()) as c:
            assert c.execute('SELECT COUNT(*) FROM people').fetchone()[0]==200
            assert c.execute('SELECT COUNT(*) FROM person_appearances').fetchone()[0]==200
        assert svc.virtual_mode;result['people']=200;result['steps'].append('native_title_new_slot_default_virtual')
        svc.draft_session.select_agency('ador');svc.draft.start()
        while svc.draft.state().status!='completed':
            snap=svc.draft_session.snapshot()
            if snap.state.next_turn.agency_id!='ador':svc.draft_session.pick_ai_turn()
            else:svc.draft_session.pick_player(max(snap.candidates,key=lambda p:(sum(e.midpoint for e in p.estimates),p.id)).id,expected_pick_number=snap.state.next_turn.pick_number)
        while svc.calendar.state().date.absolute_day<7:
            d=svc.calendar.state().date
            if d.is_founding and d.weekday()==1:
                for n in svc.market.negotiations('ador'):
                    if n['purpose']!='founding' or n['status']!='open':continue
                    svc.market.offer(n['id'],n['fixed_annual'],1,request_id=f'release-qa:{n["id"]}:auto')
            if d.is_founding and d.weekday()==6:
                snap=svc.squads.snapshot();svc.squads.confirm_initial(svc.squads.policy.plan(snap.members).first_team_ids)
                for role in ('first_team','second_team'):
                    snap=svc.squads.snapshot();members=[p for p in snap.members if p.squad==role]
                    svc.squads.set_leader(role,max(members,key=lambda p:(p.leadership,p.id)).id,expected_revision=snap.revision)
            svc.calendar.advance_day(expected_absolute_day=d.absolute_day)
            yield None
        result['steps'].append('160_picks_contracts_formation_via_production_services')
        w.reload();w.show_squads()
        with closing(svc.database.connect()) as c:pid=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='first_team' ORDER BY person_id LIMIT 1").fetchone()[0]
        w.profiles.open(pid);app.processEvents();panel=w.profiles.dialog.panels[0]
        assert panel.stage_name_button.isEnabled() and panel.appearance_button.isEnabled()
        def alias(dialog):
            dialog.input.setText('루아')
            def yes():
                question=app.activeModalWidget();assert isinstance(question,QMessageBox);click(question.button(QMessageBox.StandardButton.Yes))
            QTimer.singleShot(150,yes);click(dialog.confirm_button)
        dialog_action(alias);click(panel.stage_name_button);assert not errors,errors
        assert svc.customization.state(pid)['stage_name']=='루아' and not panel.stage_name_button.isEnabled()
        try:svc.customization.confirm_stage_name(pid,'다른 예명')
        except ValueError:pass
        else:raise AssertionError('Permanent alias was replaced')
        def edit(dialog):
            for field,value in dict(face_id='F04',hair_id='H19',eye_id='E15',mouth_id='M02',skin_color='skin02',hair_color='hair04',eye_color='eye02',lip_color='lip03').items():dialog.fields[field].setCurrentIndex(dialog.fields[field].findData(value))
            for field in ('hair_id','eye_id','mouth_id'):assert dialog.fields[field].count()==20
            capture('appearance_editor',dialog);click(dialog.buttons.button(QDialogButtonBox.StandardButton.Save))
        dialog_action(edit);click(panel.appearance_button);assert not errors,errors
        saved=svc.customization.state(pid);assert saved['revision']==1
        while w.profiles.photos.pending:yield None
        capture('edited_profile',w.profiles.dialog);w.profiles.dialog.close()
        atomic_json(paths.root/'qa_identity.json',dict(person_id=pid,stage_name=saved['stage_name'],revision=saved['revision'],pixels=pixels(saved['appearance'])))
        result['edited_pixels']=pixels(saved['appearance']);result['steps'].append('native_alias_and_20part_editor_saved')
        click(w.new_button)
        while ctl.game:yield None
        click(ctl.title.load_button);app.processEvents();click(ctl.title.cards[0].load)
        while not ctl.game or ctl.game.job is not None:yield None
        w=ctl.game;w.draft_page._paused=True;w.draft_page.ai_timer.stop();svc=w.service
        assert pixels(svc.customization.state(pid)['appearance'])==result['edited_pixels']
        result['steps'].append('save_title_reload_identity_preserved')
        while svc.calendar.state().date.is_preparation:
            svc.calendar.advance_day(expected_absolute_day=svc.calendar.state().date.absolute_day);yield
        svc.calendar.advance_day(expected_absolute_day=svc.calendar.state().date.absolute_day)
        sheet=svc.training.state('ador');svc.training.save('ador',{},confirm=True,expected_revision=sheet['revision'])
        svc.calendar.advance_day(expected_absolute_day=svc.calendar.state().date.absolute_day)
        w.show_matches();app.processEvents();page=w.match_page
        fixture=next(f for f in svc.matches.fixtures() if f.player_participates)
        row=next(i for i in range(page.fixture_table.rowCount()) if page.fixture_table.item(i,0).data(Qt.ItemDataRole.UserRole)==fixture.id)
        index=page.fixture_table.model().index(row,1);page.fixture_table.scrollTo(index);app.processEvents()
        QTest.mouseClick(page.fixture_table.viewport(),Qt.MouseButton.LeftButton,pos=page.fixture_table.visualRect(index).center())
        needed=page.selection.selection_count
        for row in range(page.lineup_table.rowCount()):
            item=page.lineup_table.item(row,0)
            if needed and item.flags()&Qt.ItemFlag.ItemIsUserCheckable:item.setCheckState(Qt.CheckState.Checked);needed-=1
        assert needed==0 and page.start_button.isEnabled();click(page.start_button)
        while page.current_result is None or page.job is not None:yield None
        if not page.paused:click(page.pause_button)
        while page.battle_photos.pending or w.job is not None:yield None
        capture('battle',w)
        with closing(svc.database.connect()) as c:assert c.execute('SELECT COUNT(*) FROM match_results').fetchone()[0]>=1
        page.replaying=False;page.timer.stop();page._busy_changed();result['steps'].append('native_match_started_result_saved')
        # Check annual photo-free supply in a separate disposable QA database only.
        from .service import GameService
        from .annual_recruitment import intake
        annual=GameService(ctl.root,paths.root/'annual_qa.sqlite3');annual.new_game(seed=261123)
        with closing(annual.database.connect()) as c,c:
            from .game_clock import season_start
            c.execute('DELETE FROM founding_setup');c.execute('UPDATE game_clock SET absolute_day=?',(season_start(c,2),));intake(c,ctl.root)
            counts=tuple(c.execute('SELECT COUNT(*),SUM(initial_age BETWEEN 14 AND 16),SUM(initial_age>=17) FROM annual_entries').fetchone());assert counts==(70,30,40)
            assert c.execute('SELECT COUNT(*) FROM person_appearances').fetchone()[0]==270
        result['annual']=counts;result['steps'].append('frozen_annual70_30_40_separate_qa_db')
        click(w.new_button)
        while ctl.game:yield None
        result['success']=True
    flow=steps()
    def tick():
        timer.stop()
        try:
            next(flow);timer.start()
        except StopIteration:finish(0)
        except Exception:
            result['error']=traceback.format_exc();finish(2)
    def finish(code):
        atomic_json(paths.logs/'release-check.json',result)
        if ctl.game:
            ctl.game.before_close=lambda:True;ctl.game.returning_to_menu=True;ctl.game.close()
        ctl.title.close();app.exit(code)
    timer.timeout.connect(tick);timer.start()
