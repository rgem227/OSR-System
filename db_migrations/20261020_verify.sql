-- 分类及项目资料升级后检查（只读，可重复执行；须先完成升级）。

-- 应返回 ok。
PRAGMA integrity_check;
-- 应返回空结果。
PRAGMA foreign_key_check;

-- 查看新增字段和索引。
PRAGMA table_info(categories);
PRAGMA table_info(items);
PRAGMA table_info(records);
PRAGMA index_list(items);

-- 当前版本应包含以下四条标记。
SELECT name FROM app_migrations
WHERE name IN ('item_categories_v1', 'item_project_info_v1', 'default_office_category_v1', 'sync_record_categories_v1') ORDER BY name;

-- 分类同步后应返回空结果；未关联物品的手工记录不参与同步。
SELECT r.id, r.item_id, r.item_category, c.name AS current_category
FROM records r JOIN items i ON i.id = r.item_id JOIN categories c ON c.id = i.category_id
WHERE r.item_category IS NOT c.name;

SELECT rr.id, rr.record_id, rr.item_category, r.item_category AS issue_category
FROM return_records rr JOIN records r ON r.id = rr.record_id
JOIN items i ON i.id = r.item_id JOIN categories c ON c.id = i.category_id
WHERE rr.item_category IS NOT r.item_category;

-- 默认分类修复后应均为 0。
SELECT 'records' AS table_name, COUNT(*) AS empty_category_count FROM records WHERE TRIM(COALESCE(item_category, '')) = ''
UNION ALL
SELECT 'return_records', COUNT(*) FROM return_records WHERE TRIM(COALESCE(item_category, '')) = '';

-- 查看分类、必填设置、物品数量；已有配置不应被重置。
SELECT c.id, c.name, c.project_info_required, COUNT(i.id) AS item_count
FROM categories c LEFT JOIN items i ON i.category_id = c.id
GROUP BY c.id ORDER BY c.id;

-- 应返回空结果：每个物品都有分类，兼容名称与分类表一致。
SELECT i.id, i.name, i.category, i.category_id
FROM items i LEFT JOIN categories c ON c.id = i.category_id
WHERE i.category_id IS NULL OR c.id IS NULL OR COALESCE(i.category, '') <> c.name;

-- 应返回空结果：必填开关只有 0 / 1。
SELECT id FROM categories WHERE project_info_required IS NULL OR project_info_required NOT IN (0, 1);
SELECT id FROM records WHERE project_info_required IS NULL OR project_info_required NOT IN (0, 1);

-- 供核对记录数量；升级不应增加或删除历史领用、归还记录。
SELECT 'records' AS table_name, COUNT(*) AS row_count FROM records
UNION ALL
SELECT 'return_records', COUNT(*) FROM return_records;

-- 正常应为空：已有项目资料不自动截断，有超长数据时交由管理员核查。
-- 长度上限由应用层校验；SQLite TEXT 字段本身无长度限制。
SELECT id FROM records
WHERE LENGTH(project_code) > 100 OR LENGTH(project_name) > 200 OR LENGTH(project_manager) > 100;
