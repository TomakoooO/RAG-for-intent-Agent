import re


USER_ID_PATTERN = re.compile(r"[VT]\d{6}", re.IGNORECASE)
PRODUCT_NAMES = ["现金理财", "定期存款", "短债类产品", "固收+产品", "固收 + 产品", "权益类产品", "年金险"]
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


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", text or "").strip()


def extract_user_ids(text: str) -> list[str]:
    return [item.upper() for item in USER_ID_PATTERN.findall(text or "")]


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
    token = normalize_text(token).replace("%", "")
    if token.startswith("百分之"):
        token = token[3:]
    if not token:
        return 0.0
    return parse_amount_token(token) / 100


def detect_product_name(text: str) -> str:
    normalized = normalize_text(text)
    for product_name in PRODUCT_NAMES:
        if normalize_text(product_name) in normalized:
            return product_name.replace("固收 + 产品", "固收+产品")
    return ""


def extract_target_amount(text: str) -> float:
    normalized = normalize_text(text)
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


def extract_structured_view(text: str) -> dict:
    normalized = normalize_text(text)
    structured = {}

    user_ids = extract_user_ids(text)
    if user_ids:
        structured["user_id"] = user_ids[-1]

    if "收益最大化" in normalized:
        structured["strategy"] = "收益最大化"
    elif "最小化风险波动" in normalized:
        structured["strategy"] = "最小化风险波动"

    life_expectancy_match = re.search(r"(?:预期寿命|寿命|人均寿命)(?:会)?(?:延长到|提高到|变成|调整为)?(\d+)岁", normalized)
    if life_expectancy_match:
        structured["life_expectancy"] = int(life_expectancy_match.group(1))

    if "消费水平不下降" in normalized:
        structured["retirement_goal_mode"] = "maintain_purchase_power"
        structured["expense_growth_rate"] = 0.0

    up_match = re.search(
        r"消费水平(?:上升|提高|增加)(百分之[零一二三四五六七八九十百千万亿两\d\.]+|[零一二三四五六七八九十百千万亿两\d\.]+%)",
        normalized,
    )
    if up_match:
        structured["retirement_goal_mode"] = "expense_growth"
        structured["expense_growth_rate"] = parse_ratio_token(up_match.group(1))

    down_match = re.search(
        r"消费水平(?:下降|降低|减少)(百分之[零一二三四五六七八九十百千万亿两\d\.]+|[零一二三四五六七八九十百千万亿两\d\.]+%)",
        normalized,
    )
    if down_match:
        structured["retirement_goal_mode"] = "expense_growth"
        structured["expense_growth_rate"] = -parse_ratio_token(down_match.group(1))

    amount = extract_target_amount(text)
    if amount > 0:
        structured["target_metric"] = "target_asset_delta"
        structured["target_delta_amount"] = amount

    if "每年" in normalized:
        structured["saving_time_unit"] = "year"
    elif "每月" in normalized:
        structured["saving_time_unit"] = "month"

    if (
        any(keyword in normalized for keyword in ["多存多少", "多攒多少", "多积攒多少", "多积累多少", "额外存多少"])
        and "target_metric" not in structured
    ):
        structured["target_metric"] = "retirement_goal_gap"

    product_name = detect_product_name(text)
    if product_name:
        structured["product_name"] = product_name

    return structured


def build_view_summary(structured: dict, original_question: str) -> str:
    user_id = structured.get("user_id", "")
    prefix = f"客户 {user_id} " if user_id else "客户 "

    if structured.get("strategy"):
        return f"{prefix}想要{structured['strategy']}"

    if structured.get("retirement_goal_mode") == "maintain_purchase_power":
        return f"{prefix}想要退休后消费水平不下降"

    if "expense_growth_rate" in structured:
        rate = structured["expense_growth_rate"]
        percent = round(abs(rate) * 100)
        direction = "上升" if rate >= 0 else "下降"
        return f"{prefix}希望退休后消费水平比退休前{direction}{percent}%"

    if structured.get("target_metric") == "target_asset_delta" and structured.get("target_delta_amount"):
        amount = int(round(structured["target_delta_amount"]))
        return f"{prefix}希望退休时比当前计划多积累{amount}元"

    if structured.get("life_expectancy"):
        return f"{prefix}预期寿命为 {structured['life_expectancy']} 岁"

    product_name = structured.get("product_name")
    if product_name:
        return f"{prefix}关注{product_name}"

    return original_question.strip()
