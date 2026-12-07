# QMS 质量管理系统（一期）

鲲游光电 QMS 一期，复刻 MES 质量模块的 PC 端功能。技术栈：Django 5.2 LTS + DRF + PostgreSQL 16 + Redis 8 + Celery 5 + Vue3 + Element Plus。

当前状态：W1 骨架完成（工程结构、登录、权限、菜单、前端框架与主题）。业务模型从 W2 起逐个实现。

配套文档（同目录上级）：

- `../QMS技术栈与架构设计v0.3-20261207.md` 技术栈与架构
- `../开源组件许可清单-20261207.md` 开源许可核查
- `../参考站UI风格规范-20261207.md` 前端视觉规范与验收指标

---

## 1 环境要求

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | 3.12（最低 3.10） | 当前开发机为 3.14，能跑但不在 Django 5.2 官方支持矩阵内 |
| PostgreSQL | 16 | 本机已装便携版，见 2.2；端口 5433（5432 被 Docker 占用） |
| Node.js | 20 LTS 或以上 | 前端构建 |
| Redis | 8.x | W7 联调周才真正需要，本地可先用 Celery eager 模式 |

---

## 2 后端启动

### 2.1 本机 PostgreSQL 位置与启停

本机装的是 PostgreSQL 16 便携版，不注册系统服务，也不占默认端口。

| 项 | 路径或命令 |
|---|---|
| 程序目录 | `C:\Users\zhicheng_xiong\pgsql16` |
| 数据目录 | `C:\Users\zhicheng_xiong\pgdata16` |
| 端口 | 5433 |
| 启动 | 双击 `C:\Users\zhicheng_xiong\pgsql16\start-pg.cmd` |
| 停止 | 双击 `C:\Users\zhicheng_xiong\pgsql16\stop-pg.cmd` |
| 命令行连接 | `C:\Users\zhicheng_xiong\pgsql16\bin\psql.exe -h 127.0.0.1 -p 5433 -U qms -d qms` |

数据库与账号已建好：数据库 `qms`，用户 `qms`，密码见项目根目录 `.env`（该文件不进代码库）。

### 2.2 关于 SQLite（已废弃，不要再使用）

2026-12-07 起移除了 `QMS_DB=sqlite` 开关，工程只连 PostgreSQL。

原因：那个开关会静默连到工程根目录的 `db.sqlite3`。该文件是 W1 阶段做冒烟测试留下的空库，里面没有 W2 之后的任何表。一旦误用它启动，界面能打开但列表全是空的，看起来像代码坏了，实际是连错了库。原 `db.sqlite3` 已删除。

判断当前连的是哪个库，执行：

```powershell
.venv\Scripts\python.exe -c "import os,django;os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings.dev');django.setup();from django.conf import settings;print(settings.DATABASES['default']['ENGINE'])"
```

输出 `django.db.backends.postgresql` 才是正确状态。

### 2.3 首次安装依赖并从零建库

```powershell
cd qms
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# 编辑 .env：填写 QMS_SECRET_KEY 与 QMS_DB_PASSWORD
```

### 2.4 启动后端

先确认 PostgreSQL 已启动（见 2.1），然后：

```powershell
cd qms
.venv\Scripts\activate
python manage.py migrate
python manage.py init_demo
python manage.py runserver 127.0.0.1:8033
```

连接参数从 `.env` 读取，无需手工指定。端口用 8033，因为本机 8000 被 Docker 占用。若要新建库：

```sql
CREATE USER qms WITH PASSWORD '自行设置';
CREATE DATABASE qms OWNER qms ENCODING 'UTF8';
```

### 2.5 默认账号

`init_demo` 会创建 `admin / Admin@123456`，并在 admin 后台拥有超级权限。上线前必须改密码。

---

## 3 前端启动

```powershell
cd qms\frontend
npm install
npm run dev
```

浏览器打开 http://127.0.0.1:5173。

若后端不在 8000 端口（本机 8000 常被 Docker Desktop 占用）：

```powershell
$env:QMS_API_TARGET="http://127.0.0.1:8033"
npm run dev
```

---

## 4 常用命令

| 命令 | 用途 |
|---|---|
| `python manage.py init_demo` | 初始化部门、角色、菜单、管理员（可重复执行） |
| `python manage.py migrate` | 应用数据库迁移 |
| `python manage.py makemigrations` | 模型改动后生成迁移 |
| `python manage.py createsuperuser` | 另建管理账号 |
| `python manage.py spectacular --file schema.yml` | 导出 OpenAPI 描述 |
| `npm run build` | 前端类型检查并打包 |

接口文档：后端启动后访问 `/api/docs`（Swagger）或 `/api/schema`（YAML）。

---

## 5 目录结构

```
qms/
├── config/            Django 配置（settings 分 base/dev/prod）
├── apps/
│   ├── core/          用户、角色、菜单、部门、分页
│   ├── masterdata/    基础数据（空壳）
│   ├── qc_plan/       质检方案（空壳）
│   ├── qc_order/      质检单（空壳）
│   ├── qc_defect/     缺陷原因（空壳）
│   ├── qc_scrap/      报废（空壳）
│   ├── qc_problem/    质量问题（空壳）
│   ├── qc_audit/      QA 稽核（空壳）
│   ├── qc_warning/    预警（空壳）
│   └── integration/   MES 集成（Outbox、来件日志）
├── frontend/          Vue3 + Element Plus
└── requirements.txt
```

---

## 6 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `You don't have permission to access that port` | 端口被占用（本机 8000 被 Docker Desktop 占） | 换端口，如 8033，并设 `QMS_API_TARGET` |
| 登录一直失败，Network 里请求返回非 200 | 本机系统代理拦截 localhost | 关闭代理，或给浏览器加 `--no-proxy-server` |
| `Error loading psycopg2 or psycopg module` | 没装 psycopg 却走了 PostgreSQL 分支 | 装依赖，或设 `QMS_DB=sqlite` |
| 连接数据库报 Connection refused | PostgreSQL 没启动 | 双击 `C:\Users\zhicheng_xiong\pgsql16\start-pg.cmd` |
| 端口 5432 连不上 | 5432 被 Docker 占用，与 PostgreSQL 无关 | 改用 5433，`.env` 已配好 |
| npm 装完 vite 起不来，提示 esbuild 二进制缺失 | npm 11 默认不执行依赖 install 脚本 | `npm install-scripts approve esbuild` 后 `npm rebuild esbuild` |
| 构建报 `Access is denied`（esbuild 临时文件） | 系统 TEMP 不可写 | 把 `TEMP`/`TMP` 指向工程内目录 |
| 表格样式不生效 | 选择器写了后代选择器 | 见 `src/styles/theme.css` 注释，必须是 `.qms-table.el-table` 复合选择器 |

---

## 7 回滚

代码在 Git 仓库内，回滚按提交进行；本地未提交时直接删除 `qms` 目录即可恢复到零状态。文档类改动见上级目录各文件自身的说明。
---

## 8 一键启动脚本

| 脚本 | 作用 |
|---|---|
| `qms\start-all.cmd` | 启动 PostgreSQL（5433）、后端（8033）、前端（5173），并打开浏览器 |
| `qms\stop-all.cmd` | 停掉 5173 与 8033 上的进程，并停止 PostgreSQL |
| `frontend\dev-local.cmd` | 单独启动前端，日志写到 `frontend\.tmpbuild\dev.log` |

注意：这几个 `.cmd` 必须使用 CRLF 换行。用 LF 换行保存时 cmd.exe 会静默失效（不报错也不执行），这是本项目已经踩过的坑。
---

## 9 数据库注释规范

所有业务表必须有中文表注释与字段注释。原因：日常要通过 DBeaver、VSCode、psql 直接看库，没有注释看不懂字段含义。

### 9.1 写注释的方式

| 位置 | 做法 |
|---|---|
| 表注释 | 模型的 Meta 里写 `db_table_comment` |
| 字段注释 | 每个字段第一个参数写中文 verbose_name |
| 补充说明 | 字段含义不直观时加 help_text |

### 9.2 落库命令

Django 只会自动生成表注释，不会把 verbose_name 写成字段注释，所以每次 migrate 之后必须再跑：

```powershell
.venv\Scripts\python.exe manage.py db_comments
```

自检：

```powershell
.venv\Scripts\python.exe manage.py db_comments --check
```

输出「所有业务表的字段都有注释」才算合格。

### 9.3 为什么做成命令而不是迁移

迁移只能跑一次，模型里改了中文名后注释就跟不上；命令可重复执行，随时把注释刷新成最新。新加表也不需要再写额外迁移。