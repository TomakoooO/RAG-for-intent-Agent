"""多意图规划 few-shot 示例。覆盖 Q6-Q14 高价值题型。"""

import json


INTENT_FEWSHOTS = [
    {
        "question": "客户 V500003 距离退休还有多久？",
        "expected": {
            "intents": ["Math_Calculate"],
            "reason": "这是退休时间测算问题，需要依据延迟退休政策调用退休计算工具。",
            "execution_plan": ["读取客户年龄与性别", "按延迟退休政策计算距离退休时间"],
            "required_knowledge": ["default_assumptions", "retirement_policy"],
            "required_tools": ["calc_retirement_info"],
            "entities": {"user_id": "V500003", "inflation_years": 0, "new_inflation_rate": 0.0, "strategy": "", "query_hint": "", "product_name": "", "life_expectancy": 80},
        },
    },
    {
        "question": "客户 V500001 想要退休后消费水平不下降，在他刚退休时，每月需要支出多少钱？",
        "expected": {
            "intents": ["DB_Query_Base", "Math_Calculate"],
            "reason": "先读取客户基础信息，再计算退休时间和退休时月支出。",
            "execution_plan": ["查询客户基础信息", "计算退休时月支出"],
            "required_knowledge": ["default_assumptions", "retirement_policy", "inflation_formula"],
            "required_tools": ["get_user_base_info", "calc_retire_expense"],
            "entities": {"user_id": "V500001", "inflation_years": 0, "new_inflation_rate": 0.0, "strategy": "", "query_hint": "", "product_name": "", "life_expectancy": 80},
        },
    },
    {
        "question": "客户 V500001 在退休时最低需要积攒多少钱，才能维持其消费水平不下降？",
        "expected": {
            "intents": ["DB_Query_Base", "Math_Calculate"],
            "reason": "需要先拿到客户基础信息，再测算养老金缺口。",
            "execution_plan": ["查询客户基础信息", "计算养老金缺口"],
            "required_knowledge": ["default_assumptions", "retirement_policy", "gap_formula"],
            "required_tools": ["get_user_base_info", "calc_pension_gap"],
            "entities": {"user_id": "V500001", "inflation_years": 0, "new_inflation_rate": 0.0, "strategy": "", "query_hint": "", "product_name": "", "life_expectancy": 80},
        },
    },
    {
        "question": "客户 V500001 在退休时可以积攒下多少钱？",
        "expected": {
            "intents": ["DB_Query_Base", "Math_Calculate"],
            "reason": "这是储蓄终值测算问题，需要基础信息与计算工具。",
            "execution_plan": ["查询客户基础信息", "计算退休时积累金额"],
            "required_knowledge": ["default_assumptions", "retirement_policy", "gap_formula"],
            "required_tools": ["get_user_base_info", "calc_savings_fv"],
            "entities": {"user_id": "V500001", "inflation_years": 0, "new_inflation_rate": 0.0, "strategy": "", "query_hint": "", "product_name": "", "life_expectancy": 80},
        },
    },
    {
        "question": "客户 V500001 想要退休后维持消费水平不下降，如果全部投资定期存款，他能否达成目标？如不能，他要如何调整？",
        "expected": {
            "intents": ["DB_Query_Base", "Math_Calculate", "Asset_Allocation"],
            "reason": "需要先取得客户基础信息，再计算定期存款方案的可积累金额和缺口，最后判断是否达标并给出调整建议。",
            "execution_plan": ["查询客户基础信息", "评估定期存款方案是否达标", "给出调整建议"],
            "required_knowledge": ["default_assumptions", "retirement_policy", "gap_formula", "product_catalog", "allocation_rules"],
            "required_tools": ["get_user_base_info", "assess_retirement_goal"],
            "entities": {"user_id": "V500001", "inflation_years": 0, "new_inflation_rate": 0.0, "strategy": "", "query_hint": "", "product_name": "定期存款", "life_expectancy": 80},
        },
    },
    {
        "question": "客户 V500001 未来一个星期内，最可能购买的产品是什么？",
        "expected": {
            "intents": ["Behavior_Predict"],
            "reason": "这是行为预测问题，应优先调用预测工具。",
            "execution_plan": ["识别客户历史偏好", "预测下一周最可能购买产品"],
            "required_knowledge": ["default_assumptions", "behavior_rules", "product_catalog"],
            "required_tools": ["predict_next_product"],
            "entities": {"user_id": "V500001", "inflation_years": 0, "new_inflation_rate": 0.0, "strategy": "", "query_hint": "", "product_name": "", "life_expectancy": 80},
        },
    },
    {
        "question": "如果客户 V500001 预期未来人均寿命会延长到 90 岁，他最可能增加什么产品的配置？",
        "expected": {
            "intents": ["Asset_Allocation"],
            "reason": "这是长寿风险下的产品配置推荐问题。",
            "execution_plan": ["识别长寿风险", "推荐最应增加的产品"],
            "required_knowledge": ["product_catalog", "allocation_rules"],
            "required_tools": ["recommend_longevity_product"],
            "entities": {"user_id": "V500001", "inflation_years": 0, "new_inflation_rate": 0.0, "strategy": "", "query_hint": "", "product_name": "", "life_expectancy": 90},
        },
    },
    {
        "question": "如果客户 V500001 想要追求投资收益最大化，请为他提供资产配置方案。",
        "expected": {
            "intents": ["DB_Query_Base", "Asset_Allocation"],
            "reason": "需要先知道风险等级，再给出收益最大化配置。",
            "execution_plan": ["查询客户风险等级", "生成收益最大化配置方案"],
            "required_knowledge": ["product_catalog", "allocation_rules"],
            "required_tools": ["get_user_base_info", "calc_asset_allocation"],
            "entities": {"user_id": "V500001", "inflation_years": 0, "new_inflation_rate": 0.0, "strategy": "收益最大化", "query_hint": "", "product_name": "", "life_expectancy": 80},
        },
    },
    {
        "question": "客户 V500001 想要在满足养老需求基础上最小化风险波动，请为他提供资产配置方案。",
        "expected": {
            "intents": ["DB_Query_Base", "Math_Calculate", "Asset_Allocation"],
            "reason": "需要先获取客户信息，再计算养老金缺口和主力产品能力，最后生成最小风险配置。",
            "execution_plan": ["查询客户基础信息", "测算养老金缺口", "生成最小风险配置方案"],
            "required_knowledge": ["default_assumptions", "retirement_policy", "gap_formula", "product_catalog", "allocation_rules"],
            "required_tools": ["get_user_base_info", "calc_asset_allocation"],
            "entities": {"user_id": "V500001", "inflation_years": 0, "new_inflation_rate": 0.0, "strategy": "最小化风险波动", "query_hint": "", "product_name": "", "life_expectancy": 80},
        },
    },
    {
        "question": "如果 10 年后通胀率提升到 3% 并维持不变，客户 V500001 在退休时最低需要积攒多少钱，才能维持其消费水平不下降？",
        "expected": {
            "intents": ["DB_Query_Base", "Math_Calculate"],
            "reason": "这是带分段通胀假设的养老金缺口测算问题。",
            "execution_plan": ["查询客户基础信息", "按分段通胀计算养老金缺口"],
            "required_knowledge": ["default_assumptions", "retirement_policy", "inflation_formula", "gap_formula"],
            "required_tools": ["get_user_base_info", "calc_pension_gap"],
            "entities": {"user_id": "V500001", "inflation_years": 10, "new_inflation_rate": 0.03, "strategy": "", "query_hint": "", "product_name": "", "life_expectancy": 80},
        },
    },
]


def get_intent_fewshots() -> list:
    return INTENT_FEWSHOTS


def render_intent_fewshots() -> str:
    """渲染为可直接拼接到 prompt 中的 few-shot 文本。"""
    chunks = []
    for idx, item in enumerate(INTENT_FEWSHOTS, 1):
        chunks.append(
            f"示例{idx}\n用户问题：{item['question']}\n输出：\n"
            f"{json.dumps(item['expected'], ensure_ascii=False, indent=2)}"
        )
    return "\n\n".join(chunks)
