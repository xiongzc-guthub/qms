"""业务定义和主数据共用编码池；不含单据、系统角色和菜单。"""

# 建议编码按业务对象区分；已存编码不因规则变动而改写。
KINDS = {
    'masterdata.materials': ('masterdata.Material', 'code', 'MAT'),
    'masterdata.personnel': ('masterdata.Personnel', 'code', 'PER'),
    'masterdata.suppliers': ('masterdata.Supplier', 'code', 'SUP'),
    'masterdata.categories': ('masterdata.MaterialCategory', 'code', 'MCT'),
    'quality.item-library': ('qc_item.QcItemLibrary', 'code', 'ITEM'),
    'quality.defect-categories': ('qc_defect.DefectCategory', 'code', 'DCT'),
    'quality.defect-reasons': ('qc_defect.DefectReason', 'code', 'DEF'),
    'quality.legacy-categories': ('qc_plan.PlanCategory', 'code', 'PLC'),
    'quality.legacy-plans': ('qc_plan.QcPlan', 'plan_no', 'QP'),
    'definitions.categories': ('qc_config.InspectionCategory', 'code', 'ICT'),
    'definitions.check-methods': ('qc_config.CheckMethod', 'code', 'CM'),
    'definitions.scrap-attributes': ('qc_config.ScrapAttribute', 'code', 'SA'),
    'definitions.scrap-types': ('qc_config.ScrapType', 'code', 'ST'),
    'definitions.processes': ('qc_config.ProcessStep', 'code', 'PROC'),
    'definitions.process-scrap-rules': ('qc_config.ProcessScrapRule', 'code', 'PSR'),
    'iqc.content-groups': ('qc_iqc.IqcContentGroup', 'code', 'ICG'),
    'iqc.contents': ('qc_iqc.IqcContent', 'code', 'IQC'),
    'iqc.sampling-ratios': ('qc_iqc.IqcSamplingRatio', 'code', 'ISR'),
    'iqc.material-attributes': ('qc_iqc.IqcMaterialAttribute', 'code', 'IMA'),
    'pqc.contents': ('qc_pqc.PqcInspectionContent', 'code', 'PQC'),
    'pqc.category-settings': ('qc_pqc.PqcCategorySetting', 'code', 'PCS'),
    'pqc.control-plans': ('qc_pqc.PqcControlPlan', 'code', 'PCP'),
}
MODELS = {model.lower(): (kind, field) for kind, (model, field, _) in KINDS.items()}
