import re


PRODUCT_NAMES = ["现金理财", "定期存款", "短债类产品", "固收 + 产品", "固收+产品", "权益类产品", "年金险"]
CHINESE_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def contains_any(text: str, keywords: list[str]) -> bool:
    return any(keyword in text for keyword in keywords)


def compact_text(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def chinese_to_number(text: str) -> float:
    if not text:
        return 0.0
    if text == "十":
        return 10.0
    total = 0
    section = 0
    number = 0
    unit_map = {"十": 10, "百": 100, "千": 1000, "万": 10000, "亿": 100000000}
    for char in text:
        if char in CHINESE_DIGITS:
            number = CHINESE_DIGITS[char]
            continue
        unit = unit_map.get(char)
        if not unit:
            continue
        if unit in {10000, 100000000}:
            section = (section + (number or 0)) * unit
            total += section
            section = 0
            number = 0
        else:
            section += (number or 1) * unit
            number = 0
    return float(total + section + number)


def parse_amount_token(token: str) -> float:
    token = (token or "").strip().replace(",", "")
    if not token:
        return 0.0

    numeric_match = re.fullmatch(r"(\d+(?:\.\d+)?)(万|亿)?", token)
    if numeric_match:
        base = float(numeric_match.group(1))
        unit = numeric_match.group(2)
        if unit == "万":
            return base * 10000
        if unit == "亿":
            return base * 100000000
        return base

    chinese_value = chinese_to_number(token)
    if chinese_value:
        return chinese_value
    return 0.0


def parse_ratio_token(token: str) -> float:
    token = (token or "").strip().replace(" ", "").replace("%", "")
    if token.startswith("百分之"):
        token = token[3:]
    if not token:
        return 0.0
    return parse_amount_token(token) / 100


def extract_target_amount(text: str) -> float:
    normalized = compact_text(text)
    patterns = [
        r"(?:多存|多攒|多积攒|多积累|增加|提高)([0-9零一二三四五六七八九十百千万亿两\.]+)(?:元)?",
        r"比(?:现在|目前|原来)(?:多存|多攒|多积攒|多积累)([0-9零一二三四五六七八九十百千万亿两\.]+)(?:元)?",
    ]
    for pattern in patterns:
        match = re.search(pattern, normalized)
        if match:
            amount = parse_amount_token(match.group(1))
            if amount > 0:
                return amount
    return 0.0


def extract_target_spec(text: str) -> dict:
    normalized = compact_text(text)
    entities = {}

    if "每月" in normalized:
        entities["saving_time_unit"] = "month"
    elif "每年" in normalized:
        entities["saving_time_unit"] = "year"

    amount = extract_target_amount(text)
    if amount > 0:
        entities["target_metric"] = "target_asset_delta"
        entities["target_delta_amount"] = amount

    if (
        contains_any(normalized, ["多存多少", "多攒多少", "多积攒多少", "多积累多少", "额外存多少", "额外多存多少"])
        and "target_metric" not in entities
    ):
        entities["target_metric"] = "retirement_goal_gap"

    if contains_any(normalized, ["达到刚才的要求", "达到这个要求", "达到该要求", "达成目标", "满足目标", "满足要求"]):
        entities["target_metric"] = entities.get("target_metric") or "retirement_goal_gap"

    return entities


def extract_assumption_overrides(question: str) -> dict:
    normalized = compact_text(question)
    entities = {}
    inflation_window_match = re.search(r"([0-9零一二三四五六七八九十百千万亿两\.]+)年后[^，。；？]*?通胀率", normalized)
    if inflation_window_match:
        entities["inflation_years"] = int(round(parse_amount_token(inflation_window_match.group(1))))
    m = re.search(r"通胀率(?:预测值)?(?:提升到|提高到|变成|变化为|调整为)?(\d+(?:\.\d+)?)%", normalized)
    if m:
        entities["new_inflation_rate"] = float(m.group(1)) / 100
    m = re.search(r"(?:预期寿命|寿命|人均寿命)(?:会)?(?:延长到|提高到|变成|调整为)?(\d+)岁", normalized)
    if m:
        entities["life_expectancy"] = int(m.group(1))
    m = re.search(
        r"消费水平(?:上升|提高|增加)(百分之[零一二三四五六七八九十百千万亿两\d\.]+|[零一二三四五六七八九十百千万亿两\d\.]+%)",
        normalized,
    )
    if m:
        entities["expense_growth_rate"] = parse_ratio_token(m.group(1))
    m = re.search(
        r"消费水平(?:下降|降低|减少)(百分之[零一二三四五六七八九十百千万亿两\d\.]+|[零一二三四五六七八九十百千万亿两\d\.]+%)",
        normalized,
    )
    if m:
        entities["expense_growth_rate"] = -parse_ratio_token(m.group(1))
    if "收益最大化" in normalized:
        entities["strategy"] = "收益最大化"
    elif "最小化风险波动" in normalized:
        entities["strategy"] = "最小化风险波动"
    entities.update(extract_target_spec(question))
    return entities


def inherit_entities_from_context(question: str, conversation_context: str, plan_result: dict) -> dict:
    if not conversation_context.strip():
        return plan_result

    normalized_question = question.replace(" ", "")
    if not contains_any(normalized_question, ["多存多少", "多攒多少", "多积攒多少", "多积累多少", "额外存多少", "达到刚才的要求", "达成目标", "满足目标"]):
        return plan_result

    entities = plan_result.get("entities", {})
    context_entities = extract_assumption_overrides(conversation_context)

    if (
        entities.get("target_metric") == "retirement_goal_gap"
        and context_entities.get("target_metric") == "target_asset_delta"
        and context_entities.get("target_delta_amount")
    ):
        entities["target_metric"] = "target_asset_delta"
        entities["target_delta_amount"] = context_entities["target_delta_amount"]

    for field in ["expense_growth_rate", "target_metric", "target_delta_amount", "saving_time_unit", "product_name", "life_expectancy"]:
        current_value = entities.get(field)
        if current_value in {"", 0, 0.0, None} and context_entities.get(field) not in {"", 0, 0.0, None}:
            entities[field] = context_entities[field]

    plan_result["entities"] = entities
    return plan_result


def apply_question_heuristics(
    question: str,
    plan_result: dict,
    conversation_context: str,
    add_default_knowledge,
):
    normalized_question = question.replace(" ", "")
    overrides = extract_assumption_overrides(question)
    entities = plan_result.get("entities", {})
    entities.update(overrides)
    if not entities.get("product_name"):
        for product_name in PRODUCT_NAMES:
            compact_product = product_name.replace(" ", "")
            if compact_product in normalized_question:
                entities["product_name"] = product_name.replace("固收+产品", "固收 + 产品")
                break
    plan_result["entities"] = entities
    plan_result = inherit_entities_from_context(question, conversation_context, plan_result)
    entities = plan_result.get("entities", {})

    if overrides:
        add_default_knowledge(plan_result, ["default_assumptions"])

    product_goal_assessment_question = (
        contains_any(
            normalized_question,
            ["能否达成目标", "能达成目标吗", "能否达标", "能达标吗", "如不能", "如何调整", "怎么调整", "不行的话怎么调整"],
        )
        and contains_any(
            normalized_question,
            ["退休后维持消费水平不下降", "维持消费水平不下降", "养老需求", "退休目标"],
        )
        and entities.get("product_name")
    )
    if product_goal_assessment_question:
        plan_result["intents"] = ["DB_Query_Base", "Math_Calculate", "Asset_Allocation"]
        plan_result["required_tools"] = ["assess_retirement_goal"]
        add_default_knowledge(plan_result, ["default_assumptions", "retirement_policy", "gap_formula", "product_catalog", "allocation_rules"])
        plan_result["execution_plan"] = [
            "查询客户基础信息",
            f"评估{entities['product_name']}方案是否达标",
            "如不达标给出调整建议",
        ]
        reason = plan_result.get("reason", "")
        suffix = "该问题属于产品情景达标评估题，需要结合基础信息、退休测算和配置规则，调用 assess_retirement_goal。"
        plan_result["reason"] = f"{reason} {suffix}".strip()
        plan_result["entities"] = entities
        return plan_result

    retirement_timing_keywords = [
        "距离退休还有多久",
        "距离退休还有多少",
        "退休还有多久",
        "退休还有多少",
        "多久退休",
        "何时退休",
    ]
    if contains_any(normalized_question, retirement_timing_keywords):
        intents = [intent for intent in plan_result.get("intents", []) if intent != "Unknown"]
        if "Math_Calculate" not in intents:
            intents.append("Math_Calculate")
        if "DB_Query_Base" in intents:
            intents = [intent for intent in intents if intent != "DB_Query_Base"]
        plan_result["intents"] = intents or ["Math_Calculate"]
        add_default_knowledge(plan_result, ["default_assumptions", "retirement_policy"])
        plan_result["required_tools"] = ["calc_retirement_info"]
        if not plan_result.get("execution_plan"):
            plan_result["execution_plan"] = ["读取客户年龄与性别", "按延迟退休政策计算距离退休时间"]
        reason = plan_result.get("reason", "")
        suffix = "该问题属于退休时间测算，必须结合延迟退休政策调用退休计算工具。"
        plan_result["reason"] = f"{reason} {suffix}".strip()

    if overrides.get("new_inflation_rate"):
        intents = [intent for intent in plan_result.get("intents", []) if intent != "Unknown"]
        if "Math_Calculate" not in intents:
            intents.append("Math_Calculate")
        plan_result["intents"] = intents or ["Math_Calculate"]
        if contains_any(normalized_question, ["最低需要积攒", "养老金缺口", "积攒多少钱"]):
            plan_result["required_tools"] = ["calc_pension_gap"]
        elif contains_any(normalized_question, ["每月需要支出", "支出多少钱", "刚退休时"]):
            plan_result["required_tools"] = ["calc_retire_expense"]

    extra_saving_question = contains_any(
        normalized_question,
        ["每年需要多存", "每月需要多存", "每年要多存", "每月要多存", "多存多少退休金", "额外存多少", "多积攒多少", "多积累多少"],
    )
    if extra_saving_question:
        intents = [intent for intent in plan_result.get("intents", []) if intent != "Unknown"]
        if "Math_Calculate" not in intents:
            intents.append("Math_Calculate")
        if "DB_Query_Base" in intents:
            intents = [intent for intent in intents if intent != "DB_Query_Base"]
        plan_result["intents"] = intents or ["Math_Calculate"]
        add_default_knowledge(plan_result, ["default_assumptions", "retirement_policy", "inflation_formula", "gap_formula"])
        plan_result["required_tools"] = ["calc_required_extra_saving"]
        if not entities.get("saving_time_unit"):
            entities["saving_time_unit"] = "year"
        if not entities.get("target_metric"):
            entities["target_metric"] = "retirement_goal_gap"
        plan_result["entities"] = entities
        if not plan_result.get("execution_plan"):
            plan_result["execution_plan"] = ["识别退休目标或目标增量", "计算当前计划与目标之间的差额", "反推出每期还需额外储蓄金额"]
        reason = plan_result.get("reason", "")
        suffix = "该问题属于目标反推型数值题，应调用额外储蓄测算工具，不能由模型直接猜测金额。"
        plan_result["reason"] = f"{reason} {suffix}".strip()

    return plan_result
