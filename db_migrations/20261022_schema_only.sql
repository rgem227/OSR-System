-- 仅补齐分类及项目信息结构（SQLite，一次性执行）。
-- 适用：已有库存/归还结构，尚无 categories、app_migrations 表及以下五个字段。
-- 执行前停止服务、备份，并在临时数据库验证；sqlite3 命令行须使用 -bail。
-- 不初始化分类、不写升级标记，不修改任何原有字段或业务记录。
-- 完成后不要接着运行旧数据迁移；原程序启动仍可能执行自动数据迁移。

PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

CREATE TABLE categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    project_info_required INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE app_migrations (
    name TEXT PRIMARY KEY
);

ALTER TABLE items ADD COLUMN category_id INTEGER REFERENCES categories(id);
ALTER TABLE records ADD COLUMN project_code TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_name TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_manager TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_info_required INTEGER NOT NULL DEFAULT 0;

CREATE INDEX idx_items_category_id ON items(category_id);

COMMIT;
