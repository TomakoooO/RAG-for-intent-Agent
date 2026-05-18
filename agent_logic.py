import os
import sys
import json
from math import isclose

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from calculate.user_info import get_user_base_info
from calculate.behavior import get_user_favorite_product
from calculate.retirement import calc_retirement
from calculate.finance import build_segmented_inflation_stages, calc_retire_expense, calc_pension_gap, calc_savings_fv
from calculate.allocation import PRODUCTS, build_min_risk_allocation_plan, get_allowed_products, get_max_return_product
from logger import get_logger

logger = get_logger("agent_logic")


def _fmt_int(value: float | int) -> str:
    return f"{int(round(value)):,}"


def _display_product_name(product_name: str) -> str:
    if product_name == "固收+产品":
        return "固收 + 产品"
    return product_name


def _rate_text(product_name: str) -> str:
    if product_name == "年金险":
        return "IRR 2.5%"
    return f"年化 {PRODUCTS[product_name]['return_rate'] * 100:g}%"


def _calc_retirement_breakdown(retire_expense: float, pension: float, retire_months: int, inflation_rate: float = 0.02, invest_return_rate: float = 0.02) -> tuple[float, float, float]:
    retire_expense = float(retire_expense)
    pension = float(pension)
    r_month = float(invest_return_rate) / 12
    i_month = float(inflation_rate) / 12

    q_e = (1 + i_month) / (1 + r_month)
    if isclose(q_e, 1.0, abs_tol=1e-9):
        total_need = retire_expense * retire_months
    else:
        total_need = retire_expense * (1 - q_e ** retire_months) / (1 - q_e)

    q_p = 1 / (1 + i_month)
    if isclose(q_p, 1.0, abs_tol=1e-9):
        pension_support = pension * retire_months
    else:
        pension_support = pension * (1 - q_p ** retire_months) / (1 - q_p)

    gap = total_need - pension_support
    return total_need, pension_support, gap


def _filter_memory_records(memory_records: list, user_id: str) -> list[dict]:
    filtered = []
    for item in memory_records or []:
        if not isinstance(item, dict):
            continue
        structured = item.get("structured_data", {}) or {}
        record_user = structured.get("user_id", "")
        if record_user and record_user != user_id:
            continue
        filtered.append(item)
    return filtered


def _merge_memory_preferences(memory_records: list[dict]) -> dict:
    merged = {}
    for item in memory_records:
        structured = item.get("structured_data", {}) or {}
        for field in [
            "strategy",
            "life_expectancy",
            "retirement_goal_mode",
            "expense_growth_rate",
            "target_metric",
            "target_delta_amount",
            "saving_time_unit",
            "product_name",
        ]:
            value = structured.get(field)
            if value not in {"", None}:
                merged[field] = value
    return merged


def _build_goal_text(user_info: dict, memory_preferences: dict, retire_expense: float) -> str:
    if memory_preferences.get("retirement_goal_mode") == "maintain_purchase_power":
        return f"维持退休后消费水平不下降，即每月可花费与当前 {user_info['Monthly_Expend']} 元购买力相同的金额"

    if "expense_growth_rate" in memory_preferences:
        rate = float(memory_preferences["expense_growth_rate"])
        percent = round(abs(rate) * 100)
        direction = "上升" if rate >= 0 else "下降"
        return (
            f"退休后每月消费水平较当前购买力{direction}{percent}%，"
            f"对应刚退休时月支出目标约为 {round(retire_expense)} 元"
        )

    if memory_preferences.get("target_metric") == "target_asset_delta" and memory_preferences.get("target_delta_amount"):
        amount = int(round(float(memory_preferences["target_delta_amount"])))
        return f"退休时在当前计划基础上额外多积累 {amount} 元"

    return f"维持退休后生活品质不下降，刚退休时每月支出目标约为 {round(retire_expense)} 元"


def _build_preference_text(favorite_prod: str, memory_preferences: dict) -> str:
    strategy = memory_preferences.get("strategy", "")
    if strategy == "最小化风险波动":
        return f"根据行为记录，客户偏好{_display_product_name(favorite_prod)}，并倾向最小化风险波动。"
    if strategy == "收益最大化":
        return f"根据行为记录，客户偏好{_display_product_name(favorite_prod)}，并倾向追求更高收益。"
    return f"根据行为记录，客户偏好{_display_product_name(favorite_prod)}。"


def _build_allocation_section(is_max_return: bool, max_return_prod: str, max_return_rate: float, plan: dict, product_fv_map: dict[str, float], gap: float) -> str:
    if is_max_return:
        return f"将 100% 配置于{_display_product_name(max_return_prod)}（{_rate_text(max_return_prod)}）。"

    lines = []
    for product_name, ratio in plan["allocations"]:
        alloc_fv = product_fv_map[product_name] * ratio / 100
        text = f"将 {ratio}% 配置于{_display_product_name(product_name)}（{_rate_text(product_name)}），退休时可积累约 {_fmt_int(alloc_fv)} 元"
        if len(plan["allocations"]) == 1 and alloc_fv >= gap:
            text += f"，能够覆盖 {_fmt_int(gap)} 元缺口。"
        else:
            text += "。"
        lines.append(text)
    return "\n".join(lines)


def _build_other_suggestions(user_info: dict, strategy: str, favorite_prod: str, months_to_retire: int) -> str:
    years = months_to_retire // 12
    lines = [f"距退休约 {years} 年，仍可利用复利效应尽早积累养老资金。"]
    if strategy == "最小化风险波动":
        lines.append(f"可继续围绕{_display_product_name(favorite_prod)}等低风险产品做长期配置，并定期复核资金缺口。")
    elif strategy == "收益最大化":
        lines.append("若未来风险承受能力提升，可逐步提高高收益资产配置比例。")
    else:
        lines.append("建议定期复核养老目标、风险承受能力与资产配置是否匹配。")
    return "\n".join(lines)

def generate_proposal(user_id: str, params: dict) -> str:
    """
    收集所有事实数据，调用大模型生成投资建议书 (T4.1, T4.2)
    """
    if not user_id:
        return "未能识别到客户标识，无法生成建议书。"

    # 1. 数据收集与计算 (T4.1)
    user_info = get_user_base_info(user_id)
    if not user_info:
        return "未找到该客户的基础信息。"

    strategy = params.get("strategy", "最小化风险波动")
    memory_records = _filter_memory_records(params.get("memory_records", []), user_id)
    memory_preferences = _merge_memory_preferences(memory_records)

    strategy = params.get("strategy") or memory_preferences.get("strategy") or strategy
    is_max_return = strategy == "收益最大化"
    life_expectancy = int(params.get("life_expectancy") or memory_preferences.get("life_expectancy") or 80)
    inflation_years = int(params.get("inflation_years", 0) or 0)
    new_inflation_rate = float(params.get("new_inflation_rate", 0.02) or 0.02)
    expense_growth_rate = float(params.get("expense_growth_rate", memory_preferences.get("expense_growth_rate", 0.0)) or 0.0)

    gender = user_info.get('Gender', '男')
    retire_info = calc_retirement(user_info['Age'], gender)
    months_to_retire = retire_info['months_to_retire']
    retire_age_years = retire_info['final_retire_age_years']
    retire_age_months = retire_info['final_retire_age_months']

    inflation_stages = build_segmented_inflation_stages(months_to_retire, inflation_years, new_inflation_rate, 0.02)
    post_retire_inflation_rate = new_inflation_rate if inflation_years > 0 else 0.02
    expense = calc_retire_expense(
        user_info['Monthly_Expend'],
        inflation_stages,
        months_to_retire,
        expense_growth_rate=expense_growth_rate,
    )
    retire_months_total = (life_expectancy - retire_age_years) * 12 - retire_age_months
    gap = calc_pension_gap(round(expense), user_info['Pension'], retire_months_total, 0.02, post_retire_inflation_rate)
    
    favorite_prod = get_user_favorite_product(user_id)
    surplus = user_info['Monthly_Income'] - user_info['Monthly_Expend']

    total_need, pension_support, gap = _calc_retirement_breakdown(
        round(expense),
        user_info["Pension"],
        retire_months_total,
        inflation_rate=post_retire_inflation_rate,
        invest_return_rate=0.02,
    )

    # 计算资产配置建议
    max_return_prod, max_return_rate = get_max_return_product(user_info['Rsk_Cd'])
    plan = None
    product_fv_map = {}
    if is_max_return:
        product_fv_map[max_return_prod] = calc_savings_fv(
            user_info["Net_Asset"],
            surplus,
            months_to_retire,
            PRODUCTS[max_return_prod]["return_rate"],
        )
        plan = {"allocations": [(max_return_prod, 100)]}
    else:
        for product_name in get_allowed_products(user_info["Rsk_Cd"]):
            product_fv_map[product_name] = calc_savings_fv(
                user_info["Net_Asset"],
                surplus,
                months_to_retire,
                PRODUCTS[product_name]["return_rate"],
            )
        plan = build_min_risk_allocation_plan(product_fv_map, gap)

    goal_text = _build_goal_text(user_info, memory_preferences, expense)
    preference_text = _build_preference_text(favorite_prod, memory_preferences)
    allocation_text = _build_allocation_section(is_max_return, max_return_prod, max_return_rate, plan, product_fv_map, gap)
    other_suggestions = _build_other_suggestions(user_info, strategy, favorite_prod, months_to_retire)

    retire_age_text = f"{retire_age_years} 岁" + (f"{retire_age_months} 个月" if retire_age_months else "")
    proposal = (
        "1. 基本情况\n\n"
        f"客户 ID：{user_id}，年龄：{user_info['Age']} 岁，性别：{gender}，风险评级：{user_info['Rsk_Cd']}。"
        f"当前净资产：{_fmt_int(user_info['Net_Asset'])} 元，每月结余：{_fmt_int(surplus)} 元"
        f"（月收入 {_fmt_int(user_info['Monthly_Income'])} 元 - 月支出 {_fmt_int(user_info['Monthly_Expend'])} 元）。"
        f"每月退休金：{_fmt_int(user_info['Pension'])} 元，企业年金："
        f"{_fmt_int(user_info['Enterprise_Ann'])} 元。\n\n"
        "2. 基本假设\n\n"
        f"预期寿命 {life_expectancy} 岁，长期通胀率 {post_retire_inflation_rate * 100:.0f}%，退休年龄 {retire_age_text}"
        f"（距退休 {months_to_retire // 12} 年 {months_to_retire % 12} 个月）。\n\n"
        "3. 养老目标\n\n"
        f"{goal_text}。\n\n"
        "4. 退休后财富需求测算\n\n"
        f"退休后预计总需求 {_fmt_int(total_need)} 元，其中养老金可支撑 {_fmt_int(pension_support)} 元，"
        f"还有 {_fmt_int(gap)} 元缺口需要通过投资积累来覆盖。\n\n"
        "5. 产品偏好\n\n"
        f"{preference_text}\n\n"
        "6. 资产配置方式与具体方案\n\n"
        f"{allocation_text}\n\n"
        "7. 其他建议\n\n"
        f"{other_suggestions}"
    )
    logger.info(f"Generating proposal for {user_id}")
    return proposal
