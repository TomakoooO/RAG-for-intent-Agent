import json
from calculate.user_info import get_user_base_info
from calculate.retirement import calc_retirement, calc_retirement_info
from calculate.finance import (
    build_segmented_inflation_stages,
    calc_product_scenario_fv,
    calc_required_extra_saving,
    calc_retire_expense,
    calc_pension_gap,
    calc_savings_fv,
)
from calculate.allocation import (
    PRODUCTS,
    build_min_risk_allocation_plan,
    get_allowed_products,
    get_max_return_product,
    calc_asset_allocation_min_risk,
    recommend_longevity_product,
)
from calculate.behavior import predict_next_product_by_behavior
from route.text2sql import execute_text2sql
from agent_logic import generate_proposal

# =====================================================================
# 工具执行器包装函数 (Macro Tools / Task Handlers)
# =====================================================================


def _json_default(value):
    # 数据库入口已统一归一化；这里只保留兜底，便于发现意外类型。
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _display_product_name(product_name: str) -> str:
    if product_name == "固收+产品":
        return "固收 + 产品"
    return product_name


def _format_allocation_items(allocations: list[tuple[str, int]]) -> str:
    parts = []
    for product_name, ratio in allocations:
        parts.append(f"{_display_product_name(product_name)}配置 {ratio}%")
    return "；".join(parts)


def tool_get_user_base_info(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    info = get_user_base_info(user_id)
    if not info: return "未找到该客户信息"
    return f"客户 {user_id} 的基础信息：{json.dumps(info, ensure_ascii=False, default=_json_default)}"

def tool_execute_text2sql(kwargs: dict) -> str:
    question = kwargs.get("question")
    skill = kwargs.get("skill")
    query_hint = kwargs.get("query_hint", "")
    return execute_text2sql(question, skill, query_hint=query_hint)

def tool_calc_pension_gap(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    inflation_years = kwargs.get("inflation_years", 0)
    new_inflation_rate = kwargs.get("new_inflation_rate", 0.02)
    expense_growth_rate = kwargs.get("expense_growth_rate", 0.0)
    life_expectancy = kwargs.get("life_expectancy", 80)
    
    user_info = get_user_base_info(user_id)
    if not user_info: return "未找到客户信息"
    
    gender = user_info.get('Gender', '男')
    retire_info = calc_retirement(user_info['Age'], gender)
    months_to_retire = retire_info['months_to_retire']

    inf_stages = build_segmented_inflation_stages(months_to_retire, inflation_years, new_inflation_rate, 0.02)
    post_retire_inflation_rate = new_inflation_rate if inflation_years > 0 else 0.02

    expense = calc_retire_expense(
        user_info['Monthly_Expend'],
        inf_stages,
        months_to_retire,
        expense_growth_rate=expense_growth_rate,
    )
    # 对齐题面 Q7 口径：默认通胀场景先沿用 Q6 四舍五入后的退休月支出，再计算缺口。
    if inflation_years <= 0:
        expense = round(expense)
    retire_months_total = max(
        0,
        (life_expectancy - retire_info['final_retire_age_years']) * 12 - retire_info['final_retire_age_months'],
    )
    gap = calc_pension_gap(
        expense,
        user_info['Pension'],
        retire_months_total,
        invest_return_rate=0.02,
        inflation_rate=post_retire_inflation_rate,
    )
    return f"{round(gap)} 元"


def tool_calc_retirement_info(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    user_info = get_user_base_info(user_id)
    if not user_info:
        return "未找到客户信息"

    gender = user_info.get("Gender", "男")
    info = calc_retirement_info(user_info["Age"], gender)
    return (
        f"客户 {user_id} 距离退休还有 {info['display_text']}，"
        f"预计退休年龄为 {info['final_retire_age_years']} 岁"
        + (f"{info['final_retire_age_months']} 个月" if info['final_retire_age_months'] else "")
        + "。"
    )


def tool_calc_retire_expense(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    inflation_years = kwargs.get("inflation_years", 0)
    new_inflation_rate = kwargs.get("new_inflation_rate", 0.02)
    expense_growth_rate = kwargs.get("expense_growth_rate", 0.0)

    user_info = get_user_base_info(user_id)
    if not user_info:
        return "未找到客户信息"

    gender = user_info.get("Gender", "男")
    retire_info = calc_retirement(user_info["Age"], gender)
    months_to_retire = retire_info["months_to_retire"]

    inflation_stages = build_segmented_inflation_stages(months_to_retire, inflation_years, new_inflation_rate, 0.02)
    expense = calc_retire_expense(
        user_info["Monthly_Expend"],
        inflation_stages,
        months_to_retire,
        expense_growth_rate=expense_growth_rate,
    )
    return f"{round(expense)} 元"


def tool_calc_savings_fv(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    product_name = kwargs.get("product_name", "定期存款")
    annual_rate = kwargs.get("annual_rate")

    user_info = get_user_base_info(user_id)
    if not user_info:
        return "未找到客户信息"

    gender = user_info.get("Gender", "男")
    retire_info = calc_retirement(user_info["Age"], gender)
    months_to_retire = retire_info["months_to_retire"]
    monthly_surplus = user_info["Monthly_Income"] - user_info["Monthly_Expend"]

    if annual_rate is None:
        annual_rate = PRODUCTS.get(product_name, {}).get("return_rate", 0.02)

    fv = calc_savings_fv(user_info["Net_Asset"], monthly_surplus, months_to_retire, annual_rate)
    return f"{round(fv)} 元"


def tool_calc_product_scenario_fv(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    product_name = kwargs.get("product_name", "定期存款")

    user_info = get_user_base_info(user_id)
    if not user_info:
        return "未找到客户信息"

    gender = user_info.get("Gender", "男")
    retire_info = calc_retirement(user_info["Age"], gender)
    months_to_retire = retire_info["months_to_retire"]
    monthly_surplus = user_info["Monthly_Income"] - user_info["Monthly_Expend"]
    fv = calc_product_scenario_fv(user_info["Net_Asset"], monthly_surplus, months_to_retire, product_name)
    return f"{round(fv)} 元"


def tool_assess_retirement_goal(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    product_name = kwargs.get("product_name", "定期存款")
    annual_rate = kwargs.get("annual_rate")
    inflation_years = kwargs.get("inflation_years", 0)
    new_inflation_rate = kwargs.get("new_inflation_rate", 0.02)
    expense_growth_rate = kwargs.get("expense_growth_rate", 0.0)
    life_expectancy = kwargs.get("life_expectancy", 80)

    user_info = get_user_base_info(user_id)
    if not user_info:
        return "未找到客户信息"

    gender = user_info.get("Gender", "男")
    retire_info = calc_retirement(user_info["Age"], gender)
    months_to_retire = retire_info["months_to_retire"]

    inflation_stages = build_segmented_inflation_stages(months_to_retire, inflation_years, new_inflation_rate, 0.02)
    retire_expense = calc_retire_expense(
        user_info["Monthly_Expend"],
        inflation_stages,
        months_to_retire,
        expense_growth_rate=expense_growth_rate,
    )
    if inflation_years <= 0:
        retire_expense = round(retire_expense)
    retire_months_total = max(
        0,
        (life_expectancy - retire_info["final_retire_age_years"]) * 12 - retire_info["final_retire_age_months"],
    )
    post_retire_inflation_rate = new_inflation_rate if inflation_years > 0 else 0.02
    gap = calc_pension_gap(
        retire_expense,
        user_info["Pension"],
        retire_months_total,
        invest_return_rate=0.02,
        inflation_rate=post_retire_inflation_rate,
    )

    if annual_rate is None:
        fv = calc_product_scenario_fv(
            user_info["Net_Asset"],
            user_info["Monthly_Income"] - user_info["Monthly_Expend"],
            months_to_retire,
            product_name,
        )
    else:
        fv = calc_savings_fv(
            user_info["Net_Asset"],
            user_info["Monthly_Income"] - user_info["Monthly_Expend"],
            months_to_retire,
            annual_rate,
        )

    if fv >= gap:
        return "可以"

    best_product, _ = get_max_return_product(user_info["Rsk_Cd"])
    if best_product == product_name:
        return "不能，当前风险等级下暂无更优可行产品"
    return f"不能，需要改为投资{best_product}"


def tool_calc_required_extra_saving(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    target_metric = kwargs.get("target_metric", "retirement_goal_gap")
    target_delta_amount = kwargs.get("target_delta_amount", 0)
    saving_time_unit = kwargs.get("saving_time_unit", "year")
    product_name = kwargs.get("product_name", "")
    annual_rate = kwargs.get("annual_rate")
    inflation_years = kwargs.get("inflation_years", 0)
    new_inflation_rate = kwargs.get("new_inflation_rate", 0.02)
    expense_growth_rate = kwargs.get("expense_growth_rate", 0.0)
    life_expectancy = kwargs.get("life_expectancy", 80)

    user_info = get_user_base_info(user_id)
    if not user_info:
        return "未找到客户信息"

    gender = user_info.get("Gender", "男")
    retire_info = calc_retirement(user_info["Age"], gender)
    months_to_retire = retire_info["months_to_retire"]
    monthly_surplus = user_info["Monthly_Income"] - user_info["Monthly_Expend"]

    if annual_rate is None:
        annual_rate = PRODUCTS.get(product_name, {}).get("return_rate", 0.02) if product_name else 0.02

    if target_metric == "target_asset_delta":
        required_future_amount = max(float(target_delta_amount or 0), 0.0)
    else:
        inflation_stages = build_segmented_inflation_stages(months_to_retire, inflation_years, new_inflation_rate, 0.02)
        retire_expense = calc_retire_expense(
            user_info["Monthly_Expend"],
            inflation_stages,
            months_to_retire,
            expense_growth_rate=expense_growth_rate,
        )
        if inflation_years <= 0:
            retire_expense = round(retire_expense)
        retire_months_total = max(
            0,
            (life_expectancy - retire_info["final_retire_age_years"]) * 12 - retire_info["final_retire_age_months"],
        )
        post_retire_inflation_rate = new_inflation_rate if inflation_years > 0 else 0.02
        target_gap = calc_pension_gap(
            retire_expense,
            user_info["Pension"],
            retire_months_total,
            invest_return_rate=0.02,
            inflation_rate=post_retire_inflation_rate,
        )
        current_fv = calc_savings_fv(user_info["Net_Asset"], monthly_surplus, months_to_retire, annual_rate)
        required_future_amount = max(target_gap - current_fv, 0.0)

    if required_future_amount <= 0:
        return "0 元，当前计划已足够"

    extra_saving = calc_required_extra_saving(
        required_future_amount,
        months_to_retire,
        annual_return_rate=annual_rate,
        time_unit=saving_time_unit,
    )
    return f"{round(extra_saving)} 元"

def tool_calc_asset_allocation(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    strategy = kwargs.get("strategy", "最小化风险波动")
    inflation_years = kwargs.get("inflation_years", 0)
    new_inflation_rate = kwargs.get("new_inflation_rate", 0.02)
    expense_growth_rate = kwargs.get("expense_growth_rate", 0.0)
    life_expectancy = kwargs.get("life_expectancy", 80)
    
    user_info = get_user_base_info(user_id)
    if not user_info: return "未找到客户信息"
    
    if strategy == "收益最大化":
        prod, _ = get_max_return_product(user_info['Rsk_Cd'])
        return f"{_display_product_name(prod)}配置 100%"
    else:
        gender = user_info.get('Gender', '男')
        retire_info = calc_retirement(user_info['Age'], gender)
        months_to_retire = retire_info['months_to_retire']
        inflation_stages = build_segmented_inflation_stages(months_to_retire, inflation_years, new_inflation_rate, 0.02)
        expense = calc_retire_expense(
            user_info['Monthly_Expend'],
            inflation_stages,
            months_to_retire,
            expense_growth_rate=expense_growth_rate,
        )
        if inflation_years <= 0:
            expense = round(expense)
        retire_months_total = max(
            0,
            (life_expectancy - retire_info['final_retire_age_years']) * 12 - retire_info['final_retire_age_months'],
        )
        post_retire_inflation_rate = new_inflation_rate if inflation_years > 0 else 0.02
        gap = calc_pension_gap(round(expense), user_info['Pension'], retire_months_total, 0.02, post_retire_inflation_rate)
        surplus = user_info['Monthly_Income'] - user_info['Monthly_Expend']
        product_fv_map = {}
        for product_name in get_allowed_products(user_info["Rsk_Cd"]):
            rate = PRODUCTS[product_name]["return_rate"]
            product_fv_map[product_name] = calc_savings_fv(user_info['Net_Asset'], surplus, months_to_retire, rate)

        plan = build_min_risk_allocation_plan(product_fv_map, gap)
        return _format_allocation_items(plan["allocations"])


def tool_recommend_longevity_product(kwargs: dict) -> str:
    life_expectancy = kwargs.get("life_expectancy", 80)
    product = recommend_longevity_product(life_expectancy)
    return product


def tool_predict_next_product(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    if not user_id:
        return "未提供客户信息"
    return predict_next_product_by_behavior(user_id)

def tool_generate_proposal(kwargs: dict) -> str:
    user_id = kwargs.get("user_id")
    return generate_proposal(user_id, kwargs)

# =====================================================================
# 1. TOOLS：工具的“说明书”（Schema 定义）
# 作用：在发起 API 请求时，会被打包发送给大模型。
# =====================================================================
TOOLS = [
    {
        "name": "get_user_base_info",
        "description": "查询客户的基础事实信息（如年龄、性别、风险评级、净资产、月收支、距离退休月数等）。注意：只用于客观的基础事实查询，不进行复杂的折现、缺口计算或配置方案计算。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识，如 V500001"}
            },
            "required": ["user_id"]
        }
    },
    {
        "name": "execute_text2sql",
        "description": "执行开放式的数据库统计或复杂查询（如统计特定条件的客户数、查询产品偏好、预测产品行为等）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "用户的原始自然语言提问"},
                "skill": {
                    "type": "string", 
                    "description": "必须在以下三个中选择一个：DB_Query_Base（基础单表）、DB_Query_Action（行为单表统计）、DB_Query_Join（双表联查，如产品偏好）"
                },
                "query_hint": {"type": "string", "description": "可选。由规划器补充的查询逻辑提示，如筛选条件、联表思路、业务口径映射。"}
            },
            "required": ["question", "skill"]
        }
    },
    {
        "name": "calc_pension_gap",
        "description": "金融计算器：测算客户在退休时的预期月支出、未来能积攒的金额，或者计算最终的养老金缺口。支持动态变化的通胀率假设。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"},
                "inflation_years": {"type": "integer", "description": "通胀率变化的年数（如果没有假设改变通胀率，填 0）"},
                "new_inflation_rate": {"type": "number", "description": "变化后的通胀率数值（如 0.03）"},
                "expense_growth_rate": {"type": "number", "description": "退休消费目标相对当前消费水平的变化比例，例如上升10%填0.1，下降5%填-0.05"},
                "life_expectancy": {"type": "integer", "description": "新的预期寿命，默认 80"}
            },
            "required": ["user_id"]
        }
    },
    {
        "name": "calc_retirement_info",
        "description": "退休信息工具：计算客户距离退休还有多久，以及最终退休年龄。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"}
            },
            "required": ["user_id"]
        }
    },
    {
        "name": "calc_retire_expense",
        "description": "金融计算器：计算客户在刚退休时，为维持当前消费购买力，每月需要支出多少钱。支持分段通胀假设。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"},
                "inflation_years": {"type": "integer", "description": "通胀率变化发生的年数，没有则填 0"},
                "new_inflation_rate": {"type": "number", "description": "变化后的通胀率，例如 0.03"},
                "expense_growth_rate": {"type": "number", "description": "退休消费目标相对当前消费水平的变化比例，例如上升10%填0.1，下降5%填-0.05"}
            },
            "required": ["user_id"]
        }
    },
    {
        "name": "calc_product_scenario_fv",
        "description": "产品情景测算工具：计算若客户从现在起将资产和每月结余全部投资于某个产品，到退休时可积累多少钱。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"},
                "product_name": {"type": "string", "description": "产品名称，如 定期存款、固收+产品"}
            },
            "required": ["user_id", "product_name"]
        }
    },
    {
        "name": "calc_savings_fv",
        "description": "金融计算器：计算客户在退休时可以积攒下多少钱。可指定产品名称或年化收益率，例如定期存款 2%。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"},
                "product_name": {"type": "string", "description": "产品名称，如 定期存款、固收+产品"},
                "annual_rate": {"type": "number", "description": "可选，直接指定年化收益率，如 0.02"}
            },
            "required": ["user_id"]
        }
    },
    {
        "name": "calc_required_extra_saving",
        "description": "金融反推工具：测算客户为了达到某个退休目标，现在每年或每月还需要额外多存多少钱。既支持“比现在多积累 10 万元”这种绝对增量目标，也支持“达到前述退休目标”这类基于缺口的反推。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"},
                "target_metric": {
                    "type": "string",
                    "description": "目标类型。`target_asset_delta` 表示退休时比当前计划多积累一笔钱；`retirement_goal_gap` 表示补足某个退休目标缺口。"
                },
                "target_delta_amount": {"type": "number", "description": "当 target_metric=target_asset_delta 时，目标增量金额，单位元。"},
                "saving_time_unit": {"type": "string", "description": "输出口径，填 `year` 表示每年，填 `month` 表示每月。"},
                "product_name": {"type": "string", "description": "可选，若题目指定按某产品收益率积累，可传产品名。"},
                "annual_rate": {"type": "number", "description": "可选，直接指定年化收益率。"},
                "inflation_years": {"type": "integer", "description": "通胀率变化发生的年数，没有则填 0"},
                "new_inflation_rate": {"type": "number", "description": "变化后的通胀率，例如 0.03"},
                "expense_growth_rate": {"type": "number", "description": "退休消费目标相对当前消费水平的变化比例，例如上升10%填0.1，下降5%填-0.05"},
                "life_expectancy": {"type": "integer", "description": "新的预期寿命，默认 80"}
            },
            "required": ["user_id", "target_metric"]
        }
    },
    {
        "name": "assess_retirement_goal",
        "description": "综合评估工具：判断某个投资方案（如全部投资定期存款）能否达成养老目标；若不能，给出调整建议。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"},
                "product_name": {"type": "string", "description": "当前假设的投资产品名称，如 定期存款"},
                "annual_rate": {"type": "number", "description": "可选，直接指定年化收益率，如 0.02"},
                "inflation_years": {"type": "integer", "description": "通胀率变化发生的年数，没有则填 0"},
                "new_inflation_rate": {"type": "number", "description": "变化后的通胀率，例如 0.03"},
                "expense_growth_rate": {"type": "number", "description": "退休消费目标相对当前消费水平的变化比例，例如上升10%填0.1，下降5%填-0.05"},
                "life_expectancy": {"type": "integer", "description": "新的预期寿命，默认 80"}
            },
            "required": ["user_id"]
        }
    },
    {
        "name": "calc_asset_allocation",
        "description": "规则引擎：生成资产配置方案（如计算投资不同理财产品的比例）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"},
                "strategy": {"type": "string", "description": "配置策略。只能填 '最小化风险波动' 或 '收益最大化'。如果问题没明确说最大化，默认填 '最小化风险波动'。"}
                ,
                "inflation_years": {"type": "integer", "description": "通胀率变化发生的年数，没有则填 0"},
                "new_inflation_rate": {"type": "number", "description": "变化后的通胀率，例如 0.03"},
                "expense_growth_rate": {"type": "number", "description": "退休消费目标相对当前消费水平的变化比例，例如上升10%填0.1，下降5%填-0.05"},
                "life_expectancy": {"type": "integer", "description": "新的预期寿命，默认 80"}
            },
            "required": ["user_id", "strategy"]
        }
    },
    {
        "name": "recommend_longevity_product",
        "description": "规则工具：当客户预期寿命延长时，推荐最应增配的产品，用于对冲长寿风险。",
        "input_schema": {
            "type": "object",
            "properties": {
                "life_expectancy": {"type": "integer", "description": "新的预期寿命，如 90"}
            },
            "required": ["life_expectancy"]
        }
    },
    {
        "name": "predict_next_product",
        "description": "行为预测工具：根据客户历史行为偏好，预测未来一个星期最可能购买的产品。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"}
            },
            "required": ["user_id"]
        }
    },
    {
        "name": "generate_proposal",
        "description": "报告引擎：为客户生成完整的 7 大章节养老规划投资建议书。",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "客户标识"}
            },
            "required": ["user_id"]
        }
    }
]

# =====================================================================
# 2. TOOL_HANDLERS：工具的“执行器”（动态路由映射）
# 作用：在本地代码中真正执行大模型下达的工具调用指令。
# =====================================================================
TOOL_HANDLERS = {
    "get_user_base_info": tool_get_user_base_info,
    "execute_text2sql": tool_execute_text2sql,
    "calc_pension_gap": tool_calc_pension_gap,
    "calc_retirement_info": tool_calc_retirement_info,
    "calc_retire_expense": tool_calc_retire_expense,
    "calc_product_scenario_fv": tool_calc_product_scenario_fv,
    "calc_savings_fv": tool_calc_savings_fv,
    "calc_required_extra_saving": tool_calc_required_extra_saving,
    "assess_retirement_goal": tool_assess_retirement_goal,
    "calc_asset_allocation": tool_calc_asset_allocation,
    "recommend_longevity_product": tool_recommend_longevity_product,
    "predict_next_product": tool_predict_next_product,
    "generate_proposal": tool_generate_proposal
}
