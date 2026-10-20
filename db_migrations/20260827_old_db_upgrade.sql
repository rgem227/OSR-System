-- 旧库升级总脚本
-- 执行顺序已合并：
-- 1. 库存/归还结构补丁
-- 2. 库存预警值补丁

BEGIN TRANSACTION;

-- 1) 库存管理、归还二维码、归还记录相关结构
ALTER TABLE items ADD COLUMN stock_enabled INTEGER NOT NULL DEFAULT 0;
ALTER TABLE items ADD COLUMN stock_qty INTEGER NOT NULL DEFAULT 0;
ALTER TABLE items ADD COLUMN needs_return INTEGER NOT NULL DEFAULT 0;
ALTER TABLE items ADD COLUMN updated_at DATETIME;

ALTER TABLE records ADD COLUMN item_id INTEGER;
ALTER TABLE records ADD COLUMN item_category TEXT;
ALTER TABLE records ADD COLUMN stock_enabled INTEGER NOT NULL DEFAULT 0;
ALTER TABLE records ADD COLUMN return_required INTEGER NOT NULL DEFAULT 0;
ALTER TABLE records ADD COLUMN return_status TEXT NOT NULL DEFAULT 'none';
ALTER TABLE records ADD COLUMN return_token TEXT;
ALTER TABLE records ADD COLUMN return_result TEXT;
ALTER TABLE records ADD COLUMN returned_at DATETIME;
ALTER TABLE records ADD COLUMN updated_at DATETIME;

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
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_records_return_token ON records(return_token);
CREATE INDEX IF NOT EXISTS idx_records_item_id ON records(item_id);
CREATE INDEX IF NOT EXISTS idx_return_records_record_id ON return_records(record_id);
CREATE INDEX IF NOT EXISTS idx_return_records_result ON return_records(result);

UPDATE records
SET item_id = (
    SELECT id FROM items WHERE items.name = records.item_name LIMIT 1
)
WHERE item_id IS NULL
  AND item_name IS NOT NULL
  AND item_name <> '';

UPDATE records
SET item_category = (
    SELECT category FROM items WHERE items.id = records.item_id LIMIT 1
)
WHERE item_category IS NULL
  AND item_id IS NOT NULL;

-- 2) 库存预警值
ALTER TABLE items ADD COLUMN warn_qty INTEGER NOT NULL DEFAULT 0;

COMMIT;
