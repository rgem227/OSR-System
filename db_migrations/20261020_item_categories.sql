-- 物品分类增量升级脚本（SQLite，一次性执行）
-- 适用：已存在 items 表及 category 字段，尚未增加 category_id 的数据库。
-- 执行前停止服务并备份数据库；已由程序自动升级的数据库不要重复执行。
-- SQLite 不支持 ADD COLUMN IF NOT EXISTS；先检查：PRAGMA table_info(items);
-- sqlite3 命令行请使用 -bail，遇到错误立即退出并回滚本事务。
-- 字段可能已存在或需要重复执行时，使用 upgrade.py，由工具检查后仅补缺失字段。

PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

-- 1. 新增分类表。
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 2. 新增升级标记表，与 app.py 自动升级使用同一个标记。
CREATE TABLE IF NOT EXISTS app_migrations (
    name TEXT PRIMARY KEY
);

-- 3. 物品表增加所属分类外键。
-- category 是原有兼容字段，继续保存当前分类名称，无须重复添加。
ALTER TABLE items ADD COLUMN category_id INTEGER REFERENCES categories(id);

-- 4. 不再预置默认分类；仅在存在历史物品时登记“办公用品”，供未分类物品使用。
INSERT OR IGNORE INTO categories (name)
SELECT '办公用品'
WHERE EXISTS (SELECT 1 FROM items)
  AND NOT EXISTS (SELECT 1 FROM app_migrations WHERE name = 'item_categories_v1');

-- 5. 保留旧物品的非空分类，先登记到分类表。
INSERT OR IGNORE INTO categories (name)
SELECT DISTINCT TRIM(category)
FROM items
WHERE TRIM(COALESCE(category, '')) <> ''
  AND NOT EXISTS (SELECT 1 FROM app_migrations WHERE name = 'item_categories_v1');

-- 6. 仅给未分类物品设置“办公用品”，同步建立分类关联。
UPDATE items
SET category = COALESCE(NULLIF(TRIM(category), ''), '办公用品')
WHERE NOT EXISTS (SELECT 1 FROM app_migrations WHERE name = 'item_categories_v1');

UPDATE items
SET category_id = (SELECT id FROM categories WHERE name = items.category)
WHERE NOT EXISTS (SELECT 1 FROM app_migrations WHERE name = 'item_categories_v1');

-- 7. 新增索引和完成标记。
CREATE INDEX IF NOT EXISTS idx_items_category_id ON items(category_id);

INSERT OR IGNORE INTO app_migrations (name) VALUES ('item_categories_v1');

-- 不更新 records / return_records，保留领用当时的分类快照。
COMMIT;
