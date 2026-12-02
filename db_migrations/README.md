# 数据库升级记录

## 2026-12-02 - 管理员账号表与取消默认分类预置

独立脚本：[`20261202_admin_account.sql`](20261202_admin_account.sql)。适用于任何已存在的业务库，需要补齐管理员账号表。

- 只新增 `admins` 表、`idx_admins_username` 索引与 `admin_account_v1` 升级标记；不修改任何领用、归还、物品、部门与分类数据。
- 初始管理员账号由程序启动时创建（默认 `admin` / `admin123`，可用环境变量 `ADMIN_USERNAME` / `ADMIN_PASSWORD` 指定）；脚本本身不写入明文密码。
- **可重复执行**；使用 `CREATE TABLE IF NOT EXISTS` 与 `INSERT OR IGNORE`，重复执行不会报错，也不会重建已有管理员。与程序自动升级兼容：程序启动时会创建相同的表与标记。
- 执行前停止服务并备份数据库；推荐直接使用升级工具（自动备份、事务内执行、失败回滚）：

```powershell
python db_migrations/upgrade.py --database "data/database.sqlite" --check
python db_migrations/upgrade.py --database "data/database.sqlite"
```

也可用 SQLite 命令行手动执行：

```powershell
sqlite3 -bail data/database.sqlite ".read db_migrations/20261202_admin_account.sql"
```

- 升级核对：`PRAGMA integrity_check` 为 `ok`，`PRAGMA foreign_key_check` 无结果；`PRAGMA table_info(admins)` 为 `id` / `username` / `password_hash` / `created_at` / `updated_at`；`app_migrations` 中存在 `admin_account_v1`；四张业务表的记录数与原有字段值不变；`upgrade.py --check` 返回 `needs_upgrade=false`。

### 2026-12-02 - 取消默认分类预置（与自动升级对齐）

- `20261020_item_categories.sql` 与合并脚本 `20261020_upgrade_all.sql` 不再预置“伴手礼”“宣传册”等默认分类；仅在存在历史物品时登记“办公用品”作为未分类物品的缺省分类。
- 全新安装时，程序不再初始化任何物品、部门与分类数据；手工脚本与程序自动升级的结果保持一致。
- 已执行过旧版脚本的数据库不受影响：已写入的分类行保留不变，脚本不会删除任何分类。

## 2026-10-22 - 生产旧库结构升级及默认办公用品分类

独立脚本：[`20261022_office_default_upgrade.sql`](20261022_office_default_upgrade.sql)。适用于已有库存、预警及归还结构，原物品、领用和归还分类全部为空、尚无 `categories`、`app_migrations` 表及分类关联、项目字段的旧库。**本方案取代下节纯结构方案，用于本次生产副本升级。** 有非空分类或已有部分新结构时，不执行整份脚本。

- 补齐分类表、升级标记表、物品分类关联及索引、领用项目三个文本字段和必填标记；旧项目文本默认空，必填默认关闭。
- 仅创建“办公用品”分类，将三张业务表的空分类填为“办公用品”，并填写新增的物品 `category_id`；不创建其他分类或示例业务数据。
- 原字段除 `items.category`、`records.item_category`、`return_records.item_category` 外逐行保持不变，特别保留 `records.item_id`（含同名但未关联的记录）、库存、数量、部门、人员、备注、归还状态和时间；四张业务表的记录数及原自增计数不变。
- 写入当前四个升级标记，防止 `init_db()` 再按名称关联历史记录或执行旧回填。仅在临时副本调用 `init_db()` 验证启动兼容；升级实际库不启动应用、不修改应用代码。
- **仅执行一次，不可重复执行**；已执行纯结构脚本、其他分类脚本或 `upgrade.py` 的库不适用。SQLite 无 `ADD COLUMN IF NOT EXISTS`，重复执行须遇错停止并回滚。

执行：停止目标应用及其他写入连接，使用 SQLite 备份 API 备份并检查备份完整性；先在临时副本执行和逐行核对成功，再执行目标库：

```powershell
sqlite3 -bail data/database.sqlite ".read db_migrations/20261022_office_default_upgrade.sql"
```

无 SQLite 命令行时可用 Python 标准库执行同一 SQL，必须以 `mode=rw` 打开已存在的数据库，遇错 `rollback()`；不要接着执行旧合并脚本或旧增量脚本。核对方式：`PRAGMA integrity_check` 为 `ok`，`PRAGMA foreign_key_check` 无结果；对照备份逐行比较四张旧表全部原字段（仅上述三个分类字段允许变化），确认旧行数及旧 `sqlite_sequence` 条目不变；所有分类及物品关联指向“办公用品”，三个项目文本为空、必填为 `0`；四个升级标记齐全。最后在临时副本验证程序连续初始化两次均不改变业务数据，`upgrade.py --check` 应为 `needs_upgrade=false`。

## 2026-10-22 - 生产库副本仅结构升级

独立脚本：[`20261022_schema_only.sql`](20261022_schema_only.sql)。适用于已完成库存、预警及归还结构升级，但尚无 `categories`、`app_migrations` 表、`items.category_id` 和领用项目四个字段的数据库。**本节只升级结构，不执行后文的完整数据迁移流程。**

- 新增 `categories`、`app_migrations` 两表，保持空表，不初始化分类、不写升级标记。
- `items` 新增 `category_id INTEGER REFERENCES categories(id)`，旧物品该字段为 `NULL`。
- `records` 新增 `project_code`、`project_name`、`project_manager`（非空文本，默认空字符串）及 `project_info_required`（非空整数，默认 `0`）。
- 新增 `idx_items_category_id` 索引。原有表、字段定义、记录数量及所有原字段值保持不变；不按名称建立物品关联，不回填分类。“办公用品”沿用现有业务口径，本脚本不将该名称写回旧字段。
- **仅执行一次，不可重复执行**；SQLite 不支持 `ADD COLUMN IF NOT EXISTS`。已升级或部分结构已存在时，先检查实际结构，不运行整份脚本，也不要改用含数据迁移的 `upgrade.py`。

执行方式：先停止目标系统及其他写入进程，独立备份并检查备份完整性；在临时副本验证成功后，才对目标副本执行。在项目根目录使用 SQLite 命令行：

```powershell
sqlite3 -bail data/database.sqlite ".read db_migrations/20261022_schema_only.sql"
```

也可使用 Python 标准库 `sqlite3` 读取此文件并执行（必须连接已存在的目标库）。GUI 执行须遇错停止，在同一连接执行 `ROLLBACK;`；SQLite 命令行使用 `-bail`，错误退出会回滚未提交事务。使用 Python 时捕获异常后调用 `rollback()`。不要与旧合并脚本或分类/项目增量 SQL 连续执行，避免重复加字段。

升级核对：

1. `PRAGMA integrity_check;` 为 `ok`，`PRAGMA foreign_key_check;` 无结果。
2. 用 `PRAGMA table_info(categories);`、`PRAGMA table_info(app_migrations);`、`PRAGMA table_info(items);`、`PRAGMA table_info(records);` 核对字段、默认值和约束；`PRAGMA index_info(idx_items_category_id);` 应仅包含 `category_id`。
3. 与升级前备份按主键逐行比较四张原业务表的全部原有字段及记录数量，必须完全相同，包括库存、分类、物品关联、归还状态及时间；`sqlite_sequence` 自增计数也应保持不变。
4. 两张新表记录数均为 `0`；所有旧物品的 `category_id` 均为 `NULL`，旧领用项目文本均为空字符串，必填标记均为 `0`。

本脚本使用与当前程序一致的字段、外键、索引和表定义，但不代表已经完成数据迁移。**由于没有写入升级标记，原程序随后启动时仍可能初始化分类、匹配旧物品关联并回填历史分类；原业务逻辑未调整，本次验证不启动应用。** 后文 `upgrade.py --check` 会继续报告缺少升级标记，这是预期结果；旧的 `20261020_verify.sql` 要求分类关联和迁移标记齐全，不适用于此次仅结构验收。

## 本次升级推荐方式

适用范围：已有办公用品业务库，升级“物品分类”“领用项目信息”“默认办公用品数据修复”和“记录分类同步”。不会新建空业务库，也不代替早期库存/归还版本的结构升级。

| 文件 | 用途 | 重复执行 |
|------|------|----------|
| [`upgrade.py`](upgrade.py) | 自动检查，备份目标库，补齐缺失字段；整个升级事务失败则回滚 | 支持；已完整升级则跳过，不重置分类和项目资料 |
| [`20261020_upgrade_all.sql`](20261020_upgrade_all.sql) | 尚未做分类升级的数据库，一次完成分类及项目信息升级 | 仅一次，与下面两份分步 SQL 二选一 |
| [`20261020_item_categories.sql`](20261020_item_categories.sql) | 仅做分类升级 | 仅一次 |
| [`20261020_project_info.sql`](20261020_project_info.sql) | 已完成分类升级，仅增加项目资料 | 仅一次 |
| [`20261021_default_office_category.sql`](20261021_default_office_category.sql) | 已完成分类及项目资料升级，修复物品分类关联、历史领用及归还空分类；无新增表或字段 | 支持；保留已有明确分类、库存、项目资料及规则 |
| [`20261021_sync_record_categories.sql`](20261021_sync_record_categories.sql) | 按物品 ID 对齐关联的领用分类，归还分类通过原领用记录同步；无结构变更 | 支持；只更新分类，不推测手工记录关联 |
| [`20261020_verify.sql`](20261020_verify.sql) | 升级后结构、关联、配置及长度检查，只读 | 支持；先完成升级 |

### 使用 Python 工具升级（推荐）

只依赖 Python 标准库，不需要 Flask 或安装 SQLite 命令行。下面命令均在项目根目录执行，`--database` 可以换成其他环境的数据库绝对路径。

```powershell
# 只读检查，不改库、不备份；输出缺少的字段、索引和升级标记。
python db_migrations/upgrade.py --database "data/database.sqlite" --check

# 停止目标系统服务后执行升级。自动备份到目标数据库旁的 backups 目录。
python db_migrations/upgrade.py --database "data/database.sqlite"

# 也可以指定备份目录。
python db_migrations/upgrade.py --database "D:\部署目录\data\database.sqlite" --backup-dir "D:\数据库备份"

# 完成后再次检查，needs_upgrade 应为 false。
python db_migrations/upgrade.py --database "data/database.sqlite" --check
```

执行结果：`status=upgraded` 表示升级成功并输出备份路径；`status=already_current` 表示已是当前版本，不再写入数据库或创建新备份。`--check` 的状态为 `check_only`，通过 `needs_upgrade` 查看是否需要升级。异常返回非零退出码和错误原因。

工具会检查基础表、已存在字段的类型、数据库完整性及外键；不会因为路径写错创建空数据库。遇到部分字段已存在时，仅补缺失字段并保留原值。事务失败会回滚本次结构和数据修改，升级前备份保留。独立升级工具需保留整个 db_migrations 目录；应用启动不依赖此目录，内置的自动升级逻辑与独立 SQL 保持一致。

升级先补齐空分类，再按物品 ID 将关联的领用记录分类更新为该物品当前分类，归还记录通过原领用记录同步；未关联物品的手工记录保留原分类。物品缺分类时归入办公用品，已有有效分类关联或非空旧分类名称予以保留并补齐关联。已有分类配置、项目资料、必填规则和库存不重置，历史记录不要求补填项目资料。数据库字段为 `TEXT`，长度由应用校验：项目编码 100 字符、项目名称 200 字符、项目经理 100 字符；不会截断已有值。

### 使用合并 SQL

仅适用于 **尚无 `items.category_id`，且尚无项目资料五个字段** 的数据库。先停服务并备份，然后执行：

```powershell
sqlite3 -bail data/database.sqlite ".read db_migrations/20261020_upgrade_all.sql"
sqlite3 -bail data/database.sqlite ".read db_migrations/20261021_default_office_category.sql"
sqlite3 -bail data/database.sqlite ".read db_migrations/20261021_sync_record_categories.sql"
sqlite3 -bail data/database.sqlite ".read db_migrations/20261020_verify.sql"
```

已完成分类升级时只执行项目资料增量脚本；已全部升级或有部分新增字段时使用 Python 工具。不要在同一数据库上同时执行合并 SQL 和两份分步 SQL。直接使用 GUI 执行 SQL 时须遇错停止，并在同一连接执行 `ROLLBACK;`；命令行 `-bail` 退出会回滚未提交事务。

### 回退与验证

升级失败时，Python 工具会自动回滚，不需要再次覆盖数据库。若升级成功后需要退回旧版本，先停止所有连接数据库的服务，保留当前库，再将输出的备份库恢复到原路径，并配合原版本代码使用。服务启动后产生的新业务资料不会存在于升级前的备份中。

检查脚本应得到：完整性 `ok`、无无效外键、四个升级标记存在、无缺失或不一致的物品分类，领用及归还的空分类数量为 0，关联物品的领用和归还分类无差异。升级前后历史记录数量应一致；已有开关及项目资料保留。首次添加项目字段时，旧资料为空、必填开关为 0。

## 2026-10-21 - 领用与归还分类同步

- 独立脚本：[`20261021_sync_record_categories.sql`](20261021_sync_record_categories.sql)，适用于已完成分类、项目信息和默认办公用品升级的数据库，无新增表、字段或索引。
- 推荐停止服务后执行 `python db_migrations/upgrade.py --database "data/database.sqlite"`，工具先备份，再在事务中同步。已完成的数据迁移不会因补做本次升级而再次执行。
- 已完成前置升级的环境也可直接执行 `sqlite3 -bail data/database.sqlite ".read db_migrations/20261021_sync_record_categories.sql"`。可重复执行；随后运行只读核对 SQL，分类差异应返回空结果。
- 通过 `records.item_id` 关联现有物品分类，归还记录通过 `return_records.record_id` 跟随原领用记录；没有关联物品或原物品已删除的记录保留原分类。不根据名称做模糊或同名自动匹配。
- 已归还、已丢失记录也同步分类，数量、库存、归还状态、项目字段、历史必填标记和原记录修改时间不变。历史项目资料不要求补填。
- 程序缺少 `sync_record_categories_v1` 标记时执行相同 SQL；手动 SQL 或升级工具完成后，启动不重复同步。后续物品分类修改和分类改名通过业务事务自动同步。
- 以下旧版本说明记录当时的升级行为；当前关联记录的分类以本节同步规则为准。

## 2026-10-21 - 默认办公用品与手工记录

- 本次无新增表、字段或索引，提供独立数据修复脚本 [`20261021_default_office_category.sql`](20261021_default_office_category.sql)。适用于已有分类及项目信息字段的业务库。
- 停止服务并备份后，执行 `python db_migrations/upgrade.py --database "data/database.sqlite"`；工具自动备份并在事务中修复数据。已有其他环境的部署脚本也可直接执行该 SQL，可重复执行。
- 程序 `init_db()` 在缺少 `default_office_category_v1` 标记时执行相同 SQL；手动执行 SQL 后再启动程序不会重复修复。部署前仍须先备份数据库。
- 使用 SQL 时：`sqlite3 -bail data/database.sqlite ".read db_migrations/20261021_default_office_category.sql"`，再执行只读核对脚本；确认空分类为 0、数量及库存与备份一致。
- 手工填写、匹配不到物品的新增领用记录保存分类“办公用品”，`item_id` 为空，不创建物品、不扣库存、不生成归还要求。项目必填由办公用品分类配置决定。
- 后续创建同名物品不会在重启时自动关联旧手工记录；在记录编辑页明确改为已有物品时，执行该物品的库存、分类和项目规则。已有已归还/丢失记录继续按原规则禁止直接修改。
- 默认办公用品不存在时，新的默认登记会按需创建“办公用品”分类，项目必填初始关闭；已有分类及配置保留。

## 2026-10-20 - 分类领用项目信息

- 独立脚本：[`20261020_project_info.sql`](20261020_project_info.sql)。适用于已完成分类升级、尚未增加项目信息字段的数据库。
- `categories` 新增 `project_info_required`，所有已有分类默认关闭。管理员在“物品管理 → 分类管理”中勾选后保存。
- `records` 新增 `project_code`、`project_name`、`project_manager` 和 `project_info_required`，保存项目资料与当时的必填规则。
- 历史记录三个文本字段默认为空、必填标记为 0；不回填、不修改原有业务数据。归还记录通过 `record_id` 关联读取，无新增字段。
- 升级顺序：旧分类脚本 `20261020_item_categories.sql`（仅未做分类升级时）→ 本次 `20261020_project_info.sql` → 启动新程序。也可直接调用 `init_db()` 自动升级全部结构，之后不再执行这两个 SQL。

### 项目信息手动升级

1. 停止服务并备份目标数据库。先检查 `PRAGMA table_info(categories);` 和 `PRAGMA table_info(records);`，确认上述五个字段均不存在。若已自动升级，跳过 SQL；若只有部分字段存在，先排查未完成的升级，不要直接执行整份脚本。
2. 在项目根目录执行（需安装 SQLite 命令行），或使用 SQLiteStudio / DB Browser for SQLite 打开目标数据库执行同一脚本：

   ```powershell
   sqlite3 -bail data/database.sqlite ".read db_migrations/20261020_project_info.sql"
   ```

3. 脚本是一次性执行，SQLite 不支持 `ADD COLUMN IF NOT EXISTS`。GUI 遇到错误时立即停止，在同一连接执行 `ROLLBACK;`；命令行 `-bail` 会退出并回滚未提交事务。
4. 执行以下核对 SQL，再启动服务。程序识别同一 `item_project_info_v1` 标记，保留已维护的分类配置。

```sql
PRAGMA table_info(categories);
PRAGMA table_info(records);
PRAGMA foreign_key_check;
PRAGMA integrity_check;

SELECT id, name, project_info_required FROM categories ORDER BY id;
SELECT id, project_code, project_name, project_manager, project_info_required
FROM records ORDER BY id;
SELECT name FROM app_migrations WHERE name = 'item_project_info_v1';
```

升级后：外键检查为空、完整性检查为 `ok`、升级标记存在；未进行业务操作时所有分类和旧记录的必填标记均为 0，旧记录的项目文本均为空。

## 2026-10-20 - 物品分类

- 独立升级脚本：[`20261020_item_categories.sql`](20261020_item_categories.sql)。也可由 `app.py` 的 `init_db()` 自动升级，二者使用相同升级标记。
- 新增 `categories` 表、`items.category_id` 外键和索引，以及 `app_migrations` 升级标记。
- 首次初始化办公用品、伴手礼、宣传册；旧物品非空分类保留并登记，空分类归入办公用品。
- 保留历史领用和归还记录的 `item_category`，不根据当前物品分类补写历史。
- 默认分类只生成一次；重启不会恢复管理员删除或改名的分类。
- 升级前先备份 `data/database.sqlite`；若通过导入 Flask 应用启动，请在启动服务前调用 `init_db()`。

### 手动升级步骤

1. 停止服务，备份目标数据库。脚本用于已有 `items.category`、尚无 `items.category_id` 的数据库，不是空库的完整建库脚本。
2. 检查物品表结构：`PRAGMA table_info(items);`。如果已经有 `category_id`，不要重复执行本 SQL；已自动升级的本地测试库属于这种情况。
3. 用 SQLiteStudio / DB Browser for SQLite 打开目标库，执行脚本；也可在项目根目录通过 SQLite 命令行运行：

   ```powershell
   sqlite3 -bail data/database.sqlite ".read db_migrations/20261020_item_categories.sql"
   ```

4. 执行下方核对 SQL，然后启动新版本服务。脚本已写入 `item_categories_v1` 标记，程序不会再次初始化分类。

如果发生执行错误，停止继续执行，并对同一连接执行 `ROLLBACK;`；SQLite 命令行使用 `-bail` 后会退出，未提交事务会自动回滚。

```sql
-- 两项检查均应返回空结果。
PRAGMA foreign_key_check;
SELECT id, name FROM items WHERE category_id IS NULL;

-- 查看分类及物品数量。
SELECT c.id, c.name, COUNT(i.id) AS item_count
FROM categories c
LEFT JOIN items i ON i.category_id = c.id
GROUP BY c.id
ORDER BY c.id;

-- 应返回 item_categories_v1。
SELECT name FROM app_migrations WHERE name = 'item_categories_v1';
```

若是更早的版本，可直接使用新程序的 `init_db()` 自动完成全部升级，之后不再执行本 SQL。选择全程手动升级时，请先按更早版本脚本的适用条件逐项补齐旧结构，避免重复添加字段，再执行本次脚本。

## 2026-08-27

- `20260827_old_db_upgrade.sql`
- 作用：旧数据库一次性升级总脚本，已按正确顺序合并库存/归还结构补丁和库存预警值补丁。
- 使用：确认数据库为旧版本且尚未执行下面两个单独脚本时，直接执行此总脚本即可。
- 注意：总脚本与单独脚本不能重复执行，否则 `ALTER TABLE ... ADD COLUMN` 会提示字段已存在。

- `20260827_inventory_return.sql`
- 作用：为库存维护、归还二维码、归还记录增加增量字段和新表。
- 说明：这是旧数据库的一次性升级脚本，正式运行后应用启动时也会自动做同样的 schema 补丁。

- `20260827_inventory_warning.sql`
- 作用：为库存维护增加预警值字段 `warn_qty`。

## 2026-08-27 - 补充

- 库存维护列表现在按“启用库存管理”的物品优先排序。
- 头部卡片新增“预警提示”，用于显示低于预警值的物品数量和补货提醒。
