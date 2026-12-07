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
| PostgreSQL | 16 | 正式数据库。没装时可先用 SQLite 冒烟 |
| Node.js | 20 LTS 或以上 | 前端构建 |
| Redis | 8.x | W7 联调周才真正需要，本地可先用 Celery eager 模式 |

---

## 2 后端启动

### 2.1 SQLite 冒烟（不装 PostgreSQL 也能跑）

```powershell
cd qms
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
$env:QMS_DB="sqlite"
python manage.py migrate
python manage.py init_demo
python manage.py runserver 127.0.0.1:8000
```

### 2.2 PostgreSQL 正式

```powershell
copy .env.example .env
# 编辑 .env：QMS_DB=postgres，填写 QMS_DB_NAME / QMS_DB_USER / QMS_DB_PASSWORD
python manage.py migrate
python manage.py init_demo
python manage.py runserver 127.0.0.1:8000
```

数据库初始化 SQL（在 psql 里执行一次）：

```sql
CREATE USER qms WITH PASSWORD '自行设置';
CREATE DATABASE qms OWNER qms ENCODING 'UTF8';
```

### 2.3 默认账号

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
| npm 装完 vite 起不来，提示 esbuild 二进制缺失 | npm 11 默认不执行依赖 install 脚本 | `npm install-scripts approve esbuild` 后 `npm rebuild esbuild` |
| 构建报 `Access is denied`（esbuild 临时文件） | 系统 TEMP 不可写 | 把 `TEMP`/`TMP` 指向工程内目录 |
| 表格样式不生效 | 选择器写了后代选择器 | 见 `src/styles/theme.css` 注释，必须是 `.qms-table.el-table` 复合选择器 |

---

## 7 回滚

代码在 Git 仓库内，回滚按提交进行；本地未提交时直接删除 `qms` 目录即可恢复到零状态。文档类改动见上级目录各文件自身的说明。