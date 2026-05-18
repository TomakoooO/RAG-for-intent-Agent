"""静态知识包：业务政策与规则说明。"""

RETIREMENT_POLICY = {
    "male": {
        "original_retire_age": 60,
        "delay_rule": "每4个月延迟1个月",
        "max_delay_months": 36,
        "final_retire_age": 63,
    },
    "female_cadre": {
        "original_retire_age": 55,
        "delay_rule": "每4个月延迟1个月",
        "max_delay_months": 36,
        "final_retire_age": 58,
    },
}

RISK_PRODUCT_RULE = {
    "R1": ["现金理财", "定期存款", "年金险"],
    "R2": ["现金理财", "定期存款", "年金险", "短债类产品"],
    "R3": ["现金理财", "定期存款", "年金险", "短债类产品", "固收+产品"],
    "R4": ["现金理财", "定期存款", "年金险", "短债类产品", "固收+产品", "权益类产品"],
    "R5": ["现金理财", "定期存款", "年金险", "短债类产品", "固收+产品", "权益类产品"],
}

CONTEXT_RULES = {
    "hypothesis_keywords": ["假如", "假设", "如果"],
    "view_keywords": ["认为", "想要", "预期"],
    "longevity_rule": "当预期寿命显著延长时，优先考虑年金险来对冲长寿风险。",
    "min_risk_rule": "先用主力产品满足养老最低资金需求，剩余部分配置现金理财与年金险。",
}


def get_policy_bundle() -> dict:
    """返回政策与规则集合。"""
    return {
        "retirement_policy": RETIREMENT_POLICY,
        "risk_product_rule": RISK_PRODUCT_RULE,
        "context_rules": CONTEXT_RULES,
    }
