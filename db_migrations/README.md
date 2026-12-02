# 数据库初始化与升级

## 新数据库初始化

首次运行 `python app.py` 会由 `init_db()` 自动创建数据库表、索引和管理员账号。新库不需要手动执行本目录中的 SQL。独立 SQL 是为已有数据库升级保留的，与程序自动升级保持一致。

## 已有数据库升级

适用于含有 `items`、`records`、`return_records` 基础表的旧版本业务库。升级前停止服务；工具会先创建并校验备份，再在事务中执行缺失迁移。工具只依赖 Python 标准库，不会因路径错误创建空数据库。

```powershell
# 只读查看待升级项目，不修改数据库
python db_migrations/upgrade.py --database "data/database.sqlite" --check

# 停止服务后升级；自动备份到 data/backups/
python db_migrations/upgrade.py --database "data/database.sqlite"

# 升级后核对，needs_upgrade 应为 false
python db_migrations/upgrade.py --database "data/database.sqlite" --check
```

| 脚本 | 适用内容 | 可重复执行 |
|------|----------|------------|
| [`20261020_item_categories.sql`](20261020_item_categories.sql) | 物品分类表、物品分类关联及索引 | 仅执行一次；升级工具自动跳过已完成迁移 |
| [`20261020_project_info.sql`](20261020_project_info.sql) | 分类项目必填设置及领用项目资料字段 | 仅执行一次；升级工具自动跳过已完成迁移 |
| [`20261021_default_office_category.sql`](20261021_default_office_category.sql) | 修复默认办公用品分类及历史空分类，不新增结构 | 可重复执行 |
| [`20261021_sync_record_categories.sql`](20261021_sync_record_categories.sql) | 同步关联物品的领用与归还分类，不新增结构 | 可重复执行 |
| [`20261202_admin_account.sql`](20261202_admin_account.sql) | 管理员账号表、索引和迁移标记 | 可重复执行 |

升级工具按顺序应用以上迁移，并在全部成功后提交；失败时回滚本次更改，升级前备份保留。已完成的迁移标记不会重复应用。历史业务记录、库存和项目资料会保留。

### 手动执行单个 SQL

只有在明确知道目标库缺少对应迁移时才手动执行。先备份，并在临时数据库副本验证；SQLite 命令行使用 `-bail`，避免遇错后继续执行。例如：

```powershell
sqlite3 -bail data/database.sqlite ".read db_migrations/20261202_admin_account.sql"
```

结构型迁移不可重复执行。若程序已经自动完成对应迁移，不要再手动重复执行 SQL。数据修复脚本可重复执行；执行后确认相关分类结果符合预期。

### 升级核对

- `PRAGMA integrity_check;` 返回 `ok`。
- `PRAGMA foreign_key_check;` 返回空结果。
- 再次运行 `upgrade.py --check`，结果为 `needs_upgrade=false`。
- 核对领用、归还、物品和部门记录数量及重要业务字段；确认管理员账号可正常登录。

升级前应保留备份。若需回退，停止服务并使用备份恢复数据库；升级后新增的业务记录不会出现在旧备份中。
