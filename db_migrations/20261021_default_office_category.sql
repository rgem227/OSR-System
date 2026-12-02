-- 默认办公用品数据修复（SQLite，可重复执行，无新增表或字段）。
-- 适用：已完成 20261020 分类及项目信息升级的数据库。
-- 执行前停止服务并备份；sqlite3 -bail 数据库路径 ".read 本脚本路径"。
PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

INSERT OR IGNORE INTO categories (name) VALUES ('办公用品');

-- 有有效分类关联时保留该分类；旧名称有效但关联缺失时补建关联。
INSERT OR IGNORE INTO categories (name)
SELECT DISTINCT TRIM(i.category) FROM items i
WHERE TRIM(COALESCE(i.category, '')) <> ''
  AND NOT EXISTS (SELECT 1 FROM categories c WHERE c.id = i.category_id);

UPDATE items
SET category = COALESCE(
    (SELECT c.name FROM categories c WHERE c.id = items.category_id),
    NULLIF(TRIM(category), ''), '办公用品'
)
WHERE NOT EXISTS (SELECT 1 FROM categories c WHERE c.id = items.category_id AND c.name = items.category);

UPDATE items
SET category_id = (SELECT id FROM categories WHERE name = items.category)
WHERE NOT EXISTS (SELECT 1 FROM categories c WHERE c.id = items.category_id AND c.name = items.category);

-- 历史空分类直接补为办公用品，不根据现有物品重算历史分类或必填规则。
UPDATE records SET item_category = '办公用品'
WHERE TRIM(COALESCE(item_category, '')) = '';

UPDATE return_records SET item_category = '办公用品'
WHERE TRIM(COALESCE(item_category, '')) = '';

INSERT OR IGNORE INTO app_migrations (name) VALUES ('default_office_category_v1');
COMMIT;
