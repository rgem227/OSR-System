# 办公用品领用系统 - Flask + SQLite 版

全新开发的管理系统，保留原 Node.js 版全部功能，界面全新美化，完全响应式（手机扫码直用）。

## 技术栈

| 组件 | 技术 |
|-----|------|
| 后端框架 | Python 3 + Flask 3.x |
| 数据库 | SQLite（文件型，开箱即用） |
| 前端 | 原生 HTML5 + CSS3 + JavaScript（无框架依赖） |
| 二维码 | QRCode.js（CDN 引入） |
| 服务器 | 任意 Python 环境（Windows / Linux / macOS） |

## 目录结构

```
办公用品领用系统Flask/
├── app.py                    # Flask 主程序（路由 + API + 数据库初始化）
├── start.bat                 # Windows 快速启动脚本
├── templates/
│   ├── admin.html            # 管理后台（统计 / 记录查询 / 物品 / 部门管理）
│   ├── index.html            # 员工领用页面（手机自适应）
│   └── records_manage.html   # 领用记录管理（编辑 / 删除）
├── data/                     # SQLite 数据库目录（运行后自动创建）
├── exports/                  # 导出文件目录（运行后自动创建）
└── README.md
```

## 页面与访问地址

| 页面 | 路径 | 说明 |
|-----|------|------|
| 管理后台 | `/` | 默认首页，顶部统计卡片 + 领用记录查询 + 物品/部门管理 |
| 员工领用页 | `/apply` | 二维码扫描地址，手机端填写领用申请 |
| 记录管理页 | `/records_manage` | 独立页面，支持编辑和删除历史记录 |

**局域网访问：** 将 `localhost` 替换为电脑局域网 IP（如 `http://192.168.48.151:5000/`）

## 功能清单

| 模块 | 功能 |
|-----|------|
| 领用提交 | 日期 / 品名（必填）/ 数量（必填）/ 单位 / 部门 / 领用人（必填）/ 备注 |
| 记录查询 | 按日期范围 + 品名 + 部门 + 领用人组合过滤 |
| 记录管理 | 独立页面，支持编辑和删除历史记录 |
| Excel 导出 | UTF-8 BOM CSV 格式，Excel 打开中文正常，支持日期+部门筛选 |
| 物品管理 | 添加 / 修改（弹窗）/ 删除，预置 16 种常用物品 |
| 部门管理 | 添加 / 修改（弹窗）/ 删除，预置 19 个部门 |
| 统计面板 | 实时显示总记录数 / 今日提交 / 本月提交 |
| 二维码 | 管理后台展示领用页二维码，支持打印和下载 |
| 响应式 | 手机 / 平板 / PC 全部自适应 |

## 快速启动

### 方式一：直接运行

```bash
pip install flask
python app.py
```

### 方式二：使用启动脚本（Windows）

双击运行 `start.bat` 即可。

服务启动后访问：
- 管理后台 → `http://localhost:5000/`
- 员工领用页（二维码扫描地址）→ `http://localhost:5000/apply`
- 记录管理 → `http://localhost:5000/records_manage`

> ⚠️ 开发模式 `debug=True`，请勿直接用于生产环境。

### 生产部署建议

**Gunicorn（推荐）：**
```bash
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

**Windows + IIS：** 使用 Helicon Zoo 或 Nginx 反向代理到 `http://localhost:5000`。

上线前将 `app.py` 中 `debug=True` 改为 `debug=False`。

## API 接口文档

### 领用记录 `/api/records`

| 方法 | 路径 | 说明 |
|-----|------|------|
| GET | `/api/records` | 查询记录列表（支持筛选） |
| POST | `/api/records` | 提交新记录 |
| PATCH | `/api/records?id=` | 修改指定记录 |
| DELETE | `/api/records?id=` | 删除指定记录 |

**GET 查询参数：**

| 参数 | 说明 |
|-----|------|
| `start_date` | 开始日期，格式 `YYYY-MM-DD` |
| `end_date` | 结束日期，格式 `YYYY-MM-DD` |
| `item_name` | 品名关键词（模糊匹配） |
| `department` | 部门关键词（模糊匹配） |
| `person` | 领用人关键词（模糊匹配） |

**GET 响应示例：**
```json
[
  {
    "id": 1,
    "date": "2026-04-10",
    "item_name": "中性笔（黑色）",
    "quantity": 2,
    "unit": "支",
    "department": "市场营销中心",
    "person": "张三",
    "remark": "急用",
    "created_at": "2026-04-10 14:30:00"
  }
]
```

**POST 请求体：**
```json
{
  "date": "2026-04-10",
  "item_name": "中性笔（黑色）",
  "quantity": 2,
  "unit": "支",
  "department": "市场营销中心",
  "person": "张三",
  "remark": "急用"
}
```

**PATCH 请求体（所有字段可选，只传需要修改的）：**
```json
{
  "date": "2026-04-11",
  "item_name": "A4打印纸",
  "quantity": 5,
  "unit": "包",
  "department": "产品研发部",
  "person": "李四",
  "remark": ""
}
```

### 物品管理 `/api/items`

| 方法 | 路径 | 说明 |
|-----|------|------|
| GET | `/api/items` | 获取物品列表 |
| POST | `/api/items` | 添加物品 |
| PATCH | `/api/items?id=` | 修改物品名称 |
| DELETE | `/api/items?id=` | 删除物品 |

**POST / PATCH 请求体：**
```json
{ "name": "新物品名称" }
```

### 部门管理 `/api/departments`

| 方法 | 路径 | 说明 |
|-----|------|------|
| GET | `/api/departments` | 获取部门列表 |
| POST | `/api/departments` | 添加部门 |
| PATCH | `/api/departments?id=` | 修改部门名称 |
| DELETE | `/api/departments?id=` | 删除部门 |

**POST / PATCH 请求体：**
```json
{ "name": "新部门名称" }
```

### 统计 `/api/stats`

| 方法 | 路径 | 说明 |
|-----|------|------|
| GET | `/api/stats` | 获取统计数据 |

**响应示例：**
```json
{"total": 100, "today": 5, "month": 30}
```

### 导出 `/api/export`

| 方法 | 路径 | 说明 |
|-----|------|------|
| GET | `/api/export` | 导出 Excel（CSV 格式） |

**查询参数：** `start_date`、`end_date`、`department`（均为可选）

## 预置数据

首次运行（数据库为空）时自动初始化：

**常用物品（16种）**
中性笔（黑色）、中性笔（红色）、铅笔、橡皮、A4打印纸、笔记本、便利贴、文件夹、订书机、订书钉、回形针、长尾夹、剪刀、胶水、胶带、计算器

**部门（19个）**
市场营销中心、城市运营事业部、智慧基建事业部、运维事业部、泛政务行业部、呼叫中心业务部、融媒体运营业务部、城市更新业务部、大交通业务部、智慧医疗业务部、政法安全产品部、数据运营创新部、视觉创新部、智慧能源创新部、综合项目一部、综合项目四部、共享交付部、产品研发部、研究院(如如栈)

## 数据库表结构

```sql
-- 领用记录表
CREATE TABLE records (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    date       TEXT    NOT NULL,        -- 领用日期（YYYY-MM-DD）
    item_name  TEXT    NOT NULL,        -- 物品名称
    quantity   INTEGER NOT NULL,        -- 领用数量
    unit       TEXT,                    -- 单位（默认"个"）
    department TEXT,                    -- 部门
    person     TEXT    NOT NULL,        -- 领用人
    remark     TEXT,                    -- 备注
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 物品列表
CREATE TABLE items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,    -- 物品名称
    code       TEXT,                    -- 物品编码（预留字段）
    category   TEXT,                    -- 物品分类（预留字段）
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 部门列表
CREATE TABLE departments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,   -- 部门名称
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

## 文件说明

| 文件 | 说明 |
|-----|------|
| `app.py` | 主程序，包含全部路由、API 和数据库初始化逻辑 |
| `start.bat` | Windows 批处理启动脚本 |
| `data/` | SQLite 数据库文件存放目录（自动创建） |
| `exports/` | 导出 CSV 文件存放目录（自动创建） |
