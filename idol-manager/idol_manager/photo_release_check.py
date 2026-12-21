"""Explicit disposable-profile QA for the existing photographic game mode."""
from contextlib import closing
import hashlib,json,sys,traceback
from PySide6.QtCore import QTimer,Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from .save_slots import atomic_json


def attach(ctl,paths,options):
    assert options.get('qa_only') is True and (paths.root/'start-menu-qa.json').is_file()
    app=QApplication.instance();ctl.exit_decision=lambda:'save'
    result=dict(success=False,frozen=bool(getattr(sys,'frozen',False)),platform=app.platformName(),steps=[],resource_root=str(ctl.root))
    timer=QTimer(ctl);timer.setInterval(100)
    def click(button):QTest.mouseClick(button,Qt.MouseButton.LeftButton)
    def capture(name,widget):widget.grab().save(str(paths.logs/(name+'.png')))
    def photo(service,person):
        identity=service.profiles.get(person)['identity'];source=service.image_root/identity['photo_path']
        assert not identity['photo_path'].startswith('pixel:') and not QImage(str(source)).isNull()
        with source.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        return dict(person=person,name=identity['name'],photo_path=identity['photo_path'],sha256=digest)
    def steps():
        assert ctl.creation_mode=='photo'
        if options.get('resume'):
            saved=json.loads((paths.root/'photo_identity.json').read_text(encoding='utf8'))
            click(ctl.title.load_button);app.processEvents();click(ctl.title.cards[0].load)
            while not ctl.game or ctl.game.job is not None:yield
            w=ctl.game;w.draft_page._paused=True;w.draft_page.ai_timer.stop()
            assert not w.service.virtual_mode and photo(w.service,saved['person'])==saved
            with closing(w.service.database.connect()) as c:assert c.execute('SELECT COUNT(*) FROM match_results').fetchone()[0]>=1
            if (paths.root/'camp_release_identity.json').exists():
                from .release_camp_check import check
                result['camp']=check(w.service,paths,w,capture,resume=True)
            result['steps'].append('restarted_photo_and_records_preserved');result['success']=True;return
        click(ctl.title.new_button);app.processEvents();click(ctl.title.cards[0].new)
        while not ctl.game or ctl.game.job is not None:yield
        w=ctl.game;w.draft_page._paused=True;w.draft_page.ai_timer.stop();svc=w.service
        assert not svc.virtual_mode
        with closing(svc.database.connect()) as c:
            assert c.execute('SELECT COUNT(*) FROM initial_draft_candidates').fetchone()[0]==200
            assert c.execute('SELECT COUNT(*) FROM person_appearances').fetchone()[0]==0
            result['photos_registered']=c.execute('SELECT COUNT(*) FROM people').fetchone()[0]
        result['steps'].append('default_photo_new_game_200_candidates')
        svc.draft_session.select_agency('ador');svc.draft.start()
        while svc.draft.state().status!='completed':
            snap=svc.draft_session.snapshot()
            if snap.state.next_turn.agency_id!='ador':svc.draft_session.pick_ai_turn()
            else:svc.draft_session.pick_player(max(snap.candidates,key=lambda p:(sum(e.midpoint for e in p.estimates),p.id)).id,expected_pick_number=snap.state.next_turn.pick_number)
        while svc.calendar.state().date.absolute_day<7:
            d=svc.calendar.state().date
            if d.is_founding and d.weekday()==1:
                for n in svc.market.negotiations('ador'):
                    if n['purpose']=='founding' and n['status']=='open':svc.market.offer(n['id'],n['fixed_annual'],1,request_id='photo-qa:'+n['id'])
            if d.is_founding and d.weekday()==6:
                snap=svc.squads.snapshot();svc.squads.confirm_initial(svc.squads.policy.plan(snap.members).first_team_ids)
                for role in ('first_team','second_team'):
                    snap=svc.squads.snapshot();members=[p for p in snap.members if p.squad==role]
                    svc.squads.set_leader(role,max(members,key=lambda p:(p.leadership,p.id)).id,expected_revision=snap.revision)
            svc.calendar.advance_day(expected_absolute_day=d.absolute_day);yield
        result['steps'].append('founding_160_picks_contracts_formation')
        w.reload();w.show_squads()
        with closing(svc.database.connect()) as c:person=c.execute("SELECT person_id FROM roster_memberships WHERE agency_id='ador' AND career_status='first_team' ORDER BY person_id LIMIT 1").fetchone()[0]
        saved=photo(svc,person);atomic_json(paths.root/'photo_identity.json',saved)
        w.profiles.open(person)
        while w.profiles.photos.pending:yield
        app.processEvents();panel=w.profiles.dialog.panels[0]
        assert panel.photos.get(saved['photo_path']).cacheKey()!=panel.photos.placeholder.cacheKey()
        assert not panel.appearance_button.isEnabled()
        capture('photo_profile',w.profiles.dialog);w.profiles.dialog.close();capture('photo_roster',w)
        result['photo']=saved;result['steps'].append('real_photo_profile_and_roster_displayed')
        click(w.new_button)
        while ctl.game:yield
        click(ctl.title.load_button);app.processEvents();click(ctl.title.cards[0].load)
        while not ctl.game or ctl.game.job is not None:yield
        w=ctl.game;w.draft_page._paused=True;w.draft_page.ai_timer.stop();svc=w.service
        assert not svc.virtual_mode and photo(svc,person)==saved
        result['steps'].append('save_title_reload_photo_preserved')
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
        while page.current_result is None or page.job is not None:yield
        if not page.paused:click(page.pause_button)
        while page.battle_photos.pending or w.job is not None:yield
        view=page.battle.legacy
        while view._photo_cache and (view._photo_cache.cache.pending or view._photo_cache.cache.notify_timer.isActive()):yield
        assert len(view._sprite_ids)==len(view.cards)
        capture('photo_match',w)
        with closing(svc.database.connect()) as c:assert c.execute('SELECT COUNT(*) FROM match_results').fetchone()[0]>=1
        page.replaying=False;page.timer.stop();page._busy_changed();result['steps'].append('photo_match_result_saved')
        from .service import GameService
        from .annual_recruitment import intake
        annual=GameService(ctl.root,paths.root/'annual_qa.sqlite3',creation_mode='photo');annual.new_game()
        with closing(annual.database.connect()) as c,c:
            from .game_clock import season_start
            c.execute('DELETE FROM founding_setup');c.execute('UPDATE game_clock SET absolute_day=?',(season_start(c,2),));intake(c,ctl.root)
            counts=tuple(c.execute('SELECT COUNT(*),SUM(initial_age BETWEEN 14 AND 16),SUM(initial_age>=17) FROM annual_entries').fetchone());assert counts==(70,30,40)
            intake(c,ctl.root);assert c.execute('SELECT COUNT(*) FROM annual_entries').fetchone()[0]==70
        result['annual']=counts;result['steps'].append('photo_annual70_30_40_idempotent')
        from .release_camp_check import check
        result['camp']=check(svc,paths,w,capture);result['steps'].append('native_camp_selection_payment_growth_ai_and_idempotency')
        result['success']=True
    flow=steps()
    def tick():
        timer.stop()
        try:next(flow);timer.start()
        except StopIteration:finish(0)
        except Exception:result['error']=traceback.format_exc();finish(2)
    def finish(code):
        atomic_json(paths.logs/'photo-release-check.json',result)
        if ctl.game:
            ctl.game.before_close=lambda:True;ctl.game.returning_to_menu=True;ctl.game.close()
        ctl.title.close();app.exit(code)
    timer.timeout.connect(tick);timer.start()
