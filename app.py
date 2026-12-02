# -*- coding: utf-8 -*-
"""
办公用品领用系统 - Flask + SQLite 版
"""
import csv
import io
import os
import sqlite3
import uuid
from contextlib import closing
from datetime import date, datetime, timedelta
from functools import wraps

from flask import (
    Flask,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
BASE_DIR = os.path.dirname(__file__)


def load_secret_key():
    """Keep the session key stable across restarts; the file lives in the ignored data/ directory."""
    env_key = os.environ.get("SECRET_KEY")
    if env_key:
        return env_key
    key_file = os.path.join(BASE_DIR, "data", "secret_key")
    try:
        with open(key_file, "r", encoding="utf-8") as handle:
            key = handle.read().strip()
        if key:
            return key
    except OSError:
        pass
    key = uuid.uuid4().hex + uuid.uuid4().hex
    try:
        os.makedirs(os.path.dirname(key_file), exist_ok=True)
        with open(key_file, "w", encoding="utf-8") as handle:
            handle.write(key)
    except OSError:
        pass
    return key


app.config["DATABASE"] = os.path.join(BASE_DIR, "data", "database.sqlite")
app.config["EXPORTS"] = os.path.join(BASE_DIR, "exports")
app.config["SECRET_KEY"] = load_secret_key()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)

os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)
os.makedirs(app.config["EXPORTS"], exist_ok=True)

# 初始化不再预置任何物品、部门或分类数据，安装后由管理员自行维护。
# 运行时缺省分类仍沿用“办公用品”，仅在业务确实需要时按需创建。
DEFAULT_CATEGORY_NAME = "办公用品"
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"

PROJECT_FIELDS = (
    ("project_code", "项目编码", 100),
    ("project_name", "项目名称", 200),
    ("project_manager", "项目经理", 100),
)

ITEM_SELECT = """
    SELECT i.*, COALESCE(c.project_info_required, 0) AS project_info_required
    FROM items i LEFT JOIN categories c ON c.id = i.category_id
"""

RETURN_SELECT = """
    SELECT rr.*, r.project_code, r.project_name, r.project_manager
    FROM return_records rr LEFT JOIN records r ON r.id = rr.record_id
"""

def get_db():
    conn = sqlite3.connect(app.config["DATABASE"], timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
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
    conn.execute("BEGIN IMMEDIATE")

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

    # 初始化只保留管理员账号，不预置任何物品、部门或分类数据。
    cur.execute("""
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME
        )
    """)
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_admins_username ON admins(username)")
    cur.execute("CREATE TABLE IF NOT EXISTS app_migrations (name TEXT PRIMARY KEY)")
    cur.execute("INSERT OR IGNORE INTO app_migrations (name) VALUES ('admin_account_v1')")
    if not cur.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
        admin_username = (os.environ.get("ADMIN_USERNAME") or DEFAULT_ADMIN_USERNAME).strip() or DEFAULT_ADMIN_USERNAME
        admin_password = os.environ.get("ADMIN_PASSWORD") or DEFAULT_ADMIN_PASSWORD
        cur.execute(
            "INSERT INTO admins (username, password_hash, created_at) VALUES (?, ?, ?)",
            (admin_username, generate_password_hash(admin_password), now_str()),
        )
        if not app.config.get("TESTING"):
            print(f"[初始化] 已创建管理员账号：{admin_username}（初始密码：{admin_password}），请登录后立即修改密码。")

    # Link legacy records once. Later-created items must not silently adopt manual records.
    cur.execute("CREATE TABLE IF NOT EXISTS app_migrations (name TEXT PRIMARY KEY)")
    if not cur.execute("SELECT 1 FROM app_migrations WHERE name = 'default_office_category_v1'").fetchone():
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
    # Initialize legacy categories before applying the current record synchronization rule.
    cur.execute("CREATE TABLE IF NOT EXISTS app_migrations (name TEXT PRIMARY KEY)")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    ensure_column(conn, "items", "category_id INTEGER REFERENCES categories(id)")
    if not cur.execute("SELECT 1 FROM app_migrations WHERE name = 'item_categories_v1'").fetchone():
        for row in cur.execute("SELECT DISTINCT TRIM(category) AS name FROM items WHERE TRIM(COALESCE(category, '')) <> ''").fetchall():
            cur.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (row["name"],))
        cur.execute("""
            UPDATE items SET category = COALESCE(NULLIF(TRIM(category), ''), ?)
        """, (DEFAULT_CATEGORY_NAME,))
        cur.execute("UPDATE items SET category_id = (SELECT id FROM categories WHERE name = items.category)")
        cur.execute("INSERT INTO app_migrations (name) VALUES ('item_categories_v1')")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_items_category_id ON items(category_id)")

    ensure_column(conn, "categories", "project_info_required INTEGER NOT NULL DEFAULT 0")
    for field, _label, _limit in PROJECT_FIELDS:
        ensure_column(conn, "records", f"{field} TEXT NOT NULL DEFAULT ''")
    ensure_column(conn, "records", "project_info_required INTEGER NOT NULL DEFAULT 0")
    cur.execute("INSERT OR IGNORE INTO app_migrations (name) VALUES ('item_project_info_v1')")

    if not cur.execute("SELECT 1 FROM app_migrations WHERE name = 'default_office_category_v1'").fetchone():
        # 仅在存在历史业务数据时补齐默认分类与历史空分类；全新安装不预置任何分类。
        legacy_rows = cur.execute(
            "SELECT (SELECT COUNT(*) FROM items) + (SELECT COUNT(*) FROM records) + (SELECT COUNT(*) FROM return_records)"
        ).fetchone()[0]
        if legacy_rows:
            cur.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (DEFAULT_CATEGORY_NAME,))
            cur.execute("""
                INSERT OR IGNORE INTO categories (name)
                SELECT DISTINCT TRIM(i.category) FROM items i
                WHERE TRIM(COALESCE(i.category, '')) <> ''
                  AND NOT EXISTS (SELECT 1 FROM categories c WHERE c.id = i.category_id)
            """)
            cur.execute("""
                UPDATE items
                SET category = COALESCE(
                    (SELECT c.name FROM categories c WHERE c.id = items.category_id),
                    NULLIF(TRIM(category), ''), ?
                )
                WHERE NOT EXISTS (
                    SELECT 1 FROM categories c WHERE c.id = items.category_id AND c.name = items.category
                )
            """, (DEFAULT_CATEGORY_NAME,))
            cur.execute("""
                UPDATE items SET category_id = (SELECT id FROM categories WHERE name = items.category)
                WHERE NOT EXISTS (
                    SELECT 1 FROM categories c WHERE c.id = items.category_id AND c.name = items.category
                )
            """)
            cur.execute("UPDATE records SET item_category = ? WHERE TRIM(COALESCE(item_category, '')) = ''", (DEFAULT_CATEGORY_NAME,))
            cur.execute("UPDATE return_records SET item_category = ? WHERE TRIM(COALESCE(item_category, '')) = ''", (DEFAULT_CATEGORY_NAME,))
        cur.execute("INSERT INTO app_migrations (name) VALUES ('default_office_category_v1')")

    if not cur.execute("SELECT 1 FROM app_migrations WHERE name = 'sync_record_categories_v1'").fetchone():
        cur.execute("""
            UPDATE records
            SET item_category = (
                SELECT c.name FROM items i JOIN categories c ON c.id = i.category_id
                WHERE i.id = records.item_id
            )
            WHERE EXISTS (
                SELECT 1 FROM items i JOIN categories c ON c.id = i.category_id
                WHERE i.id = records.item_id AND records.item_category IS NOT c.name
            )
        """)
        cur.execute("""
            UPDATE return_records
            SET item_category = (
                SELECT r.item_category FROM records r WHERE r.id = return_records.record_id
            )
            WHERE EXISTS (
                SELECT 1 FROM records r JOIN items i ON i.id = r.item_id
                JOIN categories c ON c.id = i.category_id
                WHERE r.id = return_records.record_id AND return_records.item_category IS NOT r.item_category
            )
        """)
        cur.execute("INSERT INTO app_migrations (name) VALUES ('sync_record_categories_v1')")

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
    data["project_info_required"] = int(data.get("project_info_required") or 0)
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
    data["project_info_required"] = int(data.get("project_info_required") or 0)
    for field, _label, _limit in PROJECT_FIELDS:
        data[field] = data.get(field) or ""
    return data


def return_record_to_dict(row):
    data = dict_from_row(row)
    data["unit"] = data.get("unit") or "个"
    data["department"] = data.get("department") or ""
    data["remark"] = data.get("remark") or ""
    data["item_category"] = data.get("item_category") or ""
    data["result"] = data.get("result") or ""
    data["result_label"] = "已归还" if data["result"] == "returned" else "丢失" if data["result"] == "lost" else data["result"]
    for field, _label, _limit in PROJECT_FIELDS:
        data[field] = data.get(field) or ""
    return data


def fetch_item_by_name(conn, name):
    cur = conn.execute(ITEM_SELECT + " WHERE i.name = ?", (name,))
    row = cur.fetchone()
    return item_to_dict(row) if row else None


def fetch_item_by_id(conn, item_id):
    cur = conn.execute(ITEM_SELECT + " WHERE i.id = ?", (item_id,))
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


def json_error(message, code=400, **extra):
    return jsonify({"error": message, **extra}), code


def current_admin():
    """Return the administrator bound to the current session, or None."""
    admin_id = session.get("admin_id")
    if not admin_id:
        return None
    with closing(get_db()) as conn:
        row = conn.execute("SELECT id, username FROM admins WHERE id = ?", (admin_id,)).fetchone()
    return dict_from_row(row) if row else None


def require_admin():
    """Return an error response when the current session is not an administrator."""
    if current_admin():
        return None
    return json_error("请先登录", 401)


def login_required(view):
    """Protect admin pages and APIs; session cookies are enough for this internal tool."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        guard = require_admin()
        if guard is not None:
            if request.path.startswith("/api/"):
                return guard
            target = request.full_path if request.query_string else request.path
            return redirect(url_for("login", next=target))
        return view(*args, **kwargs)
    return wrapper


def project_values(data, required, previous=None):
    values = []
    for field, label, limit in PROJECT_FIELDS:
        value = data.get(field, (previous or {}).get(field, "")) or ""
        if not isinstance(value, str):
            raise ValueError(f"{label}必须为文本")
        value = value.strip()
        if required and not value:
            raise ValueError(f"请填写{label}")
        if len(value) > limit:
            raise ValueError(f"{label}不能超过 {limit} 个字符")
        values.append(value)
    return values


def resolve_category(conn, data, default=False):
    if "category_id" in data and data["category_id"] not in (None, ""):
        return conn.execute("SELECT * FROM categories WHERE id = ?", (parse_int(data["category_id"], -1),)).fetchone()
    if str(data.get("category") or "").strip():
        return conn.execute("SELECT * FROM categories WHERE name = ?", (str(data["category"] or "").strip(),)).fetchone()
    if default:
        conn.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (DEFAULT_CATEGORY_NAME,))
        return conn.execute("SELECT * FROM categories WHERE name = ?", (DEFAULT_CATEGORY_NAME,)).fetchone()
    return None


def sync_record_categories(conn, item_ids):
    """Run inside the caller's transaction; preserve every field except classification."""
    ids = list(set(item_ids))
    for offset in range(0, len(ids), 500):
        batch = ids[offset:offset + 500]
        marks = ','.join('?' for _ in batch)
        conn.execute(f"""
            UPDATE records SET item_category = (
                SELECT c.name FROM items i JOIN categories c ON c.id = i.category_id
                WHERE i.id = records.item_id
            )
            WHERE item_id IN ({marks}) AND EXISTS (
                SELECT 1 FROM items i JOIN categories c ON c.id = i.category_id
                WHERE i.id = records.item_id AND records.item_category IS NOT c.name
            )
        """, batch)
        conn.execute(f"""
            UPDATE return_records SET item_category = (
                SELECT r.item_category FROM records r WHERE r.id = return_records.record_id
            )
            WHERE record_id IN (SELECT id FROM records WHERE item_id IN ({marks}))
              AND item_category IS NOT (
                SELECT r.item_category FROM records r WHERE r.id = return_records.record_id
              )
        """, batch)


def record_filters(date_column):
    """Share filters between the record lists and their CSV exports."""
    clauses, params = [], []
    for key, operator, column in [
        ("start_date", ">=", date_column), ("end_date", "<=", date_column),
        ("item_name", "LIKE", "item_name"), ("department", "LIKE", "department"),
        ("person", "LIKE", "person"), ("category", "=", "item_category"),
        ("project_code", "LIKE", "project_code"), ("project_name", "LIKE", "project_name"),
    ]:
        value = request.args.get(key)
        if value:
            clauses.append(f" AND {column} {operator} ?")
            params.append(f"%{value}%" if operator == "LIKE" else value)
    if request.args.get("category_empty") == "1":
        clauses.append(" AND COALESCE(item_category, '') = ''")
    project_keyword = (request.args.get("project_keyword") or "").strip()
    if project_keyword:
        clauses.append(" AND (project_code LIKE ? OR project_name LIKE ? OR project_manager LIKE ?)")
        params.extend([f"%{project_keyword}%"] * 3)
    return "".join(clauses), params


@app.route("/api/categories", methods=["GET", "POST", "PATCH", "DELETE"])
def api_categories():
    if request.method != "GET":
        guard = require_admin()
        if guard is not None:
            return guard
    with closing(get_db()) as conn, conn:
        try:
            if request.method == "GET":
                rows = [dict(row) for row in conn.execute("""
                    SELECT c.id, c.name, c.project_info_required, COUNT(i.id) AS item_count
                    FROM categories c LEFT JOIN items i ON i.category_id = c.id
                    GROUP BY c.id ORDER BY c.id
                """)]
                scope = request.args.get("scope")
                if scope in {"records", "returns"}:
                    table = "records" if scope == "records" else "return_records"
                    names = {row["name"] for row in rows}
                    for row in conn.execute(f"SELECT DISTINCT COALESCE(item_category, '') AS name FROM {table} ORDER BY name"):
                        if row["name"] not in names:
                            rows.append({"id": None, "name": row["name"], "item_count": 0})
                return jsonify(rows)
            conn.execute("BEGIN IMMEDIATE")
            data = request.get_json(silent=True) or {}
            category_id = request.args.get("id", type=int)
            if request.method in {"PATCH", "DELETE"}:
                if not conn.execute("SELECT 1 FROM categories WHERE id = ?", (category_id,)).fetchone():
                    return json_error("分类不存在", 404)
            if request.method == "DELETE":
                if conn.execute("SELECT 1 FROM items WHERE category_id = ? LIMIT 1", (category_id,)).fetchone():
                    return json_error("该分类下还有物品，请先转移物品后再删除")
                conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
                return jsonify({"message": "删除成功"})
            existing = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
            name = str(data.get("name", existing["name"] if existing else "") or "").strip()
            required = int(parse_bool(data.get("project_info_required", existing["project_info_required"] if existing else 0)))
            if not name or len(name) > 50 or any(ord(ch) < 32 for ch in name):
                return json_error("分类名称须为 1～50 个字符，不能包含控制字符")
            if request.method == "POST":
                cursor = conn.execute("INSERT INTO categories (name, project_info_required) VALUES (?, ?)", (name, required))
                return jsonify({"id": cursor.lastrowid, "message": "添加成功"})
            conn.execute("UPDATE categories SET name = ?, project_info_required = ? WHERE id = ?", (name, required, category_id))
            conn.execute("UPDATE items SET category = ?, updated_at = ? WHERE category_id = ?", (name, now_str(), category_id))
            if name != existing["name"]:
                sync_record_categories(conn, [row[0] for row in conn.execute("SELECT id FROM items WHERE category_id = ?", (category_id,))])
            return jsonify({"message": "修改成功"})
        except sqlite3.IntegrityError:
            conn.rollback()
            return json_error("该分类名称已存在")


@app.route("/api/items/batch-category", methods=["PATCH"])
def batch_item_category():
    guard = require_admin()
    if guard is not None:
        return guard
    data = request.get_json(silent=True) or {}
    ids = data.get("item_ids")
    if not isinstance(ids, list) or not ids or any(type(value) is not int or value <= 0 for value in ids):
        return json_error("请选择需要分类的物品")
    ids = list(set(ids))
    try:
        with closing(get_db()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            category = resolve_category(conn, data)
            if not category:
                return json_error("请选择有效分类")
            marks = ",".join("?" for _ in ids)
            if conn.execute(f"SELECT COUNT(*) FROM items WHERE id IN ({marks})", ids).fetchone()[0] != len(ids):
                return json_error("部分物品不存在，请刷新后重试")
            conn.execute(f"UPDATE items SET category_id = ?, category = ?, updated_at = ? WHERE id IN ({marks})", [category["id"], category["name"], now_str(), *ids])
            sync_record_categories(conn, ids)
            return jsonify({"message": "分类调整成功", "count": len(ids)})
    except sqlite3.DatabaseError:
        return json_error("分类调整失败，已回滚本次修改，请重试", 500)


@app.route("/")
@login_required
def index():
    return render_template("admin.html")


@app.route("/apply")
def apply():
    return render_template("index.html")


@app.route("/records_manage")
@login_required
def records_manage():
    return render_template("records_manage.html")


@app.route("/return/<token>")
def return_page(token):
    return render_template("return.html", token=token)


@app.route("/login")
def login():
    if current_admin():
        return redirect(url_for("index"))
    return render_template("login.html", next_url=request.args.get("next") or "/")


@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return json_error("请输入用户名和密码")
    with closing(get_db()) as conn:
        row = conn.execute("SELECT * FROM admins WHERE username = ?", (username,)).fetchone()
    if not row or not check_password_hash(row["password_hash"], password):
        return json_error("用户名或密码错误", 401)
    session.clear()
    session["admin_id"] = row["id"]
    session["admin_username"] = row["username"]
    session.permanent = True
    return jsonify({"message": "登录成功", "username": row["username"]})


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"message": "已退出登录"})


@app.route("/api/account")
def api_account():
    admin = current_admin()
    if not admin:
        return json_error("请先登录", 401)
    return jsonify(admin)


@app.route("/api/account/password", methods=["POST"])
def api_change_password():
    admin = current_admin()
    if not admin:
        return json_error("请先登录", 401)
    data = request.get_json(silent=True) or {}
    old_password = data.get("old_password") or ""
    new_password = data.get("new_password") or ""
    if len(new_password) < 6:
        return json_error("新密码至少 6 位")
    with closing(get_db()) as conn, conn:
        row = conn.execute("SELECT * FROM admins WHERE id = ?", (admin["id"],)).fetchone()
        if not row or not check_password_hash(row["password_hash"], old_password):
            return json_error("原密码不正确")
        conn.execute(
            "UPDATE admins SET password_hash = ?, updated_at = ? WHERE id = ?",
            (generate_password_hash(new_password), now_str(), admin["id"]),
        )
    return jsonify({"message": "密码已修改"})


@app.route("/api/records", methods=["GET", "POST", "PATCH", "DELETE"])
def api_records():
    if request.method in {"GET", "PATCH", "DELETE"}:
        guard = require_admin()
        if guard is not None:
            return guard
    conn = get_db()
    cur = conn.cursor()

    if request.method == "GET":
        filters, params = record_filters("date")
        rows = [record_to_dict(row) for row in conn.execute(
            "SELECT * FROM records WHERE 1=1" + filters + " ORDER BY date DESC, created_at DESC", params
        )]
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
            category = resolve_category(conn, {}, default=True) if not item else None
            project_required = item["project_info_required"] if item else category["project_info_required"]
            try:
                projects = project_values(data, project_required)
            except ValueError as exc:
                conn.rollback()
                conn.close()
                return json_error(str(exc), project_info_required=project_required)
            if item and item["stock_enabled"] and item["stock_qty"] < quantity:
                conn.rollback()
                conn.close()
                return json_error("库存不足，无法领用")

            item_id = item["id"] if item else None
            item_category = (item.get("category") or DEFAULT_CATEGORY_NAME) if item else category["name"]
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
                    return_status, return_token, created_at, updated_at,
                    project_code, project_name, project_manager, project_info_required
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_date, item_name, quantity, unit, department, person, remark,
                    item_id, item_category, stock_enabled, return_required,
                    return_status, return_token, now, now, *projects, project_required,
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

            # An unchanged manual name stays manual even if an item was added later.
            keep_manual = old_record.get("item_id") is None and old_record["item_name"] == item_name
            new_item = None if keep_manual else fetch_item_by_name(conn, item_name)
            category = resolve_category(conn, {}, default=True) if not new_item else None
            same_item = (old_record.get("item_id") == new_item["id"]) if new_item else old_record["item_name"] == item_name
            project_required = old_record["project_info_required"] if same_item else (
                new_item["project_info_required"] if new_item else category["project_info_required"]
            )
            try:
                projects = project_values(data, project_required, previous=old_record if same_item else None)
            except ValueError as exc:
                conn.rollback()
                conn.close()
                return json_error(str(exc), project_info_required=project_required)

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

            # Reload after restoring the old quantity, including edits of the same item.
            if new_item:
                new_item = fetch_item_by_id(conn, new_item["id"])

            if new_item and new_item["stock_enabled"] and new_item["stock_qty"] < quantity:
                conn.rollback()
                conn.close()
                return json_error("库存不足，无法保存")

            if new_item and new_item["stock_enabled"]:
                cur.execute(
                    "UPDATE items SET stock_qty = stock_qty - ?, updated_at = ? WHERE id = ?",
                    (quantity, now_str(), new_item["id"]),
                )

            return_required = 1 if new_item and new_item["needs_return"] else 0
            return_status = "pending" if return_required else "none"
            return_token = old_record.get("return_token") if return_required else None
            if return_required and not return_token:
                return_token = uuid.uuid4().hex

            item_category = (new_item.get("category") or DEFAULT_CATEGORY_NAME) if new_item else (
                (old_record["item_category"] or DEFAULT_CATEGORY_NAME) if same_item else category["name"]
            )

            cur.execute(
                """
                UPDATE records
                SET date = ?, item_name = ?, quantity = ?, unit = ?, department = ?, person = ?, remark = ?,
                    item_id = ?, item_category = ?, stock_enabled = ?, return_required = ?,
                    return_status = ?, return_token = ?, return_result = NULL,
                    returned_at = NULL, updated_at = ?,
                    project_code = ?, project_name = ?, project_manager = ?, project_info_required = ?
                WHERE id = ?
                """,
                (
                    record_date, item_name, quantity, unit, department, person, remark,
                    new_item["id"] if new_item else None, item_category, new_item["stock_enabled"] if new_item else 0, return_required,
                    return_status, return_token, now_str(), *projects, project_required, record_id,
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
    if request.method != "GET":
        guard = require_admin()
        if guard is not None:
            return guard
    conn = get_db()
    cur = conn.cursor()

    if request.method == "GET":
        category_id = request.args.get("category_id")
        where = " WHERE i.category_id = ?" if category_id else ""
        rows = [item_to_dict(row) for row in conn.execute(
            ITEM_SELECT + where + " ORDER BY i.stock_enabled DESC, i.category_id, i.name",
            (parse_int(category_id, -1),) if category_id else (),
        )]
        conn.close()
        return jsonify(rows)

    if request.method == "POST":
        data = request.get_json() or {}
        name = (data.get("name") or "").strip()
        conn.execute("BEGIN IMMEDIATE")
        category = resolve_category(conn, data, default=True)
        if not category:
            conn.close()
            return json_error("请选择有效分类，暂无分类时请先添加")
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
                INSERT INTO items (name, category_id, category, stock_enabled, stock_qty, warn_qty, needs_return, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (name, category["id"], category["name"], stock_enabled, stock_qty, warn_qty, needs_return, now_str()),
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

        conn.execute("BEGIN IMMEDIATE")
        if not fetch_item_by_id(conn, item_id):
            conn.close()
            return json_error("物品不存在", 404)
        fields = []
        values = []
        if "name" in data:
            name = (data.get("name") or "").strip()
            if not name:
                conn.close()
                return json_error("物品名称不能为空")
            fields.append("name = ?")
            values.append(name)
        if "category_id" in data or "category" in data:
            category = resolve_category(conn, data, default=True)
            if not category:
                conn.close()
                return json_error("请选择有效分类")
            fields.extend(["category_id = ?", "category = ?"])
            values.extend([category["id"], category["name"]])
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
            if "category_id" in data or "category" in data:
                sync_record_categories(conn, [int(item_id)])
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
    if request.method != "GET":
        guard = require_admin()
        if guard is not None:
            return guard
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
    guard = require_admin()
    if guard is not None:
        return guard
    conn = get_db()
    cur = conn.cursor()

    if request.method == "GET":
        filters, params = record_filters("issue_date")
        rows = [return_record_to_dict(row) for row in conn.execute(
            "SELECT * FROM (" + RETURN_SELECT + ") WHERE 1=1" + filters + " ORDER BY issue_date DESC, created_at DESC", params
        )]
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
    guard = require_admin()
    if guard is not None:
        return guard
    conn = get_db()
    cur = conn.cursor()
    filters, params = record_filters("issue_date")
    cur.execute("SELECT * FROM (" + RETURN_SELECT + ") WHERE 1=1" + filters + " ORDER BY issue_date DESC, created_at DESC", params)
    rows = cur.fetchall()
    conn.close()

    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["结果", "领用日期", "品名", "分类", "数量", "单位", "部门", "领用人", "归还日期", "备注", "登记时间", "项目编码", "项目名称", "项目经理"])
    for row in rows:
        data = return_record_to_dict(row)
        writer.writerow(
            [
                data["result_label"],
                data["issue_date"],
                data["item_name"],
                data["item_category"] or "未分类",
                data["quantity"],
                data["unit"] or "个",
                data["department"] or "",
                data["person"],
                data["return_date"],
                data["remark"] or "",
                data["created_at"],
                data["project_code"],
                data["project_name"],
                data["project_manager"],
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
                latest["id"], latest.get("item_id"), latest["item_name"], latest.get("item_category") or DEFAULT_CATEGORY_NAME,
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
    guard = require_admin()
    if guard is not None:
        return guard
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
    guard = require_admin()
    if guard is not None:
        return guard
    conn = get_db()
    cur = conn.cursor()
    filters, params = record_filters("date")
    cur.execute("SELECT * FROM records WHERE 1=1" + filters + " ORDER BY date DESC, created_at DESC", params)
    rows = cur.fetchall()
    conn.close()

    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["领用日期", "品名", "分类", "数量", "单位", "部门", "领用人", "备注", "归还状态", "登记时间", "项目编码", "项目名称", "项目经理"])
    for row in rows:
        data = record_to_dict(row)
        writer.writerow(
            [
                data["date"],
                data["item_name"],
                data["item_category"] or "未分类",
                data["quantity"],
                data["unit"] or "个",
                data["department"] or "",
                data["person"],
                data["remark"] or "",
                data["return_status"],
                data["created_at"],
                data["project_code"],
                data["project_name"],
                data["project_manager"],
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
    # 端口可通过环境变量调整：APP_PORT > PORT > 5000
    port = int(os.environ.get("APP_PORT") or os.environ.get("PORT") or 5000)
    app.run(host="0.0.0.0", port=port, debug=True)
