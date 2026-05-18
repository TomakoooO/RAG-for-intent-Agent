"""按知识包构造 Prompt 的模板。"""

from knowledge.assumptions import get_default_assumptions
from knowledge.products import get_product_catalog
from knowledge.policies import get_policy_bundle
from knowledge.formulas import get_formula_texts


def build_default_assumption_prompt() -> str:
    assumptions = get_default_assumptions()
    return (
        "默认假设：\n"
        f"- 通胀率：{assumptions['default_inflation_rate']:.0%}\n"
        f"- 默认投资回报率：{assumptions['default_invest_return_rate']:.0%}\n"
        f"- 预期寿命：{assumptions['default_life_expectancy']} 岁\n"
        f"- 当前日期：{assumptions['current_date']}\n"
        f"- 默认身份：{assumptions['default_identity']}\n"
        f"- 口径：不考虑退休后养老金调整；{assumptions['rounding_rule_text']}"
    )


def build_product_catalog_prompt() -> str:
    catalog = get_product_catalog()
    lines = ["产品库："]
    for name, info in catalog.items():
        lines.append(
            f"- {name}：风险等级 {','.join(info['risk_levels'])}，展示收益 {info['display_yield']}，"
            f"比赛计算收益率 {info['calc_rate']:.2%}，期限 {info['term']}"
        )
    return "\n".join(lines)


def build_policy_prompt() -> str:
    bundle = get_policy_bundle()
    return (
        "政策规则：\n"
        f"- 延迟退休规则：{bundle['retirement_policy']}\n"
        f"- 风险等级可投产品：{bundle['risk_product_rule']}\n"
        f"- 上下文规则：{bundle['context_rules']}"
    )


def build_formula_prompt() -> str:
    formulas = get_formula_texts()
    return (
        "公式说明：\n"
        f"- 退休月支出：{formulas['retire_expense']}\n"
        f"- 养老金缺口：{formulas['pension_gap']}\n"
        f"- 储蓄终值：{formulas['savings_fv']}\n"
        f"- 分段通胀：{formulas['segmented_inflation']}"
    )


KNOWLEDGE_BUILDERS = {
    "default_assumptions": build_default_assumption_prompt,
    "product_catalog": build_product_catalog_prompt,
    "retirement_policy": build_policy_prompt,
    "allocation_rules": build_policy_prompt,
    "behavior_rules": build_policy_prompt,
    "inflation_formula": build_formula_prompt,
    "gap_formula": build_formula_prompt,
}


def build_knowledge_prompt(knowledge_keys: list[str]) -> str:
    """
    根据规划器输出的 knowledge key 列表，拼接最小知识注入内容。
    """
    parts = []
    for key in knowledge_keys or []:
        builder = KNOWLEDGE_BUILDERS.get(key)
        if builder:
            parts.append(f"[{key}]\n{builder()}")
    return "\n\n".join(parts)


def get_available_knowledge_keys() -> list[str]:
    return list(KNOWLEDGE_BUILDERS.keys())
