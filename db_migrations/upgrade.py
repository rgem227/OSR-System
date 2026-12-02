"""Upgrade classification and project fields using the accompanying SQLite SQL files."""
import argparse
import json
import re
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path


MIGRATIONS = (
    ("item_categories_v1", "20261020_item_categories.sql"),
    ("item_project_info_v1", "20261020_project_info.sql"),
    ("default_office_category_v1", "20261021_default_office_category.sql"),
    ("sync_record_categories_v1", "20261021_sync_record_categories.sql"),
    ("admin_account_v1", "20261202_admin_account.sql"),
)
EXPECTED_COLUMNS = {
    "categories": {"id": "INTEGER", "name": "TEXT", "created_at": "DATETIME", "project_info_required": "INTEGER"},
    "app_migrations": {"name": "TEXT"},
    "items": {"category_id": "INTEGER"},
    "records": {"project_code": "TEXT", "project_name": "TEXT", "project_manager": "TEXT", "project_info_required": "INTEGER"},
    "admins": {"id": "INTEGER", "username": "TEXT", "password_hash": "TEXT", "created_at": "DATETIME", "updated_at": "DATETIME"},
}
REQUIRED_BASE = {
    "items": {"id", "name", "category"},
    "records": {"id", "item_name", "item_category", "item_id"},
    "return_records": {"id", "item_category", "record_id"},
}
ALTER_COLUMN = re.compile(r"ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+(\w+)\b", re.I)


def connect_existing(path, readonly=False):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f"数据库不存在：{path}")
    conn = sqlite3.connect(path.as_uri() + ("?mode=ro" if readonly else "?mode=rw"), uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def columns(conn, table):
    return {row["name"]: row for row in conn.execute(f'PRAGMA table_info("{table}")')}


def inspect(conn):
    for table, required in REQUIRED_BASE.items():
        missing = required - columns(conn, table).keys()
        if missing:
            raise ValueError(f"{table} 缺少基础字段 {', '.join(sorted(missing))}；请选择正确的业务库，并先完成库存/归还版本升级。")
    missing_columns = []
    for table, expected in EXPECTED_COLUMNS.items():
        actual = columns(conn, table)
        for field, expected_type in expected.items():
            if field not in actual:
                missing_columns.append(f"{table}.{field}")
                continue
            actual_type = actual[field]["type"].upper()
            # SQLite permits either text spelling for existing timestamp columns.
            allowed = {expected_type} if expected_type != "DATETIME" else {"DATETIME", "TEXT", "TIMESTAMP"}
            if actual_type not in allowed:
                raise ValueError(f"{table}.{field} 类型为 {actual_type}，预期 {expected_type}，请先核查结构。")
    markers = set()
    if columns(conn, "app_migrations"):
        markers = {row[0] for row in conn.execute("SELECT name FROM app_migrations")}
    index = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'idx_items_category_id'").fetchone()
    if index and [row["name"] for row in conn.execute("PRAGMA index_info(idx_items_category_id)")] != ["category_id"]:
        raise ValueError("idx_items_category_id 索引结构不符合预期，请先核查。")
    missing_markers = [marker for marker, _file in MIGRATIONS if marker not in markers]
    return {"missing_columns": missing_columns, "missing_markers": missing_markers, "missing_index": index is None}


def pending(state):
    return bool(state["missing_columns"] or state["missing_markers"] or state["missing_index"])


def statements(path):
    """Use SQLite's completeness parser; do not split SQL on semicolons in text."""
    buffer = ""
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            sql = re.sub(r"--[^\n]*", "", buffer).strip()
            buffer = ""
            if sql:
                yield sql
    if re.sub(r"--[^\n]*", "", buffer).strip():
        raise ValueError(f"SQL 语句未结束：{path}")


def check_integrity(conn):
    result = [row[0] for row in conn.execute("PRAGMA integrity_check")]
    if result != ["ok"]:
        raise ValueError("数据库完整性检查失败：" + "; ".join(result[:5]))
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("数据库存在无效外键关联，请先修复后再升级。")


def verify(conn):
    state = inspect(conn)
    if pending(state):
        raise ValueError("升级后结构不完整：" + json.dumps(state, ensure_ascii=False))
    invalid = conn.execute("""
        SELECT i.id FROM items i LEFT JOIN categories c ON c.id = i.category_id
        WHERE i.category_id IS NULL OR c.id IS NULL OR COALESCE(i.category, '') <> c.name LIMIT 1
    """).fetchone()
    if invalid:
        raise ValueError(f"物品 {invalid[0]} 的分类关联不完整或分类名称不一致，请核查数据。")
    for table in ('records', 'return_records'):
        if conn.execute(f"SELECT 1 FROM {table} WHERE TRIM(COALESCE(item_category, '')) = '' LIMIT 1").fetchone():
            raise ValueError(f"{table} 仍有空分类，请执行默认办公用品修复脚本。")
    if conn.execute("""
        SELECT 1 FROM records r JOIN items i ON i.id = r.item_id
        JOIN categories c ON c.id = i.category_id
        WHERE r.item_category IS NOT c.name LIMIT 1
    """).fetchone() or conn.execute("""
        SELECT 1 FROM return_records rr JOIN records r ON r.id = rr.record_id
        JOIN items i ON i.id = r.item_id JOIN categories c ON c.id = i.category_id
        WHERE rr.item_category IS NOT r.item_category LIMIT 1
    """).fetchone():
        raise ValueError('关联物品的历史记录分类不一致，请执行记录分类同步脚本。')
    check_integrity(conn)


def backup_database(conn, database, backup_dir=None):
    directory = Path(backup_dir).resolve() if backup_dir else database.parent / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    backup = directory / f"{database.stem}_before_upgrade_{datetime.now():%Y%m%d_%H%M%S_%f}.sqlite"
    # Exclusive file creation prevents overwriting any prior backup.
    with backup.open("xb"):
        pass
    with closing(sqlite3.connect(backup)) as target:
        conn.backup(target)
        if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError(f"备份校验失败，未升级。备份路径：{backup}")
    return backup


def upgrade(database, check_only=False, backup_dir=None):
    database = Path(database).resolve()
    with closing(connect_existing(database, readonly=check_only)) as conn:
        check_integrity(conn)
        state = inspect(conn)
        report = {"database": str(database), "needs_upgrade": pending(state), **state}
        if check_only:
            if not pending(state):
                verify(conn)
            return {**report, "status": "check_only"}
        if not pending(state):
            verify(conn)
            return {**report, "status": "already_current", "backup": None}
        backup = backup_database(conn, database, backup_dir)
        try:
            conn.execute("BEGIN IMMEDIATE")
            # Run each statement ourselves: executescript() would commit our transaction.
            for marker, filename in MIGRATIONS:
                if marker in {'default_office_category_v1', 'sync_record_categories_v1'} and marker not in state['missing_markers']:
                    continue
                for sql in statements(Path(__file__).parent / filename):
                    if re.match(r"^(?:BEGIN|COMMIT|PRAGMA)\b", sql, re.I):
                        continue
                    match = ALTER_COLUMN.match(sql)
                    if match and match[2] in columns(conn, match[1]):
                        continue
                    conn.execute(sql)
            verify(conn)
            conn.commit()
        except Exception as exc:
            conn.rollback()
            raise RuntimeError(f"升级失败，已回滚本次修改。备份：{backup}。原因：{exc}") from exc
        return {"database": str(database), "status": "upgraded", "backup": str(backup), "needs_upgrade": False}


def main():
    parser = argparse.ArgumentParser(description="分类、项目信息及记录分类同步升级工具（仅需 Python 标准库；升级前请停止服务）。")
    parser.add_argument("--database", required=True, type=Path, help="目标业务 SQLite 数据库路径；不存在时拒绝创建")
    parser.add_argument("--check", action="store_true", help="只读检查待升级结构，不创建备份或修改数据库")
    parser.add_argument("--backup-dir", type=Path, help="备份目录，默认目标数据库旁的 backups 目录")
    args = parser.parse_args()
    try:
        print(json.dumps(upgrade(args.database, args.check, args.backup_dir), ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
