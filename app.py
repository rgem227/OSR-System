# -*- coding: utf-8 -*-
"""
办公用品领用系统 - Flask + SQLite 版
"""
import csv
import io
import os
import sqlite3
import uuid
from datetime import date, datetime

from flask import Flask, abort, jsonify, render_template, request, send_file

app = Flask(__name__)
BASE_DIR = os.path.dirname(__file__)
app.config["DATABASE"] = os.path.join(BASE_DIR, "data", "database.sqlite")
app.config["EXPORTS"] = os.path.join(BASE_DIR, "exports")

os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)
os.makedirs(app.config["EXPORTS"], exist_ok=True)

DEFAULT_ITEMS = [
    "中性笔（黑色）", "中性笔（红色）", "铅笔", "橡皮",
    "A4打印纸", "笔记本", "便利贴", "文件夹",
    "订书机", "订书钉", "回形针", "长尾夹",
    "剪刀", "胶水", "胶带", "计算器",
]

DEFAULT_DEPARTMENTS = [
    "市场营销中心", "城市运营事业部", "智慧基建事业部", "运维事业部",
    "泛政务行业部", "呼叫中心业务部", "融媒体运营业务部", "城市更新业务部",
    "大交通业务部", "智慧医疗业务部", "政法安全产品部", "数据运营创新部",
    "视觉创新部", "智慧能源创新部", "综合项目一部", "综合项目四部",
    "共享交付部", "产品研发部", "研究院(如如栈)",
]


def get_db():
    conn = sqlite3.connect(app.config["DATABASE"], timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def dict_from_row(row):
    return dict(zip(row.keys(), row))


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return date.today().isoformat()


def parse_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_bool(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return int(value) != 0
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def ensure_column(conn, table, column_sql):
    column_name = column_sql.split()[0]
    cur = conn.execute(f"PRAGMA table_info({table})")
    columns = {row["name"] for row in cur.fetchall()}
    if column_name not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column_sql}")


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            item_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit TEXT,
            department TEXT,
            person TEXT NOT NULL,
            remark TEXT,
            item_id INTEGER,
            item_category TEXT,
            stock_enabled INTEGER NOT NULL DEFAULT 0,
            return_required INTEGER NOT NULL DEFAULT 0,
            return_status TEXT NOT NULL DEFAULT 'none',
            return_token TEXT,
            return_result TEXT,
            returned_at DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            code TEXT,
            category TEXT,
            stock_enabled INTEGER NOT NULL DEFAULT 0,
            stock_qty INTEGER NOT NULL DEFAULT 0,
            warn_qty INTEGER NOT NULL DEFAULT 0,
            needs_return INTEGER NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS return_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_id INTEGER NOT NULL UNIQUE,
            item_id INTEGER,
            item_name TEXT NOT NULL,
            item_category TEXT,
            quantity INTEGER NOT NULL,
            unit TEXT,
            department TEXT,
            person TEXT NOT NULL,
            issue_date TEXT NOT NULL,
            return_date TEXT NOT NULL,
            result TEXT NOT NULL,
            remark TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME
        )
        """
    )

    ensure_column(conn, "items", "stock_enabled INTEGER NOT NULL DEFAULT 0")
    ensure_column(conn, "items", "stock_qty INTEGER NOT NULL DEFAULT 0")
    ensure_column(conn, "items", "warn_qty INTEGER NOT NULL DEFAULT 0")
    ensure_column(conn, "items", "needs_return INTEGER NOT NULL DEFAULT 0")
    ensure_column(conn, "items", "updated_at DATETIME")

    ensure_column(conn, "records", "item_id INTEGER")
    ensure_column(conn, "records", "item_category TEXT")
    ensure_column(conn, "records", "stock_enabled INTEGER NOT NULL DEFAULT 0")
    ensure_column(conn, "records", "return_required INTEGER NOT NULL DEFAULT 0")
    ensure_column(conn, "records", "return_status TEXT NOT NULL DEFAULT 'none'")
    ensure_column(conn, "records", "return_token TEXT")
    ensure_column(conn, "records", "return_result TEXT")
    ensure_column(conn, "records", "returned_at DATETIME")
    ensure_column(conn, "records", "updated_at DATETIME")

    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_records_return_token ON records(return_token)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_records_item_id ON records(item_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_return_records_record_id ON return_records(record_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_return_records_result ON return_records(result)")

    cur.execute("SELECT COUNT(*) FROM items")
    if cur.fetchone()[0] == 0:
        for name in DEFAULT_ITEMS:
            cur.execute("INSERT OR IGNORE INTO items (name) VALUES (?)", (name,))

    cur.execute("SELECT COUNT(*) FROM departments")
    if cur.fetchone()[0] == 0:
        for name in DEFAULT_DEPARTMENTS:
            cur.execute("INSERT OR IGNORE INTO departments (name) VALUES (?)", (name,))

    cur.execute(
        """
        UPDATE records
        SET item_id = (
            SELECT id FROM items WHERE items.name = records.item_name LIMIT 1
        )
        WHERE item_id IS NULL
          AND item_name IS NOT NULL
          AND item_name <> ''
        """
    )
    cur.execute(
        """
        UPDATE records
        SET item_category = (
            SELECT category FROM items WHERE items.id = records.item_id LIMIT 1
        )
        WHERE item_category IS NULL AND item_id IS NOT NULL
        """
    )

    conn.commit()
    conn.close()


def item_to_dict(row):
    data = dict_from_row(row)
    data["category"] = data.get("category") or ""
    data["code"] = data.get("code") or ""
    data["stock_enabled"] = int(data.get("stock_enabled") or 0)
    data["stock_qty"] = int(data.get("stock_qty") or 0)
    data["warn_qty"] = int(data.get("warn_qty") or 0)
    data["needs_return"] = int(data.get("needs_return") or 0)
    return data


def record_to_dict(row):
    data = dict_from_row(row)
    data["unit"] = data.get("unit") or "个"
    data["department"] = data.get("department") or ""
    data["remark"] = data.get("remark") or ""
    data["item_category"] = data.get("item_category") or ""
    data["stock_enabled"] = int(data.get("stock_enabled") or 0)
    data["return_required"] = int(data.get("return_required") or 0)
    data["return_status"] = data.get("return_status") or "none"
    data["return_token"] = data.get("return_token") or ""
    data["return_result"] = data.get("return_result") or ""
    data["returned_at"] = data.get("returned_at") or ""
    data["updated_at"] = data.get("updated_at") or ""
    return data


def return_record_to_dict(row):
    data = dict_from_row(row)
    data["unit"] = data.get("unit") or "个"
    data["department"] = data.get("department") or ""
    data["remark"] = data.get("remark") or ""
    data["result"] = data.get("result") or ""
    data["result_label"] = "已归还" if data["result"] == "returned" else "丢失" if data["result"] == "lost" else data["result"]
    return data


def fetch_item_by_name(conn, name):
    cur = conn.execute("SELECT * FROM items WHERE name = ?", (name,))
    row = cur.fetchone()
    return item_to_dict(row) if row else None


def fetch_item_by_id(conn, item_id):
    cur = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,))
    row = cur.fetchone()
    return item_to_dict(row) if row else None


def fetch_record_by_id(conn, record_id):
    cur = conn.execute("SELECT * FROM records WHERE id = ?", (record_id,))
    row = cur.fetchone()
    return record_to_dict(row) if row else None


def fetch_record_by_token(conn, token):
    cur = conn.execute("SELECT * FROM records WHERE return_token = ?", (token,))
    row = cur.fetchone()
    return record_to_dict(row) if row else None


def json_error(message, code=400):
    return jsonify({"error": message}), code


@app.route("/")
def index():
    return render_template("admin.html")


@app.route("/apply")
def apply():
    return render_template("index.html")


@app.route("/records_manage")
def records_manage():
    return render_template("records_manage.html")


@app.route("/return/<token>")
def return_page(token):
    return render_template("return.html", token=token)


@app.route("/api/records", methods=["GET", "POST", "PATCH", "DELETE"])
def api_records():
    conn = get_db()
    cur = conn.cursor()

    if request.method == "GET":
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        item_name = request.args.get("item_name")
        department = request.args.get("department")
        person = request.args.get("person")

        sql = "SELECT * FROM records WHERE 1=1"
        params = []

        if start_date:
            sql += " AND date >= ?"
            params.append(start_date)
        if end_date:
            sql += " AND date <= ?"
            params.append(end_date)
        if item_name:
            sql += " AND item_name LIKE ?"
            params.append(f"%{item_name}%")
        if department:
            sql += " AND department LIKE ?"
            params.append(f"%{department}%")
        if person:
            sql += " AND person LIKE ?"
            params.append(f"%{person}%")

        sql += " ORDER BY date DESC, created_at DESC"
        cur.execute(sql, params)
        rows = [record_to_dict(row) for row in cur.fetchall()]
        conn.close()
        return jsonify(rows)

    if request.method == "POST":
        data = request.get_json() or {}
        record_date = (data.get("date") or "").strip()
        item_name = (data.get("item_name") or "").strip()
        quantity = parse_int(data.get("quantity"), 0)
        unit = (data.get("unit") or "个").strip() or "个"
        department = (data.get("department") or "").strip()
        person = (data.get("person") or "").strip()
        remark = (data.get("remark") or "").strip()

        if not all([record_date, item_name, quantity, person]):
            conn.close()
            return json_error("请填写必填项")
        if quantity <= 0:
            conn.close()
            return json_error("数量必须大于 0")

        try:
            conn.execute("BEGIN IMMEDIATE")
            item = fetch_item_by_name(conn, item_name)
            if item and item["stock_enabled"] and item["stock_qty"] < quantity:
                conn.rollback()
                conn.close()
                return json_error("库存不足，无法领用")

            item_id = item["id"] if item else None
            item_category = (item.get("category") or "") if item else ""
            stock_enabled = item["stock_enabled"] if item else 0
            return_required = 1 if item and item["needs_return"] else 0
            return_status = "pending" if return_required else "none"
            return_token = uuid.uuid4().hex if return_required else None
            now = now_str()

            cur.execute(
                """
                INSERT INTO records (
                    date, item_name, quantity, unit, department, person, remark,
                    item_id, item_category, stock_enabled, return_required,
                    return_status, return_token, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_date, item_name, quantity, unit, department, person, remark,
                    item_id, item_category, stock_enabled, return_required,
                    return_status, return_token, now, now,
                ),
            )
            new_id = cur.lastrowid

            if item and item["stock_enabled"]:
                cur.execute(
                    "UPDATE items SET stock_qty = stock_qty - ?, updated_at = ? WHERE id = ?",
                    (quantity, now, item["id"]),
                )

            conn.commit()
            conn.close()
            return jsonify(
                {
                    "id": new_id,
                    "message": "提交成功",
                    "return_status": return_status,
                    "return_token": return_token or "",
                    "return_url": f"/return/{return_token}" if return_token else "",
                }
            )
        except Exception as exc:
            conn.rollback()
            conn.close()
            return json_error(str(exc), 500)

    if request.method == "PATCH":
        record_id = request.args.get("id")
        data = request.get_json() or {}
        record_date = (data.get("date") or "").strip()
        item_name = (data.get("item_name") or "").strip()
        quantity = parse_int(data.get("quantity"), 0)
        unit = (data.get("unit") or "个").strip() or "个"
        department = (data.get("department") or "").strip()
        person = (data.get("person") or "").strip()
        remark = (data.get("remark") or "").strip()

        if not record_id or not all([record_date, item_name, quantity, person]):
            conn.close()
            return json_error("请填写必填项")
        if quantity <= 0:
            conn.close()
            return json_error("数量必须大于 0")

        try:
            conn.execute("BEGIN IMMEDIATE")
            old_record = fetch_record_by_id(conn, record_id)
            if not old_record:
                conn.rollback()
                conn.close()
                return json_error("记录不存在", 404)
            if old_record["return_status"] in {"returned", "lost"}:
                conn.rollback()
                conn.close()
                return json_error("已处理记录不允许直接修改")

            new_item = fetch_item_by_name(conn, item_name)
            if not new_item:
                conn.rollback()
                conn.close()
                return json_error("物品不存在")

            old_item = None
            if old_record.get("item_id"):
                old_item = fetch_item_by_id(conn, old_record["item_id"])
            if not old_item:
                old_item = fetch_item_by_name(conn, old_record["item_name"])

            if old_record["stock_enabled"] and not old_item:
                conn.rollback()
                conn.close()
                return json_error("原物品不存在，无法调整库存")

            if old_record["stock_enabled"] and old_item:
                cur.execute(
                    "UPDATE items SET stock_qty = stock_qty + ?, updated_at = ? WHERE id = ?",
                    (old_record["quantity"], now_str(), old_item["id"]),
                )

            if new_item["stock_enabled"] and new_item["stock_qty"] < quantity:
                conn.rollback()
                conn.close()
                return json_error("库存不足，无法保存")

            if new_item["stock_enabled"]:
                cur.execute(
                    "UPDATE items SET stock_qty = stock_qty - ?, updated_at = ? WHERE id = ?",
                    (quantity, now_str(), new_item["id"]),
                )

            return_required = 1 if new_item["needs_return"] else 0
            return_status = "pending" if return_required else "none"
            return_token = old_record.get("return_token") if return_required else None
            if return_required and not return_token:
                return_token = uuid.uuid4().hex

            cur.execute(
                """
                UPDATE records
                SET date = ?, item_name = ?, quantity = ?, unit = ?, department = ?, person = ?, remark = ?,
                    item_id = ?, item_category = ?, stock_enabled = ?, return_required = ?,
                    return_status = ?, return_token = ?, return_result = NULL,
                    returned_at = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    record_date, item_name, quantity, unit, department, person, remark,
                    new_item["id"], new_item.get("category") or "", new_item["stock_enabled"], return_required,
                    return_status, return_token, now_str(), record_id,
                ),
            )

            conn.commit()
            conn.close()
            return jsonify({"message": "修改成功"})
        except Exception as exc:
            conn.rollback()
            conn.close()
            return json_error(str(exc), 500)

    record_id = request.args.get("id")
    if not record_id:
        conn.close()
        return json_error("缺少记录ID")

    try:
        conn.execute("BEGIN IMMEDIATE")
        record = fetch_record_by_id(conn, record_id)
        if not record:
            conn.rollback()
            conn.close()
            return json_error("记录不存在", 404)
        if record["return_status"] in {"returned", "lost"}:
            conn.rollback()
            conn.close()
            return json_error("已处理记录不允许删除")

        if record["stock_enabled"]:
            item = None
            if record.get("item_id"):
                item = fetch_item_by_id(conn, record["item_id"])
            if not item:
                item = fetch_item_by_name(conn, record["item_name"])
            if not item:
                conn.rollback()
                conn.close()
                return json_error("原物品不存在，无法删除记录")
            cur.execute(
                "UPDATE items SET stock_qty = stock_qty + ?, updated_at = ? WHERE id = ?",
                (record["quantity"], now_str(), item["id"]),
            )

        cur.execute("DELETE FROM return_records WHERE record_id = ?", (record_id,))
        cur.execute("DELETE FROM records WHERE id = ?", (record_id,))
        conn.commit()
        conn.close()
        return jsonify({"message": "删除成功"})
    except Exception as exc:
        conn.rollback()
        conn.close()
        return json_error(str(exc), 500)


@app.route("/api/items", methods=["GET", "POST", "PATCH", "DELETE"])
def api_items():
    conn = get_db()
    cur = conn.cursor()

    if request.method == "GET":
        cur.execute(
            """
            SELECT *
            FROM items
            ORDER BY stock_enabled DESC, COALESCE(category, ''), name
            """
        )
        rows = [item_to_dict(row) for row in cur.fetchall()]
        conn.close()
        return jsonify(rows)

    if request.method == "POST":
        data = request.get_json() or {}
        name = (data.get("name") or "").strip()
        category = (data.get("category") or "").strip()
        stock_enabled = 1 if parse_bool(data.get("stock_enabled")) else 0
        stock_qty = max(parse_int(data.get("stock_qty"), 0), 0)
        warn_qty = max(parse_int(data.get("warn_qty"), 0), 0)
        needs_return = 1 if parse_bool(data.get("needs_return")) else 0

        if not name:
            conn.close()
            return json_error("物品名称不能为空")

        try:
            cur.execute(
                """
                INSERT INTO items (name, category, stock_enabled, stock_qty, warn_qty, needs_return, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name, category, stock_enabled, stock_qty, warn_qty, needs_return, now_str()),
            )
            new_id = cur.lastrowid
            conn.commit()
            conn.close()
            return jsonify({"id": new_id, "message": "添加成功"})
        except sqlite3.IntegrityError:
            conn.close()
            return json_error("该物品已存在")

    if request.method == "PATCH":
        item_id = request.args.get("id")
        data = request.get_json() or {}
        if not item_id:
            conn.close()
            return json_error("缺少物品ID")

        fields = []
        values = []
        if "name" in data:
            name = (data.get("name") or "").strip()
            if not name:
                conn.close()
                return json_error("物品名称不能为空")
            fields.append("name = ?")
            values.append(name)
        if "category" in data:
            fields.append("category = ?")
            values.append((data.get("category") or "").strip())
        if "stock_enabled" in data:
            fields.append("stock_enabled = ?")
            values.append(1 if parse_bool(data.get("stock_enabled")) else 0)
        if "stock_qty" in data:
            fields.append("stock_qty = ?")
            values.append(max(parse_int(data.get("stock_qty"), 0), 0))
        if "warn_qty" in data:
            fields.append("warn_qty = ?")
            values.append(max(parse_int(data.get("warn_qty"), 0), 0))
        if "needs_return" in data:
            fields.append("needs_return = ?")
            values.append(1 if parse_bool(data.get("needs_return")) else 0)

        if not fields:
            conn.close()
            return json_error("没有可修改的字段")

        fields.append("updated_at = ?")
        values.append(now_str())
        values.append(item_id)

        try:
            cur.execute(f"UPDATE items SET {', '.join(fields)} WHERE id = ?", values)
            conn.commit()
            conn.close()
            return jsonify({"message": "修改成功"})
        except sqlite3.IntegrityError:
            conn.close()
            return json_error("该物品已存在")

    item_id = request.args.get("id")
    if not item_id:
        conn.close()
        return json_error("缺少物品ID")

    cur.execute("SELECT stock_enabled, stock_qty FROM items WHERE id = ?", (item_id,))
    item = cur.fetchone()
    if not item:
        conn.close()
        return json_error("物品不存在", 404)

    if int(item["stock_enabled"] or 0) and int(item["stock_qty"] or 0) > 0:
        conn.close()
        return json_error("库存未清空，不能删除")

    cur.execute(
        "SELECT COUNT(*) FROM records WHERE item_id = ? AND return_status = 'pending'",
        (item_id,),
    )
    if cur.fetchone()[0]:
        conn.close()
        return json_error("存在待归还记录，不能删除")

    cur.execute("DELETE FROM items WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "删除成功"})


@app.route("/api/departments", methods=["GET", "POST", "PATCH", "DELETE"])
def api_departments():
    conn = get_db()
    cur = conn.cursor()

    if request.method == "GET":
        cur.execute("SELECT * FROM departments ORDER BY name")
        rows = [dict_from_row(row) for row in cur.fetchall()]
        conn.close()
        return jsonify(rows)

    if request.method == "POST":
        data = request.get_json() or {}
        name = (data.get("name") or "").strip()
        if not name:
            conn.close()
            return json_error("部门名称不能为空")
        try:
            cur.execute("INSERT INTO departments (name) VALUES (?)", (name,))
            new_id = cur.lastrowid
            conn.commit()
            conn.close()
            return jsonify({"id": new_id, "message": "添加成功"})
        except sqlite3.IntegrityError:
            conn.close()
            return json_error("该部门已存在")

    if request.method == "PATCH":
        dept_id = request.args.get("id")
        data = request.get_json() or {}
        name = (data.get("name") or "").strip()
        if not dept_id or not name:
            conn.close()
            return json_error("部门名称不能为空")
        try:
            cur.execute("UPDATE departments SET name = ? WHERE id = ?", (name, dept_id))
            conn.commit()
            conn.close()
            return jsonify({"message": "修改成功"})
        except sqlite3.IntegrityError:
            conn.close()
            return json_error("该部门已存在")

    dept_id = request.args.get("id")
    if not dept_id:
        conn.close()
        return json_error("缺少部门ID")
    cur.execute("DELETE FROM departments WHERE id = ?", (dept_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "删除成功"})


@app.route("/api/return-records", methods=["GET", "PATCH"])
def api_return_records():
    conn = get_db()
    cur = conn.cursor()

    if request.method == "GET":
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        item_name = request.args.get("item_name")
        department = request.args.get("department")
        person = request.args.get("person")

        sql = "SELECT * FROM return_records WHERE 1=1"
        params = []
        if start_date:
            sql += " AND issue_date >= ?"
            params.append(start_date)
        if end_date:
            sql += " AND issue_date <= ?"
            params.append(end_date)
        if item_name:
            sql += " AND item_name LIKE ?"
            params.append(f"%{item_name}%")
        if department:
            sql += " AND department LIKE ?"
            params.append(f"%{department}%")
        if person:
            sql += " AND person LIKE ?"
            params.append(f"%{person}%")
        sql += " ORDER BY issue_date DESC, created_at DESC"
        cur.execute(
            sql,
            params,
        )
        rows = [return_record_to_dict(row) for row in cur.fetchall()]
        conn.close()
        return jsonify(rows)

    return_id = request.args.get("id")
    data = request.get_json() or {}
    remark = (data.get("remark") or "").strip()
    if not return_id:
        conn.close()
        return json_error("缺少记录ID")
    cur.execute(
        "UPDATE return_records SET remark = ?, updated_at = ? WHERE id = ?",
        (remark, now_str(), return_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "修改成功"})


@app.route("/api/return-export")
def api_return_export():
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    item_name = request.args.get("item_name")
    department = request.args.get("department")
    person = request.args.get("person")

    conn = get_db()
    cur = conn.cursor()

    sql = "SELECT * FROM return_records WHERE 1=1"
    params = []
    if start_date:
        sql += " AND issue_date >= ?"
        params.append(start_date)
    if end_date:
        sql += " AND issue_date <= ?"
        params.append(end_date)
    if item_name:
        sql += " AND item_name LIKE ?"
        params.append(f"%{item_name}%")
    if department:
        sql += " AND department LIKE ?"
        params.append(f"%{department}%")
    if person:
        sql += " AND person LIKE ?"
        params.append(f"%{person}%")
    sql += " ORDER BY issue_date DESC, created_at DESC"
    cur.execute(sql, params)
    rows = cur.fetchall()
    conn.close()

    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["结果", "领用日期", "品名", "数量", "单位", "部门", "领用人", "归还日期", "备注", "登记时间"])
    for row in rows:
        data = return_record_to_dict(row)
        writer.writerow(
            [
                data["result_label"],
                data["issue_date"],
                data["item_name"],
                data["quantity"],
                data["unit"] or "个",
                data["department"] or "",
                data["person"],
                data["return_date"],
                data["remark"] or "",
                data["created_at"],
            ]
        )

    filename = f"归还记录_{datetime.now().strftime('%Y%m%d')}.csv"
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/api/returns/<token>", methods=["GET", "POST"])
def api_returns(token):
    conn = get_db()
    cur = conn.cursor()
    record = fetch_record_by_token(conn, token)
    if not record:
        conn.close()
        return json_error("二维码已失效或记录不存在", 404)
    if not record["return_required"]:
        conn.close()
        return json_error("该记录不需要归还", 400)

    if request.method == "GET":
        conn.close()
        return jsonify(record)

    data = request.get_json() or {}
    action = (data.get("action") or "").strip()
    remark = (data.get("remark") or "").strip()
    if action not in {"returned", "lost"}:
        conn.close()
        return json_error("处理类型不正确")
    if action == "lost" and not remark:
        conn.close()
        return json_error("丢失时必须填写备注")
    if record["return_status"] != "pending":
        conn.close()
        return json_error("该记录已处理", 409)

    try:
        conn.execute("BEGIN IMMEDIATE")
        latest = fetch_record_by_token(conn, token)
        if not latest:
            conn.rollback()
            conn.close()
            return json_error("二维码已失效或记录不存在", 404)
        if latest["return_status"] != "pending":
            conn.rollback()
            conn.close()
            return json_error("该记录已处理", 409)

        item = None
        if latest.get("item_id"):
            item = fetch_item_by_id(conn, latest["item_id"])
        if not item:
            item = fetch_item_by_name(conn, latest["item_name"])

        if action == "returned" and latest["stock_enabled"]:
            if not item:
                conn.rollback()
                conn.close()
                return json_error("关联物品不存在，无法恢复库存")
            cur.execute(
                "UPDATE items SET stock_qty = stock_qty + ?, updated_at = ? WHERE id = ?",
                (latest["quantity"], now_str(), item["id"]),
            )

        result_remark = remark if action == "lost" else remark
        cur.execute(
            """
            INSERT INTO return_records (
                record_id, item_id, item_name, item_category, quantity, unit, department,
                person, issue_date, return_date, result, remark, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                latest["id"], latest.get("item_id"), latest["item_name"], latest.get("item_category") or "",
                latest["quantity"], latest.get("unit") or "个", latest.get("department") or "",
                latest["person"], latest["date"], today_str(), action, result_remark, now_str(), now_str(),
            ),
        )
        cur.execute(
            """
            UPDATE records
            SET return_status = ?, return_result = ?, returned_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (action, action, now_str(), now_str(), latest["id"]),
        )

        conn.commit()
        conn.close()
        return jsonify({"message": "处理成功", "result": action})
    except Exception as exc:
        conn.rollback()
        conn.close()
        return json_error(str(exc), 500)


@app.route("/api/stats")
def api_stats():
    scope = request.args.get("scope", "records")
    conn = get_db()
    cur = conn.cursor()

    if scope == "inventory":
        cur.execute("SELECT COUNT(*) FROM items WHERE stock_enabled = 1")
        managed_items = cur.fetchone()[0]
        cur.execute("SELECT COALESCE(SUM(stock_qty), 0) FROM items WHERE stock_enabled = 1")
        total_stock = cur.fetchone()[0]
        cur.execute(
            """
            SELECT COUNT(*)
            FROM items
            WHERE stock_enabled = 1
              AND warn_qty > 0
              AND stock_qty < warn_qty
            """
        )
        low_stock = cur.fetchone()[0]
        cur.execute(
            """
            SELECT name
            FROM items
            WHERE stock_enabled = 1
              AND warn_qty > 0
              AND stock_qty < warn_qty
            ORDER BY name
            """
        )
        low_stock_items = [row["name"] for row in cur.fetchall()]
        conn.close()
        return jsonify(
            {
                "scope": scope,
                "cards": [
                    {"label": "库存管理物品", "value": managed_items},
                    {"label": "总库存", "value": total_stock},
                    {
                        "label": "预警物品",
                        "value": low_stock_items,
                        "type": "item-list",
                    },
                    {
                        "label": "预警提示",
                        "value": "正常" if low_stock == 0 else f"{low_stock}项需补货",
                        "tone": "success" if low_stock == 0 else "danger",
                    },
                ],
            }
        )

    if scope == "returns":
        cur.execute("SELECT COUNT(*) FROM return_records")
        total = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM return_records WHERE result = 'returned'")
        returned = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM return_records WHERE result = 'lost'")
        lost = cur.fetchone()[0]
        conn.close()
        return jsonify(
            {
                "scope": scope,
                "cards": [
                    {"label": "归还总数", "value": total},
                    {"label": "已归还", "value": returned},
                    {"label": "丢失数", "value": lost},
                ],
            }
        )

    cur.execute("SELECT COUNT(*) FROM records")
    total = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM records WHERE date = ?", (today_str(),))
    today_count = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM records WHERE date LIKE ?", (f"{today_str()[:7]}%",))
    month_count = cur.fetchone()[0]
    conn.close()
    return jsonify(
        {
            "scope": scope,
            "cards": [
                {"label": "总记录数", "value": total},
                {"label": "今日提交", "value": today_count},
                {"label": "本月提交", "value": month_count},
            ],
        }
    )


@app.route("/api/export")
def api_export():
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    department = request.args.get("department")

    conn = get_db()
    cur = conn.cursor()

    sql = "SELECT * FROM records WHERE 1=1"
    params = []
    if start_date:
        sql += " AND date >= ?"
        params.append(start_date)
    if end_date:
        sql += " AND date <= ?"
        params.append(end_date)
    if department:
        sql += " AND department LIKE ?"
        params.append(f"%{department}%")
    sql += " ORDER BY date DESC, created_at DESC"
    cur.execute(sql, params)
    rows = cur.fetchall()
    conn.close()

    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["领用日期", "品名", "数量", "单位", "部门", "领用人", "备注", "归还状态", "登记时间"])
    for row in rows:
        data = record_to_dict(row)
        writer.writerow(
            [
                data["date"],
                data["item_name"],
                data["quantity"],
                data["unit"] or "个",
                data["department"] or "",
                data["person"],
                data["remark"] or "",
                data["return_status"],
                data["created_at"],
            ]
        )

    filename = f"领用记录_{datetime.now().strftime('%Y%m%d')}.csv"
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name=filename,
    )


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)
