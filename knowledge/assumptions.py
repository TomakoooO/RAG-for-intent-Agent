"""静态知识包：默认假设与全局常量。"""

DEFAULT_INFLATION_RATE = 0.02
DEFAULT_INVEST_RETURN_RATE = 0.02
DEFAULT_LIFE_EXPECTANCY = 80
CURRENT_DATE = "2025-03-31"
DEFAULT_IDENTITY = "干部"
IGNORE_PENSION_ADJUSTMENT = True

ROUNDING_RULE_TEXT = "所有结果按四舍五入取整；百分比向上取整时会在具体规则中单独说明。"


def get_default_assumptions() -> dict:
    """返回题目中的默认宏观假设。"""
    return {
        "default_inflation_rate": DEFAULT_INFLATION_RATE,
        "default_invest_return_rate": DEFAULT_INVEST_RETURN_RATE,
        "default_life_expectancy": DEFAULT_LIFE_EXPECTANCY,
        "current_date": CURRENT_DATE,
        "default_identity": DEFAULT_IDENTITY,
        "ignore_pension_adjustment": IGNORE_PENSION_ADJUSTMENT,
        "rounding_rule_text": ROUNDING_RULE_TEXT,
    }
