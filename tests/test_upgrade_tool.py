import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from db_migrations import upgrade as migration


class UpgradeToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "业务库.sqlite"
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript("""
                CREATE TABLE items (
                    id INTEGER PRIMARY KEY, name TEXT UNIQUE, category TEXT,
                    stock_enabled INTEGER DEFAULT 0, stock_qty INTEGER DEFAULT 0
                );
                INSERT INTO items VALUES (1, '笔', NULL, 1, 10), (2, '资料', ' 历史分类 ', 0, 0);
                CREATE TABLE records (
                    id INTEGER PRIMARY KEY, item_name TEXT, item_category TEXT,
                    person TEXT, remark TEXT, item_id INTEGER
                );
                INSERT INTO records VALUES (1, '笔', NULL, '张三', '历史备注', 1);
                CREATE TABLE return_records (id INTEGER PRIMARY KEY, record_id INTEGER, remark TEXT, item_category TEXT);
                INSERT INTO return_records VALUES (1, 1, '历史归还', NULL);
            """)

    def tearDown(self):
        self.temp.cleanup()

    def snapshot(self):
        with closing(sqlite3.connect(self.path)) as conn:
            return conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall(), {
                table: conn.execute(f'SELECT * FROM "{table}" ORDER BY 1').fetchall()
                for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }

    def test_check_is_readonly_and_reports_missing_fields(self):
        before = self.path.read_bytes()
        report = migration.upgrade(self.path, check_only=True)
        self.assertTrue(report["needs_upgrade"])
        self.assertIn("items.category_id", report["missing_columns"])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse((self.path.parent / "backups").exists())

    def test_schema_only_preserves_original_data_and_leaves_new_tables_empty(self):
        sql = Path(migration.__file__).with_name("20261022_schema_only.sql").read_text(encoding="utf-8")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("INSERT INTO records VALUES (2, '笔', '', '李四', '同名未关联', NULL)")
            original_columns = {
                table: [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]
                for table in ("items", "records", "return_records")
            }
            original_data = {
                table: conn.execute(f'SELECT * FROM "{table}" ORDER BY id').fetchall()
                for table in original_columns
            }
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript(sql)
            for table, fields in original_columns.items():
                projection = ", ".join(f'"{field}"' for field in fields)
                self.assertEqual(conn.execute(f'SELECT {projection} FROM "{table}" ORDER BY id').fetchall(), original_data[table])
            for table in ("categories", "app_migrations"):
                self.assertEqual(conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT category_id FROM items").fetchall(), [(None,), (None,)])
            self.assertEqual(conn.execute("SELECT project_code, project_name, project_manager, project_info_required FROM records").fetchall(), [("", "", "", 0)] * 2)
            self.assertEqual([row[2] for row in conn.execute("PRAGMA index_info(idx_items_category_id)")], ["category_id"])
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
        after = self.snapshot()
        with closing(sqlite3.connect(self.path)) as conn:
            with self.assertRaises(sqlite3.OperationalError):
                conn.executescript(sql)
            conn.rollback()
        self.assertEqual(self.snapshot(), after)

    def test_full_upgrade_backup_and_repeat_preserve_all_data(self):
        report = migration.upgrade(self.path)
        self.assertEqual(report["status"], "upgraded")
        backup = Path(report["backup"])
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute("SELECT stock_qty FROM items WHERE id=1").fetchone()[0], 10)
            self.assertNotIn("category_id", [row[1] for row in conn.execute("PRAGMA table_info(items)")])
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT remark, item_category, project_code, project_info_required FROM records").fetchall(), [("历史备注", '办公用品', "", 0)])
            self.assertEqual(conn.execute("SELECT * FROM return_records").fetchall(), [(1, 1, "历史归还", '办公用品')])
            self.assertEqual(conn.execute("SELECT category FROM items ORDER BY id").fetchall(), [("办公用品",), ("历史分类",)])
            self.assertEqual(conn.execute("SELECT stock_qty FROM items WHERE id=1").fetchone()[0], 10)
        before = self.snapshot()
        self.assertEqual(migration.upgrade(self.path)["status"], "already_current")
        self.assertFalse(migration.upgrade(self.path, check_only=True)["needs_upgrade"])
        self.assertEqual(before, self.snapshot())
        self.assertEqual(len(list(backup.parent.glob("*.sqlite"))), 1)

    def test_partial_project_upgrade_preserves_entered_values_and_category_settings(self):
        sql = Path(migration.__file__).with_name("20261020_item_categories.sql").read_text(encoding="utf-8")
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript(sql + """
                ALTER TABLE categories ADD COLUMN project_info_required INTEGER NOT NULL DEFAULT 0;
                ALTER TABLE records ADD COLUMN project_code TEXT NOT NULL DEFAULT '';
                UPDATE categories SET project_info_required=1 WHERE name='办公用品';
                UPDATE records SET project_code='001-OLD';
                DELETE FROM categories WHERE name='宣传册';
            """)
        report = migration.upgrade(self.path)
        self.assertEqual(report["status"], "upgraded")
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT project_code, project_name, project_info_required FROM records").fetchall(), [("001-OLD", "", 0)])
            self.assertEqual(conn.execute("SELECT project_info_required FROM categories WHERE name='办公用品'").fetchone()[0], 1)
            self.assertFalse(conn.execute("SELECT 1 FROM categories WHERE name='宣传册'").fetchall())

    def test_failure_rolls_back_all_structure_and_data(self):
        before = self.snapshot()
        original = migration.statements

        def broken(path):
            yield from original(path)
            if path.name == "20261020_project_info.sql":
                yield "INSERT INTO nonexistent_table VALUES (1);"

        with patch.object(migration, "statements", broken):
            with self.assertRaisesRegex(RuntimeError, "已回滚"):
                migration.upgrade(self.path)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(len(list((self.path.parent / "backups").glob("*.sqlite"))), 1)

    def test_missing_file_and_wrong_database_are_rejected(self):
        missing = self.path.parent / "typo.sqlite"
        with self.assertRaisesRegex(ValueError, "不存在"):
            migration.upgrade(missing)
        self.assertFalse(missing.exists())
        wrong = self.path.parent / "wrong.sqlite"
        with closing(sqlite3.connect(wrong)) as conn:
            conn.execute("CREATE TABLE other (id INTEGER)")
        with self.assertRaisesRegex(ValueError, "缺少基础字段"):
            migration.upgrade(wrong)
        self.assertFalse((self.path.parent / "backups").exists())

    def test_incompatible_project_column_type_is_rejected(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("ALTER TABLE records ADD COLUMN project_code INTEGER")
        with self.assertRaisesRegex(ValueError, "project_code 类型"):
            migration.upgrade(self.path)

    def test_combined_sql_matches_separate_scripts(self):
        root = Path(migration.__file__).parent
        separate = [sql for _marker, name in migration.MIGRATIONS[:2] for sql in migration.statements(root / name)
                    if not sql.upper().startswith(("PRAGMA", "BEGIN", "COMMIT"))]
        combined = [sql for sql in migration.statements(root / "20261020_upgrade_all.sql")
                    if not sql.upper().startswith(("PRAGMA", "BEGIN", "COMMIT"))]
        self.assertEqual(separate, combined)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript((root / "20261020_upgrade_all.sql").read_text(encoding="utf-8"))
            conn.executescript((root / "20261021_default_office_category.sql").read_text(encoding="utf-8"))
            conn.executescript((root / "20261021_sync_record_categories.sql").read_text(encoding="utf-8"))
            conn.executescript((root / "20261202_admin_account.sql").read_text(encoding="utf-8"))
        self.assertEqual(migration.upgrade(self.path)["status"], "already_current")
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA table_info(admins)").fetchall()[0][1], "id")

    def test_verification_sql_is_readonly_and_backup_directory_is_configurable(self):
        directory = self.path.parent / "自定义备份"
        report = migration.upgrade(self.path, backup_dir=directory)
        self.assertEqual(Path(report["backup"]).parent, directory)
        before = self.snapshot()
        root = Path(migration.__file__).parent
        with closing(migration.connect_existing(self.path, readonly=True)) as conn:
            # SELECT and PRAGMA statements should run on a read-only connection.
            conn.executescript((root / "20261020_verify.sql").read_text(encoding="utf-8"))
            self.assertEqual(conn.total_changes, 0)
        self.assertEqual(before, self.snapshot())

    def test_sync_upgrade_preserves_renamed_office_and_skips_completed_data_repairs(self):
        migration.upgrade(self.path)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE categories SET name='日常办公' WHERE name='办公用品'")
            conn.execute("UPDATE items SET category='日常办公' WHERE category='办公用品'")
            conn.execute("DELETE FROM app_migrations WHERE name='sync_record_categories_v1'")
        report = migration.upgrade(self.path)
        self.assertEqual(report['status'], 'upgraded')
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM categories WHERE name='办公用品'").fetchone())
            self.assertEqual(conn.execute('SELECT item_category FROM records').fetchone()[0], '日常办公')
            self.assertEqual(conn.execute('SELECT item_category FROM return_records').fetchone()[0], '日常办公')


if __name__ == "__main__":
    unittest.main()
