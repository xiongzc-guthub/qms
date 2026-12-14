# QMS 质量管理系统（一期）

上海鲲游光电 QMS 一期工程，复刻 MES 质量模块的 PC 端能力，并补齐本地主数据与对外接口。

| 项 | 内容 |
|---|---|
| 技术栈 | Django 5.2 LTS + DRF + PostgreSQL 16 + Vue 3 + Element Plus + Vite |
| 后端 | `127.0.0.1:8033`（本机 8000 被 Docker 占用） |
| 前端 | `127.0.0.1:5173` |
| 代码仓库 | 公司 GitLab `git@192.168.60.41:xiongzc/qms.git`（`origin` 另有 GitHub 镜像） |
| 当前状态 | 一期主体功能已实现：主数据、质检配置、七类检验作业、报废确认、PDA、系统管理与接口管理 |

配套文档在上级目录：

- `../QMS技术栈与架构设计v0.3-20261207.md` 技术栈与架构
- `../开源组件许可清单-20261207.md` 开源许可核查
- `../参考站UI风格规范-20261207.md` 前端视觉规范与验收指标
- 功能说明与验收明细写在思源笔记《QMS 功能说明与验收》，同级目录留 Markdown 镜像 `../QMS功能说明与验收.md`

---

## 1 功能范围

### 1.1 业务模块

| 模块 | 主要能力 | 后端 app |
|---|---|---|
| 基础数据 | 产品信息定义（含分类树）、供应商定义、人员定义、工序定义 | `masterdata` |
| 质检配置 | 质检方案与方案分类、检验项目库、检验类别、检查方法、报废属性、报废类型、工序报废关联、缺陷原因 | `qc_plan` `qc_item` `qc_config` `qc_defect` |
| 检验内容定义 | 来料检验内容、来料抽检比例、原材料检验属性；过程检验内容、检验类别配置、控制计划 | `qc_iqc` `qc_pqc` |
| 检验作业 | 来料（取样 + 质量检验）、过程检、完工检、末件检、发货检、移库检、销售退货检、生产退料检，各含登记／取样／检验三段 | `iqc_execution` `qc_order` |
| 报废确认 | 报废确认单与复判流转 | `qc_scrap` |
| PDA | 移动端来料取样与检验 | 前端 `views/pda` |
| 系统管理 | 用户管理、角色管理、菜单管理、接口管理 | `core` |

`qc_problem`、`qc_audit`、`qc_warning` 目前只有菜单与空壳，尚未建模型。

### 1.2 接口管理（`apps/integration`）

系统管理 → 接口管理，分三个功能：

| 功能 | 说明 |
|---|---|
| 接口配置 | 标准入站目录（可逐接口启停、维护统一鉴权）与出站配置（仅保存映射，不发送） |
| 接口调试 | 左侧接口树 + 右侧请求字段／请求参数／返回示例，可在线真实发送，失败原因与返回原文可见 |
| 接口监控 | 每个已启用接口一行，展示成功／失败次数与最近结果；行末「执行明细」可查每次执行的成败原因与本次传递字段 |

标准入站的技术约束：

- 统一鉴权：一套接口账号通过 `POST /api/v1/integration/inbound/token/` 换取 90 天有效、可撤销的 Bearer 令牌，所有标准入站接口共用；不用于登录 QMS 或访问管理接口。
- 基础数据四类接口：`masterdata/products|suppliers|personnel|processes/`，字段与对应表单逐项同序同名。
- 采购到货接收：`mes/purchase-arrivals/`，接收成功后进入来料待取样。
- 冲突保护：只更新本接口创建且受管字段未被本地修改的记录；重试按投递标识去重；冲突返回 409。
- 执行明细只回放业务字段，投递标识、来源标识、令牌与账号口令一律不回显。

---

## 2 环境要求

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | 3.12（最低 3.10） | 当前开发机为 3.14，能跑但不在 Django 5.2 官方支持矩阵内 |
| PostgreSQL | 16 | 本机装便携版，见 3.1；端口 5433（5432 被 Docker 占用） |
| Node.js | 20 LTS 或以上 | 前端构建 |
| Redis | 8.x | 依赖已装，当前未启用后台异步任务，按需再起 |

---

## 3 后端启动

### 3.1 本机 PostgreSQL 位置与启停

便携版，不注册系统服务，也不占默认端口。

| 项 | 路径或命令 |
|---|---|
| 程序目录 | `C:\Users\zhicheng_xiong\pgsql16` |
| 数据目录 | `C:\Users\zhicheng_xiong\pgdata16` |
| 端口 | 5433 |
| 启动 | 双击 `C:\Users\zhicheng_xiong\pgsql16\start-pg.cmd` |
| 停止 | 双击 `C:\Users\zhicheng_xiong\pgsql16\stop-pg.cmd` |
| 命令行连接 | `C:\Users\zhicheng_xiong\pgsql16\bin\psql.exe -h 127.0.0.1 -p 5433 -U qms -d qms` |

数据库与账号已建好：库 `qms`，用户 `qms`，密码见项目根目录 `.env`（不进代码库）。

### 3.2 关于 SQLite（已废弃，不要再使用）

2026-12-07 起移除了 `QMS_DB=sqlite` 开关，工程只连 PostgreSQL。

原因：那个开关会静默连到工程根目录的 `db.sqlite3`。该文件是早期冒烟测试留下的空库，里面没有后续任何表。一旦误用它启动，界面能打开但列表全是空的，看起来像代码坏了，实际是连错了库。原 `db.sqlite3` 已删除。

判断当前连的是哪个库：

```powershell
.venv\Scripts\python.exe -c "import os,django;os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings.dev');django.setup();from django.conf import settings;print(settings.DATABASES['default']['ENGINE'])"
```

输出 `django.db.backends.postgresql` 才是正确状态。

### 3.3 首次安装依赖

```powershell
cd qms
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# 编辑 .env：填写 QMS_SECRET_KEY 与 QMS_DB_PASSWORD
```

### 3.4 建库并启动

```powershell
.venv\Scripts\activate
python manage.py migrate
python manage.py db_comments
python manage.py init_demo
python manage.py runserver 127.0.0.1:8033
```

`init_demo` 会创建部门、角色、菜单与管理员账号 `admin / Admin@123456`，上线前必须改密码。连接参数从 `.env` 读取，无需手工指定。

新建库时先建角色与库：

```sql
CREATE USER qms WITH PASSWORD '自行设置';
CREATE DATABASE qms OWNER qms ENCODING 'UTF8';
```

---

## 4 前端启动

```powershell
cd qms\frontend
npm install
$env:QMS_API_TARGET="http://127.0.0.1:8033"
npm run dev
```

浏览器打开 http://127.0.0.1:5173。前端通过 `QMS_API_TARGET` 代理到后端，不设时默认 `http://127.0.0.1:8000`。

---

## 5 常用命令

### 5.1 后端

| 命令 | 用途 |
|---|---|
| `python manage.py migrate` | 应用数据库迁移 |
| `python manage.py makemigrations` | 模型改动后生成迁移 |
| `python manage.py db_comments` | 把中文表注释与字段注释落库（每次 migrate 后都要跑） |
| `python manage.py db_comments --check` | 注释自检，输出「所有业务表的字段都有注释」才算合格 |
| `python manage.py init_demo` | 初始化部门、角色、菜单、管理员（可重复执行） |
| `python manage.py create_inbound_service_actor` | 创建标准入站的服务账号 |
| `python manage.py spectacular --file schema.yml` | 导出 OpenAPI 描述 |

接口文档：后端启动后访问 `/api/docs`（Swagger）或 `/api/schema`（YAML）。

### 5.2 测试

测试库需 PostgreSQL。默认会新建 `test_<库名>`，因此数据库账号要有建库权限；没有时用隔离实例：

```powershell
$env:QMS_DB_NAME="qms"; $env:QMS_DB_HOST="127.0.0.1"; $env:QMS_DB_PORT="5433"
$env:QMS_DB_USER="qms"; $env:QMS_DB_PASSWORD="见 .env"
.venv\Scripts\python.exe manage.py test apps.integration apps.masterdata apps.core apps.qc_order --noinput
```

各 app 共 33 个测试文件；接口、主数据、核心与过程检四组最近一次实测 161 项全通过。测试用例只用虚构数据，不写日常库。

### 5.3 前端

| 命令 | 用途 |
|---|---|
| `npm run dev` | 开发服务器（5173） |
| `npm run build` | 类型检查并打包 |
| `npx vue-tsc --noEmit` | 只做类型检查 |

---

## 6 目录结构

```
qms/
├── config/                 Django 配置（settings 分 base/dev/prod）
├── apps/
│   ├── core/               用户、角色、菜单、部门、列设置、布局偏好
│   ├── business_codes/     业务编码统一分配
│   ├── masterdata/         产品、产品分类、供应商、人员、工序
│   ├── qc_config/          检验类别、检查方法、报废属性/类型、工序报废关联
│   ├── qc_iqc/             来料检验内容、抽检比例、原材料检验属性
│   ├── qc_pqc/             过程检验内容、检验类别配置、控制计划
│   ├── qc_item/            检验项目库
│   ├── qc_defect/          缺陷原因库
│   ├── qc_plan/            质检方案
│   ├── qc_order/           七类检验作业的登记、取样、检验与结果
│   ├── iqc_execution/      采购到货与来料检验执行、附件
│   ├── qc_scrap/           报废确认
│   ├── qc_problem/         质量问题（预留）
│   ├── qc_audit/           QA 稽核（预留）
│   ├── qc_warning/         预警（预留）
│   └── integration/        接口管理：标准入站、出站配置、接口监控
├── frontend/               Vue 3 + Element Plus（29 个页面组件，含 PDA 与占位页）
├── requirements.txt
├── start-all.cmd           一键启动 PostgreSQL + 后端 + 前端
└── stop-all.cmd            一键停止
```

---

## 7 一键启动脚本

| 脚本 | 作用 |
|---|---|
| `start-all.cmd` | 启动 PostgreSQL（5433）、后端（8033）、前端（5173），并打开浏览器 |
| `stop-all.cmd` | 停掉 5173 与 8033 上的进程，并停止 PostgreSQL |
| `frontend\dev-local.cmd` | 单独启动前端，日志写到 `frontend\.tmpbuild\dev.log` |

这几个 `.cmd` 必须使用 CRLF 换行。用 LF 换行保存时 cmd.exe 会静默失效（不报错也不执行），这是本项目踩过的坑。

---

## 8 数据库注释规范

所有业务表必须有中文表注释与字段注释。原因是日常要用 DBeaver、VSCode、psql 直接看库，没有注释看不懂字段含义。

| 位置 | 做法 |
|---|---|
| 表注释 | 模型的 Meta 里写 `db_table_comment` |
| 字段注释 | 每个字段第一个参数写中文 verbose_name |
| 补充说明 | 字段含义不直观时加 help_text |

Django 只会自动生成表注释，不会把 verbose_name 写成字段注释，所以每次 migrate 之后必须再跑 `manage.py db_comments`。做成命令而不是迁移，是因为迁移只跑一次、模型里改中文名后注释就跟不上，命令可重复执行。

---

## 9 协作约定

| 项 | 约定 |
|---|---|
| 提交 | 功能改动一并提交迁移、测试与前端；提交信息用中文，注明模块与影响 |
| 双仓库 | 每次提交同时推送到公司 GitLab（`gitlab`）与 GitHub（`origin`），只推一个算未完成，推完核对两边 `main` 指向同一提交 |
| 数据库 | 破坏性变更（删列、改枚举）先备份整库，再按「先重算派生数据、后删列」的顺序写迁移 |
| 接口 | 接口字段必须与对应表单和数据库列一致；改动接口要同步接口文档与思源功能说明 |
| 页面 | 列表页统一带列设置，偏好按账号存在服务端；页面不常驻教程式提示 |

---

## 10 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `You don't have permission to access that port` | 端口被占用（本机 8000 被 Docker Desktop 占） | 换端口，如 8033，并设 `QMS_API_TARGET` |
| 登录一直失败，Network 里请求返回非 200 | 本机系统代理拦截 localhost | 关闭代理，或给浏览器加 `--no-proxy-server` |
| 界面能开但列表全空 | 连到了空库（旧 `QMS_DB=sqlite` 残留） | 按 3.2 检查 ENGINE，确认为 PostgreSQL |
| 连接数据库报 Connection refused | PostgreSQL 没启动 | 双击 `C:\Users\zhicheng_xiong\pgsql16\start-pg.cmd` |
| 端口 5432 连不上 | 5432 被 Docker 占用，与 PostgreSQL 无关 | 改用 5433，`.env` 已配好 |
| 测试报 `permission denied to create database` | 数据库账号没有建库权限 | 用隔离实例，或给账号建库权限 |
| npm 装完 vite 起不来，提示 esbuild 二进制缺失 | npm 新版默认不执行依赖 install 脚本 | `npm install-scripts approve esbuild` 后 `npm rebuild esbuild` |
| 构建报 `Access is denied`（esbuild 临时文件） | 系统 TEMP 不可写 | 把 `TEMP`/`TMP` 指向工程内目录 |
| 表格样式不生效 | 选择器写了后代选择器 | 见 `src/styles/theme.css` 注释，必须是 `.qms-table.el-table` 复合选择器 |

---

## 11 回滚

代码在 Git 仓库内，回滚按提交进行：`git revert <提交>` 或 `git reset` 后重新推送。涉及删列等破坏性迁移的提交，回滚前先恢复对应备份库（备份文件为 `pg_dump` 的 `-Fc` 格式，用 `pg_restore` 还原）。