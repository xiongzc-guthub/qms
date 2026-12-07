"""质检方案的枚举常量。

命名与 MES 侧保持一致，便于后续对接时不产生映射歧义。
"""

# 检验方式：对应质检方案里的一行「检验方式」
METHOD_CHOICES = (
    ("FIRST", "首检（自检）"),
    ("PROCESS", "过程检"),
    ("PATROL", "巡检"),
    ("FINAL", "末检"),
    ("IN", "入库检"),
    ("OUT", "出库检"),
)
METHOD_LABELS = dict(METHOD_CHOICES)

# 检验标准
STANDARD_CHOICES = (
    ("FULL", "全检"),
    ("SAMPLE", "抽检"),
)

# 方案状态
PLAN_STATUS_CHOICES = (
    ("DRAFT", "草稿"),
    ("ENABLED", "启用"),
    ("DISABLED", "停用"),
)

# 首检触发条件的键。新增键必须同时改这里与前端表单，避免各写一份对不上
TRIGGER_KEYS = (
    "task_card_changed",
    "prod_date_changed",
    "operator_changed",
    "equipment_changed",
    "tool_changed",
    "after_equipment_repair",
    "material_batch_changed",
    "material_name",
    "material_code",
    "need_inspector_confirm",
    "block_report_before_first_check",
)

TRIGGER_LABELS = {
    "task_card_changed": "任务卡改变",
    "prod_date_changed": "生产日期改变",
    "operator_changed": "生产人员改变",
    "equipment_changed": "设备改变",
    "tool_changed": "工具改变",
    "after_equipment_repair": "设备维修后",
    "material_batch_changed": "原料批号改变",
    "material_name": "原料名称改变",
    "material_code": "原料编码改变",
    "need_inspector_confirm": "首检需质检员确认",
    "block_report_before_first_check": "首检后才允许报工",
    "rate": "首检抽检比例（预览版，便于将来扩展）",
}


def default_trigger_config():
    """新建方案时的默认触发条件：常用项默认勾选，两个强约束默认关闭。"""
    cfg = {k: False for k in TRIGGER_KEYS}
    cfg.update({
        "task_card_changed": True,
        "prod_date_changed": True,
        "operator_changed": True,
        "material_batch_changed": True,
        "need_inspector_confirm": True,
        "block_report_before_first_check": False,
    })
    return cfg
