-- 生产旧库：补齐分类、项目结构，仅将空分类调整为办公用品。
-- 适用：已有库存/归还结构，尚无 categories、app_migrations 及以下新增字段。
-- 一次性执行；先停服务、备份，并在临时副本验证。命令行使用 sqlite3 -bail。
-- 不修改旧物品关联、库存、数量、项目规则、归还状态及时间。
PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

CREATE TABLE categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    project_info_required INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE app_migrations (name TEXT PRIMARY KEY);

ALTER TABLE items ADD COLUMN category_id INTEGER REFERENCES categories(id);
ALTER TABLE records ADD COLUMN project_code TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_name TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_manager TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_info_required INTEGER NOT NULL DEFAULT 0;
CREATE INDEX idx_items_category_id ON items(category_id);

INSERT INTO categories (name) VALUES ('办公用品');
UPDATE items SET category = '办公用品'
WHERE TRIM(COALESCE(category, '')) = '';
UPDATE items SET category_id = (SELECT id FROM categories WHERE name = '办公用品')
WHERE category = '办公用品';
UPDATE records SET item_category = '办公用品'
WHERE TRIM(COALESCE(item_category, '')) = '';
UPDATE return_records SET item_category = '办公用品'
WHERE TRIM(COALESCE(item_category, '')) = '';

-- 本库原分类全空，完成办公用品归类；阻止启动时按名称重建历史物品关联。
INSERT INTO app_migrations (name) VALUES
    ('item_categories_v1'),
    ('item_project_info_v1'),
    ('default_office_category_v1'),
    ('sync_record_categories_v1');

COMMIT;
