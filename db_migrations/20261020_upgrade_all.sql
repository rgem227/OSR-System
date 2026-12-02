-- 分类及项目资料合并升级脚本（SQLite，一次性执行）
-- 适用：已有库存/归还功能，尚无 items.category_id 和本次项目资料五个字段。
-- 这是两份增量 SQL 的合并版；与分步脚本二选一，不要重复执行。
-- 已升级或部分字段已存在时，请改用 upgrade.py 自动检查并补齐。
-- 停止服务并备份数据库；sqlite3 -bail database.sqlite ".read db_migrations/20261020_upgrade_all.sql"
-- 不修改历史领用、归还记录内容；旧项目资料默认空，必填规则默认关闭。
-- 长度由应用校验：项目编码 100、项目名称 200、项目经理 100 字符，数据库为 TEXT。

PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

-- 来源：20261020_item_categories.sql
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS app_migrations (
    name TEXT PRIMARY KEY
);

ALTER TABLE items ADD COLUMN category_id INTEGER REFERENCES categories(id);

INSERT OR IGNORE INTO categories (name)
SELECT '办公用品'
WHERE EXISTS (SELECT 1 FROM items)
  AND NOT EXISTS (SELECT 1 FROM app_migrations WHERE name = 'item_categories_v1');

INSERT OR IGNORE INTO categories (name)
SELECT DISTINCT TRIM(category)
FROM items
WHERE TRIM(COALESCE(category, '')) <> ''
  AND NOT EXISTS (SELECT 1 FROM app_migrations WHERE name = 'item_categories_v1');

UPDATE items
SET category = COALESCE(NULLIF(TRIM(category), ''), '办公用品')
WHERE NOT EXISTS (SELECT 1 FROM app_migrations WHERE name = 'item_categories_v1');

UPDATE items
SET category_id = (SELECT id FROM categories WHERE name = items.category)
WHERE NOT EXISTS (SELECT 1 FROM app_migrations WHERE name = 'item_categories_v1');

CREATE INDEX IF NOT EXISTS idx_items_category_id ON items(category_id);

INSERT OR IGNORE INTO app_migrations (name) VALUES ('item_categories_v1');

-- 来源：20261020_project_info.sql
ALTER TABLE categories ADD COLUMN project_info_required INTEGER NOT NULL DEFAULT 0;

ALTER TABLE records ADD COLUMN project_code TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_name TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_manager TEXT NOT NULL DEFAULT '';

ALTER TABLE records ADD COLUMN project_info_required INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS app_migrations (name TEXT PRIMARY KEY);
INSERT OR IGNORE INTO app_migrations (name) VALUES ('item_project_info_v1');

COMMIT;
