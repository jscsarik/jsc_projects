"""Per-save calendar: preserve legacy seasons, then use 210-day seasons."""
from dataclasses import dataclass
REGULAR_WEEKS=24
OFFSEASON_WEEKS=1
POSTSEASON_WEEKS=3
DAYS_PER_WEEK=7
DAYS_PER_SEASON=210
REGULAR_START=7
MAINTENANCE_START=91
SECOND_HALF_START=98
POSTSEASON_START=182
OFFSEASON_START=203
WEEKDAY_NAMES=("월요일","화요일","수요일","목요일","금요일","토요일","일요일")

@dataclass(frozen=True,order=True)
class SeasonCalendar:
    legacy_seasons:int=0
    offseason_schedule_first:int=1
    preparation_first:int=1000000
    preparation_start:int|None=None
    def original_start(self,season):
        return min(season-1,self.legacy_seasons)*224+max(0,season-1-self.legacy_seasons)*210
    def two_week_preparation(self,season):return season>=self.preparation_first
    def start(self,season):
        if type(season) is not int or season<1:raise ValueError('시즌 번호를 확인해 주세요.')
        if self.two_week_preparation(season):
            start=self.original_start(self.preparation_first) if self.preparation_start is None else self.preparation_start
            return start+(season-self.preparation_first)*210
        return self.original_start(season)
    def length(self,season):return self.start(season+1)-self.start(season)
    def season_at(self,day):
        boundary=self.start(self.preparation_first)
        if day>=boundary:return self.preparation_first+(day-boundary)//210
        boundary=self.legacy_seasons*224
        return day//224+1 if day<boundary else self.legacy_seasons+(day-boundary)//210+1
    def regular_start(self,season):return 14 if self.two_week_preparation(season) else 7
    def maintenance_start(self,season):return self.regular_start(season)+84
    def postseason_start(self,season):return self.regular_start(season)+175

LEGACY_CALENDAR=SeasonCalendar(1000000)

def calendar_for(connection):
    cached=getattr(connection,'season_calendar',None)
    if cached is not None:return cached
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='season_calendar'").fetchone():return LEGACY_CALENDAR
    row=connection.execute('SELECT legacy_seasons FROM season_calendar WHERE id=1').fetchone()
    first=1000000
    if connection.execute("SELECT 1 FROM sqlite_master WHERE name='offseason_policy'").fetchone():
        columns={r[1] for r in connection.execute('PRAGMA table_info(offseason_policy)')}
        if 'schedule_first_season' in columns:
            policy=connection.execute('SELECT schedule_first_season FROM offseason_policy WHERE game_id=1').fetchone()
            if policy:first=policy[0]
    preparation=1000000;start=None
    if connection.execute("SELECT 1 FROM sqlite_master WHERE name='preparation_calendar'").fetchone():
        policy=connection.execute('SELECT first_season,start_day FROM preparation_calendar WHERE game_id=1').fetchone()
        if policy:preparation,start=policy
    return SeasonCalendar(row[0],first,preparation,start) if row else LEGACY_CALENDAR

def game_date(connection,day):return GameDate(day,calendar_for(connection))
def season_start(connection,season):return calendar_for(connection).start(season)
def season_end(connection,season):return season_start(connection,season+1)
def regular_day(season,week,weekday=0,*,calendar=SeasonCalendar()):
    return calendar.start(season)+calendar.regular_start(season)+(week-1)*7+(7 if week>=13 else 0)+weekday

def postseason_start(connection,season):
    calendar=calendar_for(connection);return calendar.start(season)+calendar.postseason_start(season)
def regular_day_for(connection,season,week,weekday=0):return regular_day(season,week,weekday,calendar=calendar_for(connection))
def contract_expiry(connection,season):
    calendar=calendar_for(connection)
    if calendar.two_week_preparation(season+1):return calendar.start(season+1)+2
    return calendar.start(season)+(210 if season<=calendar.legacy_seasons else 208)

@dataclass(frozen=True,order=True)
class GameDate:
    absolute_day:int=0
    calendar:SeasonCalendar=SeasonCalendar()
    def __post_init__(self):
        if type(self.absolute_day) is not int or self.absolute_day<0:raise ValueError('게임 일수는 시즌 준비 0일부터 시작합니다.')
    @property
    def season(self):return self.calendar.season_at(self.absolute_day)
    @property
    def day_in_season(self):return self.absolute_day-self.calendar.start(self.season)
    @property
    def season_days(self):return self.calendar.length(self.season)
    @property
    def compressed(self):return self.season_days==210
    @property
    def two_week_preparation(self):return self.calendar.two_week_preparation(self.season)
    @property
    def recruitment_week(self):return self.two_week_preparation and self.season>1 and self.is_preparation and self.week==1
    @property
    def recruitment_season(self):return self.season-1 if self.two_week_preparation else self.season
    @property
    def recruitment_period(self):return self.recruitment_week or self.is_offseason
    @property
    def regular_start(self):return self.calendar.regular_start(self.season)
    @property
    def maintenance_start(self):return self.calendar.maintenance_start(self.season)
    @property
    def postseason_start(self):return self.calendar.postseason_start(self.season)
    @property
    def revised_offseason(self):return self.two_week_preparation or (self.compressed and self.season>=self.calendar.offseason_schedule_first)
    @property
    def intake_open(self):return self.recruitment_period and (self.weekday()<=(2 if self.revised_offseason else 1) if self.compressed else self.week<=2)
    @property
    def draft_open(self):return self.recruitment_period and (self.weekday()==(2 if self.revised_offseason else 1) if self.compressed else self.week==2)
    @property
    def management_open(self):return self.recruitment_period and (self.weekday()>=(3 if self.revised_offseason else 2) if self.compressed else self.week==3)
    @property
    def renewal_open(self):return self.recruitment_period and self.weekday()==1 if self.revised_offseason else self.management_open if self.compressed else self.is_offseason and self.week==1
    @property
    def debut_open(self):return self.is_maintenance or (self.is_preparation and not self.is_founding) or (self.compressed and (self.management_open or (self.revised_offseason and self.is_offseason and self.weekday()==1)))
    @property
    def overall_week(self):return self.day_in_season//7+1
    @property
    def is_preparation(self):return self.day_in_season<self.regular_start
    @property
    def is_founding(self):return self.season==1 and self.day_in_season<7
    @property
    def is_maintenance(self):return self.maintenance_start<=self.day_in_season<self.maintenance_start+7
    @property
    def is_regular(self):return self.regular_start<=self.day_in_season<self.maintenance_start or self.maintenance_start+7<=self.day_in_season<self.postseason_start
    @property
    def is_postseason(self):return self.postseason_start<=self.day_in_season<self.postseason_start+21
    @property
    def is_offseason(self):return not self.two_week_preparation and self.day_in_season>=203
    @property
    def week(self):
        d=self.day_in_season
        if self.is_preparation:return d//7+1
        if self.is_maintenance:return 1
        if self.is_postseason:return (d-self.postseason_start)//7+1
        if self.is_offseason:return (d-203)//7+1
        return (d-self.regular_start)//7+1 if d<self.maintenance_start else (d-self.maintenance_start-7)//7+13
    def weekday(self):return self.absolute_day%7
    def after(self,days=1):
        if type(days) is not int or days<0:raise ValueError('진행 일수는 0 이상의 정수여야 합니다.')
        return GameDate(self.absolute_day+days,self.calendar)
    def __str__(self):
        phase='창단 준비' if self.is_founding else '시즌 준비' if self.is_preparation else '중간 정비' if self.is_maintenance else '정규' if self.is_regular else '포스트시즌' if self.is_postseason else '비시즌'
        return f'시즌 {self.season} · {phase} {self.week}주차 · {WEEKDAY_NAMES[self.weekday()]} (전체 {self.overall_week}/{self.season_days//7}주)'

def initialize_game_clock(connection):
    connection.execute('INSERT OR IGNORE INTO game_clock(game_id,absolute_day) SELECT 1,0 WHERE EXISTS(SELECT 1 FROM game WHERE id=1)')

def current_game_date(connection):
    setup=connection.execute("SELECT prep_day FROM founding_setup WHERE game_id=1 AND (status='active' OR (status='pending' AND protocol=2))").fetchone() if connection.execute("SELECT 1 FROM sqlite_master WHERE name='founding_setup'").fetchone() else None
    if setup:return game_date(connection,setup[0])
    row=connection.execute('SELECT absolute_day FROM game_clock WHERE game_id=1').fetchone()
    return game_date(connection,row[0]) if row else None

def is_monday(day):return day is not None and day.weekday()==0
