# 办公用品领用系统（Flask + SQLite）

一套面向公司内部的办公用品领用登记系统：员工扫码提交领用申请，后台实时查询、统计、导出 Excel，管理物品、库存、分类与部门，支持需要归还的物品扫码归还流程。

> 移动端扫码即用，PC / 平板 / 手机全端自适应；单文件 SQLite 数据库，开箱即用，无需额外安装数据库服务。
> 安装后不预置任何业务数据，只创建一个管理员账号，物品、部门、分类全部由管理员按需维护。

## 功能特性

| 模块 | 说明 |
|------|------|
| 管理员登录 | 管理后台与全部管理接口需登录；员工领用、归还页面无需登录 |
| 领用申请 | 手机扫码填写：日期、品名、数量、单位、部门、领用人、备注；支持手工填写未建档物品 |
| 归还流程 | 标记“需归还”的物品生成专属二维码，归还时扫码登记，支持归还 / 丢失结果 |
| 库存管理 | 按物品维护库存数量与预警值，低于预警值在列表和头部卡片提示，领用时自动校验并扣减 |
| 物品分类 | 支持新增、改名、删除空分类、批量调整分类；不预置任何默认分类 |
| 项目信息 | 可按分类开启“领用时必填项目信息”（项目编码 / 项目名称 / 项目经理） |
| 记录管理 | 独立页面编辑、删除历史记录，领用与归还记录分类随物品自动同步 |
| 多条件查询 | 日期范围、品名、分类、部门、领用人、项目关键词自由组合 |
| 分页 | 共用分页组件，默认每页 10 条，可选 20 / 30 / 50 / 100 / 200 条，支持跳页 |
| Excel 导出 | UTF-8 BOM 的 CSV，Excel 打开中文不乱码，导出内容与当前筛选条件一致 |
| 统计面板 | 实时显示总记录数、今日提交、本月提交 |
| 二维码 | 后台生成领用页二维码，支持打印与下载 |

## 技术栈

| 组件 | 技术 |
|------|------|
| 后端 | Python 3 + Flask 3.x |
| 数据库 | SQLite（文件型，随项目目录存放） |
| 前端 | 原生 HTML5 + CSS3 + JavaScript，无前端框架依赖 |
| 二维码 | QRCode.js（CDN 引入，需外网访问） |
| 部署 | Windows / Linux / macOS 任意 Python 环境 |

## 快速开始

### 环境要求

- Python 3.9 及以上（推荐 3.12+）
- Flask 3.x（依赖清单见 `requirements.txt`）

### 启动

```bash
pip install -r requirements.txt
python app.py
```

首次运行会自动创建 `data/database.sqlite`，并只写入一个管理员账号；**不会预置任何物品、部门或分类数据**。

需要运行浏览器回归测试时，再安装开发依赖：

```bash
pip install -r requirements-dev.txt
```

### 管理员账号

| 项目 | 说明 |
|------|------|
| 初始账号 | `admin` |
| 初始密码 | `admin123` |
| 初始账号创建条件 | 仅当数据库的管理员账号表为空时创建；创建后账号和密码哈希保存在数据库，程序重启不会重置密码 |
| 自定义初始账号 | 首次初始化前设置环境变量 `ADMIN_USERNAME` / `ADMIN_PASSWORD`；已有管理员账号时，这两个变量不会覆盖数据库中的账号或密码 |
| 修改密码 | 登录后在后台右上角“修改密码” |

> 默认初始密码为 `admin123`，仅在管理员账号表为空时使用。部署时建议在首次初始化前通过环境变量设置强密码，并在首次登录后及时修改；生产环境还应设置 `SECRET_KEY` 环境变量固定会话密钥。

Windows 下也可直接运行仓库内的启动脚本，均以脚本所在目录为工作目录，克隆到任意路径都能直接用：

- `start本机.bat`：前台启动
- `osms_start_minimized-1.bat`：最小化窗口启动
- `osms_restart.bat`：停止旧进程后重启

### 访问地址

| 页面 | 路径 | 登录 | 说明 |
|------|------|------|------|
| 登录页 | `/login` | — | 管理员登录入口 |
| 管理后台 | `/` | 需要 | 统计卡片、领用记录查询、物品 / 分类 / 部门管理 |
| 员工领用页 | `/apply` | 不需要 | 二维码扫描入口，手机端填写领用申请 |
| 记录管理 | `/records_manage` | 需要 | 独立页面，编辑与删除历史记录 |
| 物品归还 | `/return/<token>` | 不需要 | 需归还物品的专属二维码页面 |

服务启动后访问：

- 管理后台 → <http://localhost:5000/>（未登录会跳转 `/login`）
- 员工领用页 → <http://localhost:5000/apply>

**局域网访问：** 把 `localhost` 换成运行机器的局域网 IP，例如 `http://192.168.48.151:5000/`，手机连同一 Wi-Fi 即可扫码使用。

**端口调整：** 默认监听 `5000`，可通过环境变量 `APP_PORT` 或 `PORT` 覆盖，例如 `set APP_PORT=8080` 后再启动。

## 目录结构

```
办公用品领用系统Flask/
├── app.py                    # Flask 主程序（路由、API、数据库初始化与自动升级）
├── requirements.txt         # 运行环境依赖
├── requirements-dev.txt     # 开发与浏览器测试依赖
├── templates/                # 页面模板
│   ├── admin.html            # 管理后台
│   ├── index.html            # 员工领用页（手机自适应）
│   ├── records_manage.html   # 领用记录管理
│   ├── return.html           # 扫码归还页
│   └── login.html            # 管理员登录页
├── static/                   # 前端静态资源
│   ├── categories.js         # 分类相关交互
│   ├── pagination.js/.css    # 共用分页组件
├── db_migrations/            # 数据库升级脚本与升级说明
│   ├── README.md             # 各脚本适用版本、执行方式、核对方法
│   ├── upgrade.py            # 升级工具（备份 + 事务升级 + 核对）
│   └── *.sql                 # 独立升级脚本
├── tests/                    # 单元测试与浏览器回归脚本
├── data/                     # SQLite 数据库目录（运行后自动创建，不入库）
├── exports/                  # CSV 导出与测试截图目录（运行后自动创建，不入库）
├── CHANGELOG.md              # 变更记录
└── README.md
```

## 权限模型

| 范围 | 免登录 | 需要登录 |
|------|--------|----------|
| 页面 | `/apply`、`/return/<token>`、`/login` | `/`、`/records_manage` |
| 接口 | `GET /api/items`、`GET /api/categories`、`GET /api/departments`、`POST /api/records`、`GET/POST /api/returns/<token>` | 其余全部接口 |

登录态基于 Flask 会话 Cookie（HttpOnly + SameSite=Lax），未登录访问管理接口返回 `401 {"error": "请先登录"}`，未登录访问管理页面会跳转到 `/login`。

## 数据库与升级

数据库升级遵循“双轨制”：**程序启动时自动升级** 与 **`db_migrations/` 下的独立 SQL 脚本** 两者兼容、互不冲突。

- 新增表、字段或索引时，必须在 `db_migrations/` 同步提供独立 SQL 脚本。
- 各脚本的适用版本、执行方式、是否可重复执行及升级核对方法，见 [db_migrations/README.md](db_migrations/README.md)。
- 升级既有环境前务必先备份数据库，并先在临时副本上验证脚本。

推荐使用升级工具（自动备份、跳过已存在字段、失败回滚）：

```bash
# 只读检查
python db_migrations/upgrade.py --database "data/database.sqlite" --check

# 执行升级（先停服务）
python db_migrations/upgrade.py --database "data/database.sqlite"
```

> 升级会保留全部历史业务记录，仅补充结构，不删除或改写历史领用、归还数据。

## API 概览

| 方法 | 路径 | 登录 | 说明 |
|------|------|------|------|
| POST | `/api/login` | — | 管理员登录 |
| POST | `/api/logout` | 需要 | 退出登录 |
| GET | `/api/account` | 需要 | 当前登录账号信息 |
| POST | `/api/account/password` | 需要 | 修改密码 |
| GET / POST / PATCH / DELETE | `/api/records` | 查询、修改、删除需要 | 领用记录；提交领用免登录 |
| GET / POST / PATCH / DELETE | `/api/items` | 增删改需要 | 物品管理；查询免登录 |
| PATCH | `/api/items/batch-category` | 需要 | 批量调整物品分类 |
| GET / POST / PATCH / DELETE | `/api/categories` | 增删改需要 | 分类管理；查询免登录 |
| GET / POST / PATCH / DELETE | `/api/departments` | 增删改需要 | 部门管理；查询免登录 |
| GET / PATCH | `/api/return-records` | 需要 | 归还记录查询与状态更新 |
| GET / POST | `/api/returns/<token>` | — | 扫码归还登记 |
| GET | `/api/stats` | 需要 | 统计数据 |
| GET | `/api/export` | 需要 | 导出 CSV |
| GET | `/api/return-export` | 需要 | 导出归还记录 CSV |

## 测试

单元测试使用临时数据库，不会修改实际业务数据：

```bash
python -m unittest discover -s tests -v
```

浏览器回归脚本需额外安装 Playwright 与 Chromium，截图输出到 `exports/`：

```bash
pip install -r requirements-dev.txt
python -m playwright install chromium
python tests/browser_categories.py
python tests/browser_projects.py
python tests/browser_pagination.py
python tests/browser_manual_records.py
python tests/browser_category_sync.py
```

## 部署建议

```bash
pip install -r requirements.txt      # 非 Windows 平台会一并安装 gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

- 上线前请将 `app.py` 中的 `debug=True` 改为 `debug=False`。
- Windows + IIS 可使用 Helicon Zoo 或 Nginx 反向代理到 `http://localhost:5000`。
- 内网离线部署时，`admin.html` 中的 QRCode.js 走 CDN，需要替换为本地文件。
- 定期备份 `data/database.sqlite` 即可保全全部业务数据；`data/secret_key` 保存会话密钥，丢失后所有登录会话失效（不影响业务数据）。

## 使用注意

- 本系统面向内网使用，管理后台依赖管理员账号，请勿直接暴露到公网。
- `data/`、`exports/` 及 SQLite 文件已在 `.gitignore` 中排除，业务数据不会随仓库上传。
- 启动脚本已改为相对路径（以脚本所在目录为工作目录），依赖 `PATH` 中的 `python` 命令；若系统未配置，请自行安装 Python 并勾选 Add to PATH。
- 升级脚本 `db_migrations/20261020_item_categories.sql` 及合并脚本已调整为“不再预置默认分类”，与程序自动升级行为保持一致；已执行过旧脚本的数据库不受影响。

## 更新日志

版本与功能变更记录见 [CHANGELOG.md](CHANGELOG.md)。

## 许可

仅供内部办公使用。
