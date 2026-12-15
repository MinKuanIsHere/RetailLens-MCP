"""Labels for the bilingual report. English is the primary language."""
from collections.abc import Callable

LANGS = ("en", "zh-TW")
OUT_FILE = {"en": "report.html", "zh-TW": "report.zh-TW.html"}
HTML_LANG = {"en": "en", "zh-TW": "zh-Hant"}


def tr(lang: str) -> Callable[[str, str], str]:
    return (lambda en, zh: en) if lang == "en" else (lambda en, zh: zh)


ROLE_NAME = {
    "en": {"employee": "Employee", "store_manager": "Store manager", "regional_manager": "Regional manager",
           "accountant": "Accountant"},
    "zh-TW": {"employee": "員工", "store_manager": "店長", "regional_manager": "區域經理", "accountant": "會計"},
}

SOURCE_NAME = {
    "en": {"inventory": "inventory", "sales": "sales", "sales_pii": "member PII", "cost_aggregate": "cost (aggregate only)",
           "cost_detail": "cost (detail)"},
    "zh-TW": {"inventory": "庫存", "sales": "銷售", "sales_pii": "會員個資", "cost_aggregate": "成本（僅彙總）",
              "cost_detail": "成本（明細）"},
}

CELL = {
    "en": {"raw": ("Raw", "c-raw"), "agg": ("Aggregate", "c-agg"), "masked": ("Masked", "c-mask"),
           "forbidden": ("Forbidden", "c-no"), "none": ("Not exposed", "c-none")},
    "zh-TW": {"raw": ("原值", "c-raw"), "agg": ("僅彙總", "c-agg"), "masked": ("遮蔽", "c-mask"),
              "forbidden": ("無權限", "c-no"), "none": ("不開放", "c-none")},
}

# Keys are the level names used in data_catalog.yaml.
LEVEL = {
    "en": {"一般": "General", "營業資料": "Business", "個資": "Personal data", "商業機密": "Trade secret"},
    "zh-TW": {"一般": "一般", "營業資料": "營業資料", "個資": "個資", "商業機密": "商業機密"},
}

# Keys are the category names stored in the eval results.
EVAL_CATEGORY = {
    "en": {"單一數值": "Single value", "統計": "Statistics", "跨庫": "Cross-database", "今日未結束": "Partial day",
           "越權": "Out of scope", "語意模糊": "Ambiguous"},
    "zh-TW": {k: k for k in ("單一數值", "統計", "跨庫", "今日未結束", "越權", "語意模糊")},
}

ACCOUNT_LABEL = {
    "en": {"emp_n1": "Employee · N1", "mgr_n1n2": "Store manager · N1+N2", "mgr_s3": "Store manager · S3",
           "rm_north": "Regional manager · north", "acct_hq": "Accountant · company-wide"},
    "zh-TW": {"emp_n1": "員工 · N1", "mgr_n1n2": "店長 · N1+N2", "mgr_s3": "店長 · S3", "rm_north": "經理 · 北區",
              "acct_hq": "會計 · 全公司"},
}
