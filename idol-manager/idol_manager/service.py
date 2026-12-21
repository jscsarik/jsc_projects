from pathlib import Path
from contextlib import closing

from .catalog import scan_idols,ScanResult
from .config import load_settings
from .database import Database
from .draft import DraftEngine
from .draft_session import DraftSession
from .squads import SquadService
from .calendar_service import CalendarService
from .match_service import MatchService
from .special_service import SpecialService
from .finals_service import FinalsService
from .development_service import DevelopmentService
from .profile_service import ProfileService
from .finance_service import FinanceService
from .market_service import MarketService


class GameService:
    def __init__(self, root: Path, database_path: Path | None = None,*,storage=None,creation_mode='virtual'):
        if creation_mode not in ('photo','virtual','virtual_test'):raise ValueError('지원하지 않는 신규 게임 모드입니다.')
        if creation_mode=='virtual_test' and database_path is None and storage is None:
            raise ValueError('가상 테스트 모드에는 별도의 테스트 DB 또는 테스트 슬롯이 필요합니다.')
        self.creation_mode=creation_mode
        self.root = root
        self.image_root=root
        if database_path is None and storage is None:
            from .storage import resource_root,prepare_storage
            if root.resolve()==resource_root():storage,_=prepare_storage()
        if storage is not None:database_path=storage.save
        self.database = Database(database_path or root / "data" / "idol_manager.sqlite3")
        from .virtual_world import is_virtual_world
        # Persisted world metadata takes precedence over the preference for a new slot.
        has_game=self.database.has_game()
        with closing(self.database.connect()) as c:
            self.virtual_mode=is_virtual_world(c) if has_game else creation_mode in ('virtual','virtual_test')
        self.cache_dir=storage.cache if storage else self.database.path.parent
        self.settings_dir=storage.config if storage else self.database.path.parent
        self.user_asset_dir=storage.assets/'idols' if storage else None
        self.user_music_dir=storage.assets/'audio/bgm' if storage else None
        if storage:
            import json
            try:
                manifest=json.loads((storage.config/'legacy_import.json').read_text(encoding='utf8'))
                source=Path(manifest['source'])
                previous=Path(manifest['image_root']) if manifest.get('image_root') else source.parent.parent
                if (previous/'assets').is_dir():self.image_root=previous
            except (OSError,ValueError,KeyError):pass
        self.draft = DraftEngine(self.database)
        self.draft_session = DraftSession(self.draft)
        self.squads = SquadService(self.database)
        self.calendar = CalendarService(self.database,root=self.image_root,user_asset_dir=self.user_asset_dir)
        self.matches = MatchService(self.database)
        self.specials = SpecialService(self.database)
        self.finals = FinalsService(self.database)
        self.development = DevelopmentService(self.database)
        from .training_service import TrainingService
        self.training = TrainingService(self.database)
        from .trainee_camp import TraineeCampService
        self.trainee_camp = TraineeCampService(self.database)
        self.profiles = ProfileService(self.database)
        from .customization import CustomizationService
        self.customization = CustomizationService(self.database)
        from .records_service import RecordsService
        self.records = RecordsService(self.database)
        self.finance = FinanceService(self.database)
        self.market = MarketService(self.database)
        from .midseason_market import MidseasonMarket
        self.midseason_market = MidseasonMarket(self.database)
        from .trainee_recruitment import RecruitmentService
        from .founding import FoundingService
        self.recruitment=RecruitmentService(self.database);self.founding=FoundingService(self.database)
        from .ai_trades import AITradeService
        self.ai_trades=AITradeService(self.database)
        from .awards import AwardsService
        self.awards= AwardsService(self.database)
        from .annual_draft import AnnualDraftService
        self.annual_draft=AnnualDraftService(self.database,self.image_root,self.market,user_asset_dir=self.user_asset_dir)
        # Loading must not re-register disk photos over persistent identities.
        # Explicit photo creation still scans when new_game(mode='photo') runs.
        self.scan = self._virtual_scan() if has_game or self.virtual_mode else scan_idols(self.image_root,self.user_asset_dir)
        self.calendar.initialize()

    def _virtual_scan(self):
        from .domain import Person
        with closing(self.database.connect()) as c:
            people=tuple(Person(*r) for r in c.execute('SELECT id,name,name_key,photo_path FROM people ORDER BY id'))
        return ScanResult(people,0,())

    def new_game(self,*,mode=None,seed=None):
        mode=mode or ('virtual' if self.virtual_mode else self.creation_mode)
        if mode in ('virtual','virtual_test'):
            if self.database.has_game():raise ValueError('가상 아이돌 게임은 빈 슬롯에서만 새로 만들 수 있습니다.')
            import secrets,random
            from .fictional_identity import create_virtual_people
            seed=secrets.randbits(128) if seed is None else seed
            settings=load_settings();settings['initial_candidates']=200
            self.database.create_game((),settings,random.Random(seed),
                person_factory=lambda c:create_virtual_people(c,200,batch_key='founding-virtual',seed=seed,unique_names=True),virtual_seed=seed)
            self.virtual_mode=True;self.scan=self._virtual_scan();self.calendar.initialize();return
        if mode!='photo':raise ValueError('지원하지 않는 신규 게임 모드입니다.')
        if self.virtual_mode:raise ValueError('가상 게임과 사진 게임의 전환은 지원하지 않습니다. 별도 슬롯에서 시작해 주세요.')
        scan = scan_idols(self.image_root,self.user_asset_dir)
        self.database.create_game(scan.people, load_settings())
        self.scan = scan
        from .annual_recruitment import scan_assets
        with closing(self.database.connect()) as c,c:scan_assets(c,self.image_root,self.user_asset_dir)
        self.calendar.initialize()

    def agencies(self):
        return self.database.agencies()

    def agency_roster(self, agency_id: str):
        return self.database.agency_roster(agency_id)

    def initial_draft_candidates(self):
        return self.database.initial_draft_candidates()
