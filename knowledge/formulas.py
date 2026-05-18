"""静态知识包：公式说明文本，用于 Prompt 注入。"""

FORMULA_TEXTS = {
    "retire_expense": "E_r = E_0 * (1 + i/12)^(n*12)，用于计算退休时月支出。",
    "pension_gap": "最低需积攒 = 退休后生活费现值 - 退休金现值。",
    "savings_fv": "退休时积累 = 当前资产终值 + 每月结余终值。",
    "segmented_inflation": "若通胀发生阶段变化，则按各阶段分别复利计算后相乘或分段折现。",
}


def get_formula_texts() -> dict:
    """返回公式说明文本。"""
    return FORMULA_TEXTS
