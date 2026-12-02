# -*- coding: utf-8 -*-
"""管理员账号与初始化数据测试：全新安装只保留管理员账号。"""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import app as application
from tests import support


class AdminAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = application.app.config["DATABASE"]
        self.path = Path(self.temp.name) / "admin.sqlite"
        application.app.config.update(DATABASE=str(self.path), TESTING=True)
        application.init_db()
        self.client = application.app.test_client()

    def tearDown(self):
        application.app.config["DATABASE"] = self.original
        self.temp.cleanup()

    def test_fresh_install_only_contains_admin_account(self):
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT username FROM admins").fetchone()[0], "admin")
            for table in ("items", "departments", "categories", "records", "return_records"):
                self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)

    def test_default_admin_can_login_and_change_password(self):
        response = self.client.post("/api/login", json={"username": "admin", "password": "admin123"})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.client.get("/api/account").get_json()["username"], "admin")
        response = self.client.post("/api/account/password", json={"old_password": "admin123", "new_password": "newpass123"})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.client.post("/api/logout")
        self.assertEqual(self.client.post("/api/login", json={"username": "admin", "password": "admin123"}).status_code, 401)
        self.assertEqual(self.client.post("/api/login", json={"username": "admin", "password": "newpass123"}).status_code, 200)

    def test_login_failures_are_rejected(self):
        self.assertEqual(self.client.post("/api/login", json={"username": "admin", "password": "错误密码"}).status_code, 401)
        self.assertEqual(self.client.post("/api/login", json={"username": "不存在", "password": "admin123"}).status_code, 401)
        self.assertEqual(self.client.post("/api/login", json={"username": "", "password": ""}).status_code, 400)

    def test_admin_pages_require_login(self):
        for path in ("/", "/records_manage"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertIn("/login", response.headers["Location"], path)
        self.assertEqual(self.client.get("/login").status_code, 200)

    def test_admin_apis_require_login(self):
        guarded = [
            ("get", "/api/records"),
            ("get", "/api/stats"),
            ("get", "/api/export"),
            ("get", "/api/return-records"),
            ("get", "/api/return-export"),
            ("post", "/api/items"),
            ("patch", "/api/items?id=1"),
            ("delete", "/api/items?id=1"),
            ("post", "/api/categories"),
            ("patch", "/api/categories?id=1"),
            ("delete", "/api/categories?id=1"),
            ("post", "/api/departments"),
            ("patch", "/api/departments?id=1"),
            ("delete", "/api/departments?id=1"),
            ("patch", "/api/items/batch-category"),
        ]
        for method, path in guarded:
            response = getattr(self.client, method)(path)
            self.assertEqual(response.status_code, 401, f"{method} {path}")
            self.assertEqual(response.get_json()["error"], "请先登录")

    def test_employee_pages_and_submission_stay_public(self):
        self.assertEqual(self.client.get("/apply").status_code, 200)
        self.assertEqual(self.client.get("/api/items").status_code, 200)
        self.assertEqual(self.client.get("/api/categories").status_code, 200)
        self.assertEqual(self.client.get("/api/departments").status_code, 200)
        response = self.client.post("/api/records", json={
            "date": "2026-12-02", "item_name": "签字笔", "quantity": 1, "person": "员工",
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        # 手工物品按需创建“办公用品”分类，不预置任何其他数据。
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT name FROM categories").fetchall(), [("办公用品",)])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], 0)

    def test_login_required_after_logout(self):
        support.login(self.client)
        self.assertEqual(self.client.get("/api/records").status_code, 200)
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/records").status_code, 401)
        self.assertEqual(self.client.get("/").status_code, 302)


if __name__ == "__main__":
    unittest.main()
