-- 管理员账号表升级脚本（SQLite，可重复执行）
-- 适用：任何已存在的业务库，需要补齐管理员账号表。
-- 只新增 admins 表、索引与升级标记，不修改任何历史业务数据。
-- 初始管理员账号由程序启动时创建（默认 admin/admin123，可用环境变量 ADMIN_USERNAME / ADMIN_PASSWORD 指定）。
-- 停止服务并备份数据库后执行；sqlite3 命令行须使用 -bail，遇错立即退出并回滚本事务。

PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

-- 1. 管理员账号表。password_hash 保存散列值，不保存明文密码。
CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME
);

-- 2. 用户名唯一索引，登录时按用户名查询。
CREATE UNIQUE INDEX IF NOT EXISTS idx_admins_username ON admins(username);

-- 3. 升级标记，与 app.py 自动升级使用同一个标记。
CREATE TABLE IF NOT EXISTS app_migrations (name TEXT PRIMARY KEY);
INSERT OR IGNORE INTO app_migrations (name) VALUES ('admin_account_v1');

-- 不新增、不修改任何领用、归还、物品、部门与分类数据。
COMMIT;
