-- 记录分类跟随关联物品当前分类（SQLite，可重复执行，无新增表、字段或索引）。
-- 适用：已完成分类、项目信息、默认办公用品升级的数据库。
-- 执行前停止服务并备份。只改分类，不修改库存、项目资料及必填规则。
PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

-- 仅按 item_id 关联，不根据名称猜测，不关联手工记录。
UPDATE records
SET item_category = (
    SELECT c.name FROM items i JOIN categories c ON c.id = i.category_id
    WHERE i.id = records.item_id
)
WHERE EXISTS (
    SELECT 1 FROM items i JOIN categories c ON c.id = i.category_id
    WHERE i.id = records.item_id AND records.item_category IS NOT c.name
);

-- 归还记录通过原领用记录的物品关联同步，避免同名手工记录误归类。
UPDATE return_records
SET item_category = (
    SELECT r.item_category FROM records r WHERE r.id = return_records.record_id
)
WHERE EXISTS (
    SELECT 1 FROM records r JOIN items i ON i.id = r.item_id
    JOIN categories c ON c.id = i.category_id
    WHERE r.id = return_records.record_id AND return_records.item_category IS NOT r.item_category
);

INSERT OR IGNORE INTO app_migrations (name) VALUES ('sync_record_categories_v1');
COMMIT;
