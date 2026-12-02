import csv
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import app as application
from tests import support


class ProjectInfoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = application.app.config["DATABASE"]
        self.path = Path(self.temp.name) / "test.sqlite"
        application.app.config.update(DATABASE=str(self.path), TESTING=True)
        application.init_db()
        self.client = application.app.test_client()
        support.login(self.client)
        self.office = support.create_category(self.client, "办公用品")
        self.gift = support.create_category(self.client, "伴手礼", project_info_required=True)
        self.client.post("/api/items", json={"name": "普通物品", "category_id": self.office})
        response = self.client.post("/api/items", json={"name": "项目礼盒", "category_id": self.gift, "stock_enabled": True, "stock_qty": 3, "needs_return": True})
        self.item_id = response.get_json()["id"]
        self.payload = {"date": "2026-10-20", "item_name": "项目礼盒", "quantity": 1, "person": "张三"}
        self.projects = {"project_code": "001-A", "project_name": "城市项目", "project_manager": "李经理"}

    def tearDown(self):
        application.app.config["DATABASE"] = self.original
        self.temp.cleanup()

    def record(self, **changes):
        response = self.client.post("/api/records", json={**self.payload, **self.projects, **changes})
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def stock(self):
        return next(i["stock_qty"] for i in self.client.get("/api/items").get_json() if i["id"] == self.item_id)

    def csv_rows(self, endpoint, **filters):
        response = self.client.get(endpoint, query_string=filters)
        self.assertEqual(response.status_code, 200)
        return list(csv.DictReader(io.StringIO(response.data.decode("utf-8-sig").lstrip("\ufeff"))))

    def test_category_flag_and_item_configuration(self):
        categories = self.client.get("/api/categories").get_json()
        self.assertTrue(all(c["project_info_required"] == (1 if c["id"] == self.gift else 0) for c in categories))
        item = self.client.get("/api/items", query_string={"category_id": self.gift}).get_json()[0]
        self.assertEqual(item["project_info_required"], 1)
        self.client.patch(f"/api/categories?id={self.gift}", json={"name": "项目伴手礼"})
        category = next(c for c in self.client.get("/api/categories").get_json() if c["id"] == self.gift)
        self.assertEqual(category["project_info_required"], 1)
        response = self.client.post("/api/categories", json={"name": "新项目分类", "project_info_required": True})
        self.assertEqual(response.status_code, 200)

    def test_missing_fields_and_forged_flags_are_rejected_without_stock_changes(self):
        for missing in self.projects:
            for invalid in ["", "   "]:
                response = self.client.post("/api/records", json={**self.payload, **self.projects, missing: invalid, "project_info_required": False, "category_id": 1})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.get_json()["project_info_required"], 1)
        self.assertEqual(self.client.get("/api/records").get_json(), [])
        self.assertEqual(self.stock(), 3)

    def test_text_is_trimmed_and_leading_zeros_are_preserved(self):
        self.record(project_code=" 001-A ", project_name=' 项目 "<>&\' ', project_manager=" 李经理 ")
        record = self.client.get("/api/records").get_json()[0]
        self.assertEqual(record["project_code"], "001-A")
        self.assertEqual(record["project_name"], '项目 "<>&\'')
        self.assertEqual(record["project_manager"], "李经理")
        self.assertEqual(record["project_info_required"], 1)
        self.assertEqual(self.stock(), 2)

    def test_invalid_types_and_excessive_lengths_are_rejected(self):
        for field, _label, limit in application.PROJECT_FIELDS:
            for invalid in ["长" * (limit + 1), ["x"], {"x": 1}, 123]:
                response = self.client.post("/api/records", json={**self.payload, **self.projects, field: invalid})
                self.assertEqual(response.status_code, 400, response.get_json())
        self.assertEqual(self.stock(), 3)

    def test_required_snapshot_survives_configuration_change_and_reclassification(self):
        record = self.record()
        self.client.patch(f"/api/categories?id={self.gift}", json={"project_info_required": False})
        self.client.patch(f"/api/items?id={self.item_id}", json={"category_id": self.office})
        response = self.client.patch(f'/api/records?id={record["id"]}', json={**self.payload, **self.projects, "project_code": ""})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.stock(), 2)
        # Older callers may omit project fields; that must preserve existing values.
        response = self.client.patch(f'/api/records?id={record["id"]}', json={**self.payload, "remark": "备注变更"})
        self.assertEqual(response.status_code, 200, response.get_json())
        old = self.client.get("/api/records").get_json()[0]
        self.assertEqual(old["project_code"], "001-A")
        self.assertEqual(old["project_info_required"], 1)
        self.assertEqual(self.client.post("/api/records", json=self.payload).status_code, 200)

    def test_legacy_record_remains_optional_but_new_records_use_current_rule(self):
        self.client.patch(f"/api/categories?id={self.gift}", json={"project_info_required": False})
        legacy = self.client.post("/api/records", json=self.payload).get_json()
        self.client.patch(f"/api/categories?id={self.gift}", json={"project_info_required": True})
        response = self.client.patch(f'/api/records?id={legacy["id"]}', json={**self.payload, "remark": "仅修改旧备注"})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.client.post("/api/records", json=self.payload).status_code, 400)
        self.assertEqual(self.client.get("/api/records").get_json()[0]["project_info_required"], 0)

    def test_switching_item_uses_new_category_rule_and_rolls_back_on_failure(self):
        source = self.client.get("/api/items", query_string={"category_id": self.office}).get_json()[0]
        old_payload = {**self.payload, "item_name": source["name"]}
        old = self.client.post("/api/records", json=old_payload).get_json()
        response = self.client.patch(f'/api/records?id={old["id"]}', json=self.payload)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.stock(), 3)
        response = self.client.patch(f'/api/records?id={old["id"]}', json={**self.payload, **self.projects})
        self.assertEqual(response.status_code, 200, response.get_json())
        record = self.client.get("/api/records").get_json()[0]
        self.assertEqual(record["project_info_required"], 1)
        self.assertEqual(record["project_code"], "001-A")
        self.assertEqual(self.stock(), 2)

    def test_project_filters_and_exports_match_for_issues_and_returns(self):
        selected = self.record()
        self.record(project_code="002-B", project_name="其他项目")
        query = {"project_code": "001", "project_name": "城市", "person": "张三", "category": "伴手礼"}
        issues = self.client.get("/api/records", query_string=query).get_json()
        self.assertEqual(len(issues), 1)
        rows = self.csv_rows("/api/export", **query)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["项目编码"], "001-A")
        self.assertEqual(rows[0]["项目经理"], "李经理")
        token = selected["return_token"]
        self.client.patch(f"/api/categories?id={self.gift}", json={"project_info_required": False})
        self.assertEqual(self.client.get(f"/api/returns/{token}").get_json()["project_name"], "城市项目")
        self.assertEqual(self.client.post(f"/api/returns/{token}", json={"action": "returned"}).status_code, 200)
        returns = self.client.get("/api/return-records", query_string=query).get_json()
        self.assertEqual(len(returns), 1)
        self.assertEqual(returns[0]["project_manager"], "李经理")
        self.assertEqual(self.csv_rows("/api/return-export", **query)[0]["项目名称"], "城市项目")
        self.assertEqual(self.csv_rows("/api/return-export", project_code="002"), [])

    def test_unified_keyword_matches_any_project_field_and_respects_other_filters(self):
        selected = self.record()
        self.record(project_code="002-B", project_name="其他项目", project_manager="王经理", person="李四")
        for keyword in ["001", "城市", "李经理", " 李经理 "]:
            query = {"project_keyword": keyword, "person": "张三", "category": "伴手礼"}
            records = self.client.get("/api/records", query_string=query).get_json()
            self.assertEqual(len(records), 1, keyword)
            self.assertEqual(records[0]["project_code"], "001-A")
            self.assertEqual(len(self.csv_rows("/api/export", **query)), 1)
        self.assertEqual(self.client.get("/api/records", query_string={"project_keyword": "王经理", "person": "张三"}).get_json(), [])
        self.assertEqual(self.csv_rows("/api/export", project_keyword="不存在"), [])
        self.assertEqual(len(self.client.get("/api/records", query_string={"project_keyword": "   "}).get_json()), 2)
        self.client.post('/api/returns/' + selected["return_token"], json={"action": "returned"})
        for keyword in ["001", "城市", "李经理"]:
            query = {"project_keyword": keyword}
            self.assertEqual(len(self.client.get("/api/return-records", query_string=query).get_json()), 1)
            self.assertEqual(len(self.csv_rows("/api/return-export", **query)), 1)
        self.assertEqual(self.csv_rows("/api/return-export", project_keyword="王经理"), [])


class ProjectMigrationTests(unittest.TestCase):
    def test_sql_upgrade_matches_automatic_upgrade_and_preserves_history(self):
        original = application.app.config["DATABASE"]
        try:
            with tempfile.TemporaryDirectory() as temp:
                manual = Path(temp) / "manual.sqlite"
                automatic = Path(temp) / "automatic.sqlite"
                with closing(sqlite3.connect(manual)) as conn:
                    conn.executescript("""
                        CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT);
                        INSERT INTO categories VALUES (1, '办公用品', '2026-01-01');
                        CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT UNIQUE, category TEXT, category_id INTEGER, code TEXT, created_at TEXT);
                        INSERT INTO items VALUES (1, '笔', '办公用品', 1, '', '2026-01-01');
                        CREATE TABLE records (id INTEGER PRIMARY KEY, date TEXT, item_name TEXT, quantity INTEGER, unit TEXT, department TEXT, person TEXT, remark TEXT, item_id INTEGER, item_category TEXT, created_at TEXT);
                        INSERT INTO records VALUES (1, '2026-01-01', '笔', 1, '支', '行政', '张三', '历史备注', 1, '办公用品', '2026-01-01');
                        CREATE TABLE app_migrations (name TEXT PRIMARY KEY);
                        INSERT INTO app_migrations VALUES ('item_categories_v1');
                    """)
                    before = conn.execute("SELECT * FROM records").fetchall()
                    with closing(sqlite3.connect(automatic)) as target:
                        conn.backup(target)
                    sql = (Path(application.BASE_DIR) / "db_migrations" / "20261020_project_info.sql").read_text(encoding="utf-8")
                    conn.executescript(sql)
                    after = conn.execute("SELECT * FROM records").fetchall()
                    self.assertEqual([row[:-4] for row in after], before)
                    self.assertEqual(after[0][-4:], ("", "", "", 0))
                    with self.assertRaisesRegex(sqlite3.OperationalError, "duplicate column name"):
                        conn.executescript(sql)
                    conn.rollback()
                for database in [manual, automatic]:
                    application.app.config["DATABASE"] = str(database)
                    application.init_db()
                    application.init_db()
                    with closing(sqlite3.connect(database)) as conn:
                        self.assertEqual(conn.execute("SELECT project_info_required FROM categories").fetchall(), [(0,)])
                        self.assertEqual(conn.execute("SELECT project_code, project_name, project_manager, project_info_required FROM records").fetchall(), [("", "", "", 0)])
                        self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                        self.assertEqual(conn.execute("SELECT COUNT(*) FROM app_migrations WHERE name = 'item_project_info_v1'").fetchone()[0], 1)
        finally:
            application.app.config["DATABASE"] = original


if __name__ == "__main__":
    unittest.main()
