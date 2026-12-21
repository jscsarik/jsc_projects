from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import json,sqlite3,unittest
from idol_manager.database import Database
from idol_manager.finance_schema import V12_STATEMENTS
from idol_manager.finance_service import FinanceService
from tests import test_finance as fixture

class FinanceMigrationTests(unittest.TestCase):
    setUpClass=classmethod(fixture.FinanceTests.setUpClass.__func__)
    setUp=fixture.FinanceTests.setUp
    rows=fixture.FinanceTests.rows
    dump=fixture.FinanceTests.dump
    week=fixture.FinanceTests.week
    def old(self,day=23):
        # Build the genuine v11 structure. Merely dropping finance from v41
        # leaves later trade/calendar tables behind and cannot represent v11.
        from idol_manager import migrations as m
        with closing(sqlite3.connect(':memory:')) as old,closing(self.db.connect()) as source:
            for version in range(1,12):
                for statement in getattr(m,f'V{version}_STATEMENTS'):old.execute(statement)
                if version==3:
                    for statement in m.V3_PLAYER_STATEMENTS:old.execute(statement)
                if version==5:m._migrate_game_clock_v5(old)
            m.leader_guards(old)
            triggers=old.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'").fetchall()
            for name,_ in triggers:old.execute(f'DROP TRIGGER "{name}"')
            tables=[r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            for table in tables:
                columns=[r[1] for r in old.execute(f'PRAGMA table_info("{table}")')]
                names=','.join('"'+col+'"' for col in columns)
                rows=source.execute(f'SELECT {names} FROM "{table}"').fetchall()
                old.executemany(f'INSERT INTO "{table}" ({names}) VALUES ({",".join("?" for _ in columns)})',rows)
            for _,sql in triggers:old.execute(sql)
            old.execute('PRAGMA user_version=11');old.execute('UPDATE game_clock SET absolute_day=?',(day,))
            old.execute("UPDATE agencies SET funds_krw=123456789 WHERE id='ador'")
            old.commit()
            with closing(sqlite3.connect(self.path)) as destination:old.backup(destination)
    def test_backup_additive_migration_all_old_tables_unchanged_no_retroactive_pay(self):
        self.old()
        with closing(self.db.connect()) as c:
            before={t:[tuple(r) for r in c.execute('SELECT * FROM "'+t+'" ORDER BY 1')] for t, in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()}
        db=Database(self.path);self.assertTrue(db.last_backup_path.is_file());self.db=db;self.finance=FinanceService(db)
        with closing(db.connect()) as c:
            from idol_manager.season32_schema import DATE_COLUMNS,map_day,json_dates
            for t,rows in before.items():
                columns=[r[1] for r in c.execute(f'PRAGMA table_info("{t}")')]
                def mapped(row):
                    result=[]
                    for name,value in zip(columns,row):
                        if t not in ('legacy_game_clock','calendar_v9_archive') and name in DATE_COLUMNS:value=map_day(value)
                        if name.endswith('_json') and value is not None:
                            try:value=json_dates(json.loads(value))
                            except (ValueError,TypeError):pass
                        result.append(value)
                    return tuple(result)
                actual=[tuple(r) for r in c.execute('SELECT * FROM "'+t+'" ORDER BY 1')]
                # v25 intentionally translates calendar dates and date-bearing
                # JSON. Every non-date field must still compare exactly.
                def decoded(row):
                    values=[]
                    for name,value in zip(columns,row):
                        if name.endswith('_json') and value is not None:
                            try:value=json.loads(value)
                            except (ValueError,TypeError):pass
                        values.append(value)
                    return tuple(values)
                self.assertEqual([mapped(r) for r in rows],[decoded(r) for r in actual],t)
            from idol_manager.migrations import SCHEMA_VERSION
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM finance_ledger').fetchone()[0],10)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM finance_payroll').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT DISTINCT start_day FROM finance_contracts').fetchall()[0][0],map_day(23))
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
        self.week(4);self.assertEqual(self.rows('SELECT COUNT(*) FROM finance_payroll'),[(0,)])
        self.assertEqual(self.rows("SELECT funds_krw FROM agencies WHERE id='ador'"),[(123456789,)])
        self.assertEqual(self.finance.dashboard('ador')['next_pay_week'],8)
        self.week(5);self.assertEqual(self.rows("SELECT funds_krw FROM agencies WHERE id='ador'"),[(132356789,)])
        before=self.dump();self.assertIsNone(Database(self.path).last_backup_path);self.assertEqual(before,self.dump())
    def test_failed_migration_rolls_back_version_cash_and_every_table(self):
        self.old();before=self.dump()
        with patch('idol_manager.migrations.V12_STATEMENTS',V12_STATEMENTS+('INVALID SQL',)):
            with self.assertRaises(sqlite3.OperationalError):Database(self.path)
        self.assertEqual(before,self.dump());self.assertEqual(self.rows('PRAGMA user_version'),[(11,)])
    def test_legacy_already_closed_season_does_not_receive_past_bonus(self):
        with closing(self.db.connect()) as c,c:c.execute("INSERT INTO season_finals(season,status,frozen_json,standings_json) VALUES (1,'completed','{}','[]')")
        self.old(195);self.db=Database(self.path)
        from idol_manager.finance_service import close_season
        with closing(self.db.connect()) as c,c:close_season(c,1,195)
        self.assertFalse(self.rows("SELECT 1 FROM finance_settlements WHERE kind='bonus'"))
