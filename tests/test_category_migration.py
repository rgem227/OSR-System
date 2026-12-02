import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import app as application


MIGRATION = Path(__file__).resolve().parents[1] / "db_migrations" / "20261020_item_categories.sql"


class CategoryMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "legacy.sqlite"
        self.original_database = application.app.config["DATABASE"]
        self.sql = MIGRATION.read_text(encoding="utf-8")
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript("""
                CREATE TABLE items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
                    code TEXT, category TEXT, stock_enabled INTEGER DEFAULT 0,
                    stock_qty INTEGER DEFAULT 0, warn_qty INTEGER DEFAULT 0,
                    needs_return INTEGER DEFAULT 0, created_at TEXT, updated_at TEXT
                );
                INSERT INTO items (name, category, stock_enabled, stock_qty, warn_qty, needs_return)
                VALUES ('笔', NULL, 1, 10, 3, 0), ('礼盒', '伴手礼', 0, 0, 0, 0),
                       ('展板', ' 旧分类 ', 1, 2, 1, 1), ('剪刀', '  ', 0, 0, 0, 1),
                       ('横幅', '旧分类', 0, 0, 0, 0);
                CREATE TABLE records (
                    id INTEGER PRIMARY KEY, date TEXT, item_name TEXT, quantity INTEGER,
                    unit TEXT, department TEXT, person TEXT, remark TEXT,
                    item_id INTEGER, item_category TEXT, created_at TEXT
                );
                INSERT INTO records VALUES
                    (1, '2026-01-01', '笔', 1, '支', '行政', '张三', '旧记录', 1, NULL, '2026-01-01'),
                    (2, '2026-01-01', '展板', 1, '件', '行政', '李四', '', 3, '历史分类', '2026-01-01');
                CREATE TABLE return_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, record_id INTEGER NOT NULL UNIQUE,
                    item_id INTEGER, item_name TEXT NOT NULL, item_category TEXT,
                    quantity INTEGER NOT NULL, unit TEXT, department TEXT,
                    person TEXT NOT NULL, issue_date TEXT NOT NULL, return_date TEXT NOT NULL,
                    result TEXT NOT NULL, remark TEXT, created_at TEXT, updated_at TEXT
                );
                INSERT INTO return_records
                    (record_id, item_id, item_name, item_category, quantity, person, issue_date, return_date, result)
                VALUES (2, 3, '展板', '历史分类', 1, '李四', '2026-01-01', '2026-01-02', 'returned');
            """)

    def tearDown(self):
        application.app.config["DATABASE"] = self.original_database
        self.temp.cleanup()

    def history(self, conn):
        return [conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall() for table in ("records", "return_records")]

    def classifications(self, conn):
        return {
            "categories": conn.execute("SELECT name FROM categories ORDER BY name").fetchall(),
            "items": conn.execute("SELECT i.name, i.category, c.name FROM items i LEFT JOIN categories c ON c.id = i.category_id ORDER BY i.id").fetchall(),
        }

    def test_sql_upgrade_preserves_history_and_stock(self):
        with closing(sqlite3.connect(self.path)) as conn:
            before = self.history(conn)
            inventory = conn.execute("SELECT id, stock_enabled, stock_qty, warn_qty, needs_return FROM items ORDER BY id").fetchall()
            conn.executescript(self.sql)
            self.assertEqual(before, self.history(conn))
            self.assertEqual(inventory, conn.execute("SELECT id, stock_enabled, stock_qty, warn_qty, needs_return FROM items ORDER BY id").fetchall())
            result = self.classifications(conn)
            self.assertEqual(len(result["categories"]), 3)
            self.assertEqual([row[1] for row in result["items"]], ["办公用品", "伴手礼", "旧分类", "办公用品", "旧分类"])
            self.assertTrue(all(row[1] == row[2] for row in result["items"]))
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(conn.execute("SELECT name FROM app_migrations").fetchall(), [("item_categories_v1",)])

    def test_manual_and_automatic_migration_are_compatible(self):
        automatic = Path(self.temp.name) / "automatic.sqlite"
        with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(automatic)) as target:
            source.backup(target)
            source.executescript(self.sql)
            expected = self.classifications(source)
        application.app.config["DATABASE"] = str(automatic)
        application.init_db()
        with closing(sqlite3.connect(automatic)) as conn:
            self.assertEqual(expected, self.classifications(conn))
        # Starting the app after manual SQL must not reset categories or history snapshots.
        application.app.config["DATABASE"] = str(self.path)
        application.init_db()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            self.assertEqual(expected, self.classifications(conn))
            conn.execute("DELETE FROM categories WHERE name = '宣传册'")
            conn.execute("UPDATE categories SET name = '日常办公' WHERE name = '办公用品'")
            conn.execute("UPDATE items SET category = '日常办公' WHERE category = '办公用品'")
        application.init_db()
        with closing(sqlite3.connect(self.path)) as conn:
            names = [row[0] for row in self.classifications(conn)["categories"]]
            self.assertNotIn("宣传册", names)
            self.assertNotIn("办公用品", names)
            self.assertIn("日常办公", names)

    def test_repeat_execution_fails_without_changing_existing_data(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript(self.sql)
            before = self.classifications(conn)
            with self.assertRaisesRegex(sqlite3.OperationalError, "duplicate column name"):
                conn.executescript(self.sql)
            conn.rollback()
            self.assertEqual(before, self.classifications(conn))


if __name__ == "__main__":
    unittest.main()
