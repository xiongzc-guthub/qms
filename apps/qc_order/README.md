# 过程检：后端验收与排障

## 1. 本阶段范围

待取样列表来自显式导入的 MES 离线快照，不会实时同步 MES。过程检只接收 `qualityType: 2`、`isQuality: 0` 的记录；不保存 MES 原文，不从来源推断送检数、单位或批号。取样时由检验员确认数量和单位，生成独立 QMS 检验单；样本录入及完结仅留在 QMS，不回写 MES。

## 2. 在隔离验收库操作

1. 由集成人员确认路由已挂载，且仅向授权角色授予菜单 `qc_process_sampling`（类型 `MENU`）。
2. 运行 `python manage.py migrate` 创建新表，并用 `python manage.py db_comments --app qc_order --check` 核对 PostgreSQL 的字段注释。
3. 用本地受控的 UTF-8 JSON 文件预检：`python manage.py import_process_sampling <本地文件>`。顶层是 `{"records": [...]}`；数组元素使用 MES 字段名。以下为虚构验收数据：

   ```json
   {"records":[{"id":901,"cardTaskId":100,"woId":610,"processId":62,"qualityType":2,"isQuality":0,"cardNumber":"TEST-CARD","productCode":"TEST-01","processName":"验收工序"}]}
   ```

4. 预检通过后，只在明确授权的库中运行 `python manage.py import_process_sampling <本地文件> --apply`。首次为“新增 1 条”，同一文件再次导入为“已有 1 条未覆盖”。相同来源键的完全相同记录在同一文件里折叠；同文件同键不同内容直接报错且整批不写入。
5. 以有权限的用户请求 `GET /api/v1/qc/process/sampling/?search=TEST-01&page=1&pageSize=30`：应返回 `data.records` 内的对应记录及 `data.total/current/pageSize`。详情为 `GET /api/v1/qc/process/sampling/{id}/`，其中 `id` 是列表返回的 QMS 本地主键，不是 `source_row_id`。无菜单权限应返回 403；通用列表、详情写入应返回 405，取样岗位仅可通过已授权的预览和确认动作建单。

## 3. 故障怎么查

| 现象 | 先检查 |
|---|---|
| 预检报第 N 条 | 按位置核对快照：`id`、`cardTaskId`、`woId`、`processId` 为正整数，类型/状态必须分别是整数 2/0；重复来源键内容须一致。不要把其他业务字段拿来补缺。 |
| 预检成功，页面还是空的 | 预检未访问数据库；确认授权人员是否在页面连接的同一验收库执行了 `--apply`，并清空搜索条件。 |
| 接口返回 401/403 | 检查登录是否有效、账号和关联人员是否启用，以及有效角色是否确有 `qc_process_sampling` 菜单，而不是同名按钮。 |
| 接口返回 404 或提示表不存在 | 先区分 URL 是否挂载与本地主键是否正确；再请集成人员在正确的验收库检查 `qc_order` 迁移。 |
| 写入失败已回滚 | 检查 QMS 验收库连接、建表迁移及数据库写权限；不要反复向运行库执行导入。 |

## 4. 回滚

未迁移时，撤销本应用新增代码并恢复原空壳模型；集成人员撤销访问入口与菜单即可。若隔离环境已迁移并有导入数据，先备份；优先关闭入口并保留表。只有确认可以删除该表与全部导入记录时，才在目标验收库回退 `qc_order` 至 `zero`，并按发布顺序回退外部接入代码。
