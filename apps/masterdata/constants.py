"""物料主数据的枚举常量。

为什么物料类型单独定义而不是用分类代替：
物料类型决定业务规则（原料要做 IQC、成品要做 OQC、辅料通常免检），
分类决定业务归属（光学元件、结构件）。两者正交，不能合并。
"""

# 物料类型
MATERIAL_TYPE_CHOICES = (
    ("RAW", "原材料"),
    ("SEMI", "半成品"),
    ("FINISHED", "成品"),
    ("AUX", "辅料"),
    ("PACKING", "包材"),
)
MATERIAL_TYPE_LABELS = dict(MATERIAL_TYPE_CHOICES)

# 物料状态
MATERIAL_STATUS_CHOICES = (
    ("DRAFT", "草稿"),
    ("ENABLED", "启用"),
    ("DISABLED", "停用"),
)

# 编码前缀：按类型自动生成时使用
CODE_PREFIX = {
    "RAW": "MAT",
    "SEMI": "SEM",
    "FINISHED": "FG",
    "AUX": "AUX",
    "PACKING": "PKG",
}

# 计量单位常用值，前端作为下拉候选，仍允许自由填写
UNIT_OPTIONS = [
    "Pcs", "片", "个", "只", "套", "卷", "米", "kg", "g", "L", "mL", "张", "盒",
]
