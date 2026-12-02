# -*- coding: utf-8 -*-
"""测试公共辅助：管理员登录与基础数据准备。

初始化不再预置物品、部门和分类数据，测试需要自行准备数据；
管理端接口需要登录，测试统一通过 support.login() 建立管理员会话。
"""
from contextlib import closing

from werkzeug.security import generate_password_hash

import app as application

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin123"


def ensure_admin(username=ADMIN_USERNAME, password=ADMIN_PASSWORD):
    """确保数据库中存在指定账号的管理员，并重置为已知密码。"""
    with closing(application.get_db()) as conn, conn:
        row = conn.execute("SELECT id FROM admins ORDER BY id LIMIT 1").fetchone()
        if row:
            conn.execute(
                "UPDATE admins SET username = ?, password_hash = ?, updated_at = ? WHERE id = ?",
                (username, generate_password_hash(password), application.now_str(), row["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO admins (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, generate_password_hash(password), application.now_str()),
            )


def login(client, username=ADMIN_USERNAME, password=ADMIN_PASSWORD):
    """以管理员身份登录测试客户端。"""
    ensure_admin(username, password)
    response = client.post("/api/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.get_json()
    return response


DEFAULT_CATEGORY_NAMES = ["办公用品", "伴手礼", "宣传册"]

DEFAULT_ITEM_NAMES = [
    "中性笔（黑色）", "中性笔（红色）", "铅笔", "橡皮",
    "A4打印纸", "笔记本", "便利贴", "文件夹",
    "订书机", "订书钉", "回形针", "长尾夹",
    "剪刀", "胶水", "胶带", "计算器",
]


def seed_categories(client):
    """按历史默认分类建立测试数据：初始化已不再预置任何分类。"""
    return {name: create_category(client, name) for name in DEFAULT_CATEGORY_NAMES}


def seed_items(client, category_id, names=None):
    """按历史默认物品建立测试数据。"""
    for name in names or DEFAULT_ITEM_NAMES:
        response = client.post("/api/items", json={"name": name, "category_id": category_id})
        assert response.status_code == 200, response.get_json()


def browser_login(page, base, username=ADMIN_USERNAME, password=ADMIN_PASSWORD):
    """在浏览器中登录管理后台；已有会话时直接进入后台。"""
    root = base.rstrip("/")
    page.goto(root + "/login")
    if page.locator("#username").count():
        page.fill("#username", username)
        page.fill("#password", password)
        page.click("#loginButton")
    page.wait_for_url(root + "/")


def create_category(client, name, **extra):
    """创建分类并返回分类 ID。"""
    response = client.post("/api/categories", json={"name": name, **extra})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["id"]
