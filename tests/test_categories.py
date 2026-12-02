import csv
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import app as application
from tests import support


class CategoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_database = application.app.config["DATABASE"]
        application.app.config.update(DATABASE=str(Path(self.temp.name) / "test.sqlite"), TESTING=True)
        application.init_db()
        self.client = application.app.test_client()
        support.login(self.client)
        self.office = support.create_category(self.client, "办公用品")
        self.gift = support.create_category(self.client, "伴手礼")
        self.brochure = support.create_category(self.client, "宣传册")
        self.categories = self.client.get("/api/categories").get_json()

    def tearDown(self):
        application.app.config["DATABASE"] = self.original_database
        self.temp.cleanup()

    def create_item(self, name="测试物品", **extra):
        result = self.client.post("/api/items", json={"name": name, "category_id": self.gift, **extra})
        self.assertEqual(result.status_code, 200, result.get_json())
        return result.get_json()["id"]

    def create_record(self, name="测试物品", **extra):
        result = self.client.post("/api/records", json={
            "date": "2026-10-20", "item_name": name, "quantity": 1,
            "person": "张三", "department": "市场部", **extra,
        })
        self.assertEqual(result.status_code, 200, result.get_json())
        return result.get_json()

    def csv_rows(self, endpoint, **filters):
        result = self.client.get(endpoint, query_string=filters)
        self.assertEqual(result.status_code, 200)
        return list(csv.DictReader(io.StringIO(result.data.decode("utf-8-sig").lstrip("\ufeff"))))

    def test_items_are_not_seeded_and_fall_back_to_office_category(self):
        items = self.client.get("/api/items").get_json()
        self.assertEqual(items, [])
        self.assertEqual(self.client.get("/api/departments").get_json(), [])
        result = self.client.post("/api/items", json={"name": "默认分类物品"})
        self.assertEqual(result.status_code, 200)
        self.assertTrue(any(i["name"] == "默认分类物品" for i in self.client.get("/api/items", query_string={"category_id": self.office}).get_json()))

    def test_category_validation_and_delete_protection(self):
        for name in ["", "   ", "办公用品", " 办公用品 ", "长" * 51, "含\n换行"]:
            self.assertEqual(self.client.post("/api/categories", json={"name": name}).status_code, 400)
        result = self.client.post("/api/categories", json={"name": ' 活动物料 "<>&\' '})
        self.assertEqual(result.status_code, 200)
        category_id = result.get_json()["id"]
        self.client.post("/api/items", json={"name": "办公用品测试物品", "category_id": self.office})
        self.assertEqual(self.client.delete(f"/api/categories?id={self.office}").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/categories?id={category_id}").status_code, 200)
        self.assertEqual(self.client.patch("/api/categories?id=999999", json={"name": "不存在"}).status_code, 404)
        self.assertEqual(self.client.patch(f"/api/categories?id={self.gift}", json={"name": "办公用品"}).status_code, 400)

    def test_unknown_category_rejected_and_manual_item_allowed(self):
        self.assertEqual(self.client.post("/api/items", json={"name": "无效", "category_id": 999999}).status_code, 400)
        item_id = self.create_item()
        self.assertEqual(self.client.patch(f"/api/items?id={item_id}", json={"category_id": 999999}).status_code, 400)
        self.assertEqual(self.client.patch("/api/items?id=999999", json={"name": "不存在"}).status_code, 404)
        self.assertEqual(self.client.post("/api/records", json={
            "date": "2026-10-20", "item_name": "未建档物品", "quantity": 1, "person": "张三",
        }).status_code, 200)
        self.assertEqual(self.client.get('/api/records').get_json()[0]['item_category'], '办公用品')

    def test_batch_change_is_atomic_and_preserves_stock_settings(self):
        first = self.create_item("礼盒", stock_enabled=True, stock_qty=9, warn_qty=2, needs_return=True)
        second = self.create_item("宣传单")
        result = self.client.patch("/api/items/batch-category", json={"item_ids": [first, 999999], "category_id": self.brochure})
        self.assertEqual(result.status_code, 400)
        self.assertEqual(len(self.client.get("/api/items", query_string={"category_id": self.gift}).get_json()), 2)
        for invalid in [[], ["1"], [True], [-1], "1"]:
            self.assertEqual(self.client.patch("/api/items/batch-category", json={"item_ids": invalid, "category_id": self.brochure}).status_code, 400)
        result = self.client.patch("/api/items/batch-category", json={"item_ids": [first, second, first], "category_id": self.brochure})
        self.assertEqual(result.get_json()["count"], 2)
        items = self.client.get("/api/items", query_string={"category_id": self.brochure}).get_json()
        self.assertEqual(len(items), 2)
        item = next(i for i in items if i["id"] == first)
        self.assertEqual((item["stock_qty"], item["warn_qty"], item["stock_enabled"], item["needs_return"]), (9, 2, 1, 1))

    def test_rename_reclassify_and_record_edit_keep_current_category(self):
        item_id = self.create_item(stock_enabled=True, stock_qty=1)
        record = self.create_record()
        self.assertEqual(self.client.patch(f"/api/categories?id={self.gift}", json={"name": "定制伴手礼"}).status_code, 200)
        self.assertEqual(self.client.get("/api/items", query_string={"category_id": self.gift}).get_json()[0]["category"], "定制伴手礼")
        self.assertEqual(self.client.patch(f"/api/items?id={item_id}", json={"category_id": self.brochure}).status_code, 200)
        # Editing a remark with zero remaining stock must restore/re-deduct the old quantity.
        result = self.client.patch(f'/api/records?id={record["id"]}', json={
            "date": "2026-10-20", "item_name": "测试物品", "quantity": 1, "person": "张三", "remark": "补充备注",
        })
        self.assertEqual(result.status_code, 200, result.get_json())
        self.assertEqual(self.client.get("/api/records").get_json()[0]["item_category"], "宣传册")
        names = [c["name"] for c in self.client.get("/api/categories?scope=records").get_json()]
        self.assertNotIn("伴手礼", names)
        self.assertIn("定制伴手礼", names)

    def test_query_and_export_filters_match(self):
        self.create_item()
        self.create_record()
        self.create_record(person="李四", department="行政部")
        self.create_record(date="2025-01-01")
        query = {"start_date": "2026-01-01", "end_date": "2026-12-31", "category": "伴手礼", "person": "张", "department": "市场", "item_name": "测试"}
        records = self.client.get("/api/records", query_string=query).get_json()
        rows = self.csv_rows("/api/export", **query)
        self.assertEqual(len(records), 1)
        self.assertEqual(len(rows), len(records))
        self.assertEqual(rows[0]["分类"], "伴手礼")
        self.assertEqual(len(self.csv_rows("/api/export", category="宣传册")), 0)

    def test_return_uses_synced_category_after_old_category_deleted(self):
        item_id = self.create_item(stock_enabled=True, stock_qty=3, needs_return=True)
        record = self.create_record()
        self.client.patch(f"/api/items?id={item_id}", json={"category_id": self.brochure})
        self.assertEqual(self.client.delete(f"/api/categories?id={self.gift}").status_code, 200)
        result = self.client.post(f'/api/returns/{record["return_token"]}', json={"action": "returned"})
        self.assertEqual(result.status_code, 200, result.get_json())
        rows = self.client.get("/api/return-records", query_string={"category": "宣传册", "person": "张三"}).get_json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["item_category"], "宣传册")
        self.assertEqual(self.csv_rows("/api/return-export", category="宣传册")[0]["分类"], "宣传册")
        self.assertNotIn("伴手礼", [c["name"] for c in self.client.get("/api/categories?scope=returns").get_json()])
        item = self.client.get("/api/items", query_string={"category_id": self.brochure}).get_json()[0]
        self.assertEqual(item["stock_qty"], 3)

    def test_restart_does_not_restore_deleted_categories_or_reclassify_history(self):
        self.client.delete(f"/api/categories?id={self.gift}")
        self.client.patch(f"/api/categories?id={self.office}", json={"name": "日常办公"})
        with closing(sqlite3.connect(application.app.config["DATABASE"])) as conn, conn:
            conn.execute("INSERT INTO records (date, item_name, quantity, person, item_category) VALUES ('2026-10-20', '旧记录', 1, '张三', NULL)")
        application.init_db()
        application.init_db()
        self.assertEqual([c["name"] for c in self.client.get("/api/categories").get_json()], ["日常办公", "宣传册"])
        self.assertEqual(len(self.client.get("/api/records?category_empty=1").get_json()), 1)
        self.assertEqual(len(self.csv_rows("/api/export", category_empty=1)), 1)

    def test_old_database_upgrade_retains_categories_and_history(self):
        legacy_path = Path(self.temp.name) / "legacy.sqlite"
        with closing(sqlite3.connect(legacy_path)) as conn, conn:
            conn.executescript("""
                CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT UNIQUE, code TEXT, category TEXT, created_at TEXT);
                INSERT INTO items VALUES (1, '笔', NULL, NULL, '2026-01-01');
                INSERT INTO items VALUES (2, '资料', NULL, ' 旧分类 ', '2026-01-01');
                CREATE TABLE records (id INTEGER PRIMARY KEY, date TEXT, item_name TEXT, quantity INTEGER, unit TEXT, department TEXT, person TEXT, remark TEXT, created_at TEXT);
                INSERT INTO records VALUES (1, '2026-01-01', '笔', 1, '支', '行政', '张三', '历史备注', '2026-01-01');
            """)
        application.app.config["DATABASE"] = str(legacy_path)
        application.init_db()
        application.init_db()
        items = {i["name"]: i for i in self.client.get("/api/items").get_json()}
        self.assertEqual(items["笔"]["category"], "办公用品")
        self.assertEqual(items["资料"]["category"], "旧分类")
        record = self.client.get("/api/records").get_json()[0]
        self.assertEqual(record["item_category"], "办公用品")
        self.assertEqual(record["remark"], "历史备注")
        self.assertNotIn("", [c["name"] for c in self.client.get("/api/categories?scope=records").get_json()])


if __name__ == "__main__":
    unittest.main()
