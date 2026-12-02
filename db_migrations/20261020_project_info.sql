-- 分类领用项目信息增量升级脚本（SQLite，一次性执行）
-- 适用：已完成 20261020_item_categories.sql 分类升级，尚无以下五个新增字段。
-- 停止服务、备份数据库后执行；sqlite3 命令行须使用 -bail。
-- 先检查 PRAGMA table_info(categories); 和 PRAGMA table_info(records);
-- 已通过新程序自动升级的数据库不要重复执行。
-- 字段可能已存在或需要重复执行时，使用 upgrade.py，由工具检查后仅补缺失字段。

PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

-- 所有已有分类默认关闭，管理员自行选择哪些分类需要项目信息。
ALTER TABLE categories ADD COLUMN project_info_required INTEGER NOT NULL DEFAULT 0;

-- 项目编码使用文本，保留前导零和字母。历史记录保持空值，不猜测补填。
-- 应用层长度上限：项目编码 100 字符、项目名称 200 字符、项目经理 100 字符。
-- SQLite TEXT 本身不限制字符数，与 app.py 自动升级结构保持一致。
ALTER TABLE records ADD COLUMN project_code TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_name TEXT NOT NULL DEFAULT '';
ALTER TABLE records ADD COLUMN project_manager TEXT NOT NULL DEFAULT '';

-- 保存领用时的必填规则。旧记录默认不要求补填。
ALTER TABLE records ADD COLUMN project_info_required INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS app_migrations (name TEXT PRIMARY KEY);
INSERT OR IGNORE INTO app_migrations (name) VALUES ('item_project_info_v1');

-- 不修改原有领用数据、分类、库存及归还记录。
-- 归还记录通过 record_id 读取领用记录中的项目信息，无须新增重复字段。
COMMIT;
