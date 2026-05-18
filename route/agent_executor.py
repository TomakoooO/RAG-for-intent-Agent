import json
import re
from llm_utils import ask_simple_question
from route.tools_registry import TOOLS, TOOL_HANDLERS
from route.safety_rules import SAFETY_BLOCK_MESSAGE, is_forbidden_db_request
from prompts.knowledge_prompts import build_knowledge_prompt
from prompts.intent_fewshots import render_intent_fewshots
from error_utils import classify_exception_message, is_db_connection_error
from logger import get_logger
from route.intent_rag import get_intent_rag
from route.planner_utils import PRODUCT_NAMES, apply_question_heuristics

logger = get_logger("agent_executor")
WEAK_ANSWER_PATTERNS = [
    "未找到",
    "找不到",
    "无法判断",
    "无法回答",
    "无法直接",
    "不确定",
    "未知操作类型",
    "意图识别失败",
    "达到最大推理次数限制",
    "推理过程中返回了非标准 JSON 格式",
    "系统发生内部错误",
]

INTENT_DESCRIPTIONS = {
    "DB_Query_Base": "基础表查询（单表），如年龄、净资产、收入支出、养老金、客户数量等基础信息查询或聚合。",
    "DB_Query_Action": "行为表查询（单表），如行为次数、收藏次数、某类操作记录统计。",
    "DB_Query_Join": "双表联查，如客户产品偏好、行为与基础属性联合统计、需要同时用基础表和行为表的问题。",
    "Math_Calculate": "纯数值计算，如退休时间、退休支出、养老金缺口、储蓄终值、分段通胀计算。",
    "Behavior_Predict": "行为预测，如未来一周最可能购买什么产品。",
    "Asset_Allocation": "方案设计与产品配置，如收益最大化、最小风险波动、应对长寿风险的资产配置。",
    "Proposal_Generate": "生成养老规划建议书。",
    "Unknown": "无法稳定归类的问题，作为兜底。"
}

INTENT_CONFIG = {
    "DB_Query_Base": {
        "allowed_tools": ["execute_text2sql"],
        "default_knowledge": ["default_assumptions"],
        "prompt": "当前意图是 DB_Query_Base。优先处理基础表单表查询，只在必要时调用 `execute_text2sql`，并把 skill 固定为 `DB_Query_Base`。"
    },
    "DB_Query_Action": {
        "allowed_tools": ["execute_text2sql"],
        "default_knowledge": ["default_assumptions", "behavior_rules"],
        "prompt": "当前意图是 DB_Query_Action。优先处理行为表单表查询，只在必要时调用 `execute_text2sql`，并把 skill 固定为 `DB_Query_Action`。"
    },
    "DB_Query_Join": {
        "allowed_tools": ["execute_text2sql"],
        "default_knowledge": ["default_assumptions", "product_catalog", "behavior_rules"],
        "prompt": "当前意图是 DB_Query_Join。优先处理双表联查，只在必要时调用 `execute_text2sql`，并把 skill 固定为 `DB_Query_Join`。"
    },
    "Math_Calculate": {
        "allowed_tools": [
            "get_user_base_info",
            "calc_retirement_info",
            "calc_retire_expense",
            "calc_pension_gap",
            "calc_savings_fv",
            "calc_required_extra_saving",
            "calc_product_scenario_fv",
            "assess_retirement_goal",
        ],
        "default_knowledge": ["default_assumptions", "retirement_policy", "inflation_formula", "gap_formula"],
        "prompt": "当前意图是 Math_Calculate。优先调用计算类工具，不要调用 Text2SQL。若需要客户基础事实，可先调用 `get_user_base_info`。"
    },
    "Behavior_Predict": {
        "allowed_tools": ["predict_next_product", "execute_text2sql"],
        "default_knowledge": ["default_assumptions", "behavior_rules", "product_catalog"],
        "prompt": "当前意图是 Behavior_Predict。优先调用 `predict_next_product`；若当前问题更接近数据库统计，可回退使用 `execute_text2sql`。"
    },
    "Asset_Allocation": {
        "allowed_tools": ["get_user_base_info", "calc_asset_allocation", "recommend_longevity_product", "assess_retirement_goal"],
        "default_knowledge": ["default_assumptions", "product_catalog", "allocation_rules"],
        "prompt": "当前意图是 Asset_Allocation。优先调用配置或规则工具；若是长寿风险问题，优先考虑 `recommend_longevity_product`。"
    },
    "Proposal_Generate": {
        "allowed_tools": ["generate_proposal"],
        "default_knowledge": ["default_assumptions", "product_catalog", "allocation_rules"],
        "prompt": "当前意图是 Proposal_Generate。优先直接调用 `generate_proposal` 生成完整建议书。"
    },
    "Unknown": {
        "allowed_tools": ["execute_text2sql", "get_user_base_info"],
        "default_knowledge": ["default_assumptions"],
        "prompt": "当前意图是 Unknown。先谨慎理解问题；若像数据库查询则调用 `execute_text2sql`，若只是查询客户基础事实则可调用 `get_user_base_info`。"
    }
}


def _clean_json_text(text: str) -> str:
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()


def _tool_names() -> set[str]:
    return {tool["name"] for tool in TOOLS}


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen = set()
    deduped = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        deduped.append(item)
    return deduped


def _default_required_knowledge(intents: list[str]) -> list[str]:
    keys = []
    for intent in intents:
        for key in INTENT_CONFIG.get(intent, {}).get("default_knowledge", []):
            if key not in keys:
                keys.append(key)
    return keys


def _default_required_tools(intents: list[str]) -> list[str]:
    tools = []
    for intent in intents:
        for tool in INTENT_CONFIG.get(intent, {}).get("allowed_tools", []):
            if tool not in tools:
                tools.append(tool)
    return tools


def _merge_unique_lists(*lists: list[str]) -> list[str]:
    merged = []
    for current in lists:
        merged.extend(current)
    return _dedupe_preserve_order(merged)


def _add_required_knowledge(plan_result: dict, keys: list[str]) -> None:
    plan_result["required_knowledge"] = _merge_unique_lists(plan_result.get("required_knowledge", []), keys)


def _normalize_plan_output(parsed: dict) -> dict:
    intents = parsed.get("intents", [])
    intents = [intent for intent in intents if intent in INTENT_CONFIG] if isinstance(intents, list) else []
    if not intents:
        intents = ["Unknown"]

    required_knowledge = parsed.get("required_knowledge", [])
    if not isinstance(required_knowledge, list):
        required_knowledge = []
    if not required_knowledge:
        required_knowledge = _default_required_knowledge(intents)

    required_tools = parsed.get("required_tools", [])
    if not isinstance(required_tools, list):
        required_tools = []
    required_tools = [tool for tool in required_tools if tool in _tool_names()]
    if not required_tools:
        required_tools = _default_required_tools(intents)

    entities = parsed.get("entities", {})
    if not isinstance(entities, dict):
        entities = {}

    normalized_entities = {
        "user_id": entities.get("user_id", ""),
        "inflation_years": entities.get("inflation_years", 0),
        "new_inflation_rate": entities.get("new_inflation_rate", 0.0),
        "expense_growth_rate": entities.get("expense_growth_rate", 0.0),
        "target_metric": entities.get("target_metric", ""),
        "target_delta_amount": entities.get("target_delta_amount", 0.0),
        "saving_time_unit": entities.get("saving_time_unit", ""),
        "strategy": entities.get("strategy", ""),
        "query_hint": entities.get("query_hint", ""),
        "product_name": entities.get("product_name", ""),
        "life_expectancy": entities.get("life_expectancy", 80),
    }

    execution_plan = parsed.get("execution_plan", [])
    if not isinstance(execution_plan, list):
        execution_plan = []

    return {
        "intents": intents,
        "reason": parsed.get("reason", ""),
        "execution_plan": execution_plan,
        "required_knowledge": required_knowledge,
        "required_tools": required_tools,
        "entities": normalized_entities,
    }


def _merge_plan_with_rag_candidates(plan_result: dict, rag_candidate_intents: list[str]) -> dict:
    if not rag_candidate_intents:
        return plan_result

    llm_intents = [intent for intent in plan_result.get("intents", []) if intent in INTENT_CONFIG]
    if llm_intents == ["Unknown"]:
        llm_intents = []

    merged_intents = _dedupe_preserve_order(rag_candidate_intents + llm_intents)
    if not merged_intents:
        merged_intents = ["Unknown"]

    plan_result["intents"] = merged_intents
    plan_result["required_knowledge"] = _merge_unique_lists(
        _default_required_knowledge(merged_intents),
        plan_result.get("required_knowledge", []),
    )
    plan_result["required_tools"] = _merge_unique_lists(
        _default_required_tools(merged_intents),
        plan_result.get("required_tools", []),
    )
    return plan_result


def classify_intent(question: str, conversation_context: str = "") -> dict:
    rag_results = get_intent_rag().retrieve_intent(question, top_k=3)
    rag_candidate_intents = _dedupe_preserve_order(
        [res["intent"] for res in rag_results if res.get("intent") in INTENT_CONFIG]
    )
    rag_context = ""
    if rag_results:
        rag_context = "【基于相似度检索到的高相关意图参考】\n"
        for i, res in enumerate(rag_results):
            rag_context += f"{i+1}. 历史提问：\"{res['query']}\" -> 对应意图：{res['intent']} (相似度：{res['score']:.2f})\n"
        if rag_candidate_intents:
            rag_context += f"去重后的候选意图：{json.dumps(rag_candidate_intents, ensure_ascii=False)}\n"
        rag_context += "请参考以上检索结果，优先考虑这些意图来决定当前问题的 intents。\n\n"

    fewshots = render_intent_fewshots()
    system_prompt = f"""你是养老规划 Agent 的意图规划器。
你的任务不是只选一个标签，而是识别一个问题可能包含的多个意图，并生成一个按执行顺序排列的计划。

可选意图：
{json.dumps(INTENT_DESCRIPTIONS, ensure_ascii=False, indent=2)}

可选知识包 key：
["default_assumptions", "product_catalog", "retirement_policy", "allocation_rules", "behavior_rules", "inflation_formula", "gap_formula"]

可选工具名：
{json.dumps(sorted(list(_tool_names())), ensure_ascii=False)}

输出要求：
1. 只能输出严格 JSON，不要输出 markdown，不要解释。
2. 输出格式如下：
{{
  "intents": ["按执行顺序排列的一个或多个意图"],
  "reason": "一句简短理由",
  "execution_plan": ["步骤1", "步骤2"],
  "required_knowledge": ["按需注入的知识包 key"],
  "required_tools": ["本题最可能需要的工具名，按优先级排序"],
  "entities": {{
    "user_id": "如 V500001，没有则留空字符串",
    "inflation_years": 0,
    "new_inflation_rate": 0.0,
    "expense_growth_rate": 0.0,
    "target_metric": "",
    "target_delta_amount": 0.0,
    "saving_time_unit": "",
    "strategy": "",
    "query_hint": "",
    "product_name": "",
    "life_expectancy": 80
  }}
}}
3. 若问题提到“收益最大化”或类似表达，strategy 填“收益最大化”；若提到“最小化风险波动”或类似表达，strategy 填“最小化风险波动”。
4. 若当前问题直接修改默认假设，如“10年后通胀率变为3%”“预期寿命延长到90岁”，要把这些覆盖条件提取到 entities，并仅作用于当前轮。
4.1 若问题提到“退休后消费水平上升10%/提高20%/下降5%”之类目标变化，要提取为 expense_growth_rate，例如上升10%填 0.1，下降5%填 -0.05。
4.2 若问题提到“退休时比现在多积累 10 万元”“现在每年还要多存多少钱”“每月还需额外储蓄多少”等反推目标，请尽量提取：
  - target_metric: 若是绝对增量目标填 `target_asset_delta`；若是“达到该退休目标/补足缺口”填 `retirement_goal_gap`
  - target_delta_amount: 若题目明确给了金额增量，则填写元数值
  - saving_time_unit: 若问每年填 `year`；若问每月填 `month`
5. 若问题里出现“定期存款”“固收+产品”等明确产品名称，请提取到 product_name。
6. 若问题里出现“活到90岁”“寿命延长到90岁”等表达，提取 life_expectancy=90。
7. 单个问题可以有多个意图，例如先查基础信息，再做数学计算，再做方案判断。
8. required_tools 要尽量精简，只保留当前问题最需要的工具。
9. 若拿不准，intents 至少给出 ["Unknown"]。

Few-shot 示例：
{fewshots}
"""
    context_block = conversation_context.strip() or "无"
    user_prompt = (
        f"会话上下文：\n{context_block}\n\n"
        "处理规则：若会话上下文中存在“持久观点”，当前问题在无冲突时要继承这些观点；"
        "历史上下文只能作为前置条件，不能直接复用历史答案。"
        "凡是需要数值结果、判断结果、数据库查询或工具调用的题，都必须基于当前问题重新计算或重新查询。\n\n"
        f"{rag_context}"
        f"当前问题：{question}"
    )
    response = ask_simple_question(user_prompt, system_prompt=system_prompt).strip()
    response = _clean_json_text(response)
    parsed = json.loads(response)
    normalized = _normalize_plan_output(parsed)
    normalized = _merge_plan_with_rag_candidates(normalized, rag_candidate_intents)
    return apply_question_heuristics(
        question,
        normalized,
        conversation_context=conversation_context,
        add_default_knowledge=_add_required_knowledge,
    )


def build_allowed_tools(intents: list[str], required_tools: list[str]) -> list[str]:
    if required_tools:
        return [tool for tool in required_tools if tool in _tool_names()]
    return _default_required_tools(intents)


def _build_react_system_prompt(
    intents: list[str],
    allowed_tool_names: list[str],
    execution_plan: list[str],
    knowledge_prompt: str,
) -> str:
    allowed_tools = [tool for tool in TOOLS if tool["name"] in allowed_tool_names]
    intent_prompts = "\n".join([f"- {intent}: {INTENT_CONFIG[intent]['prompt']}" for intent in intents])
    intent_text = " -> ".join(intents)
    plan_text = "\n".join([f"{idx + 1}. {step}" for idx, step in enumerate(execution_plan)]) if execution_plan else "1. 根据当前上下文自主规划。"
    knowledge_text = knowledge_prompt or "无额外知识包。"
    return f"""你是一个具备原生工具调用能力（Function Calling）的养老规划智能 Agent。
你已经完成了第一阶段意图识别，当前问题包含多种意图，顺序为：{intent_text}。

【推荐执行计划】
{plan_text}

【按需注入的知识包】
{knowledge_text}

【各意图的专属处理要求】
{intent_prompts}

【当前允许使用的工具】
{json.dumps(allowed_tools, ensure_ascii=False, indent=2)}

【响应格式规范】
请你仔细思考后，输出唯一的、严格的 JSON 格式（不要包含 markdown 代码块和任何多余的解释性文字）。
最终回答必须遵循“最少必要信息”原则：
1. 直接事实查询时，只回答结果本身，不要复述用户问题，不要加“客户 V500001 现在的年龄是”这类前缀。
2. 若结果需要单位，只保留“数值 + 单位”，例如“22 岁”“2 个”“5000 元”。
3. 若是是/否判断，优先回答“可以”或“不能”，再补最必要的一句结论；例如“不能，需要改为投资固收+产品”。
4. 若是方案题或建议书，再使用完整自然语言回答。
5. 示例：
   - 用户问“客户 V500001 现在年龄多大？” -> answer 应为 “22 岁”
   - 用户问“我有多少客户年龄在 30 岁及以上？” -> answer 应为 “2 个”
6. 会话上下文中的历史内容只能帮助你补全客户、观点或前置条件，绝不能直接照抄历史答案作为当前问题的最终答案。
7. 即使用户重复提问同一个计算题，也必须依据当前问题重新判断是否需要调用工具，不能因为历史里已有答案就直接复用。
8. 只要问题要求数值反推，如“每年/每月还要多存多少”“要达到目标还差多少”，就必须先调用计算工具，不能直接心算或猜测。

如果你认为当前掌握的信息不足，需要调用工具，请严格输出：
{{
    "action": "tool_call",
    "tool_name": "必须从当前允许使用的工具中选择",
    "tool_args": {{ "参数名": "参数值" }},
    "reason": "一句话说明为什么要调这个工具"
}}

如果你已经通过工具获得了足够的信息，或者不需要工具就能回答，请输出最终答案：
{{
    "action": "final_answer",
    "answer": "最终给用户的简短答案"
}}
"""


def _inject_entity_defaults(
    tool_name: str,
    tool_args: dict,
    entities: dict,
    question: str,
    intents: list[str],
    memory_records: list[dict] | None = None,
) -> dict:
    if "user_id" not in tool_args and entities.get("user_id"):
        tool_args["user_id"] = entities["user_id"]

    if tool_name in {"calc_pension_gap", "calc_retire_expense"}:
        if "inflation_years" not in tool_args:
            tool_args["inflation_years"] = entities.get("inflation_years", 0)
        if "new_inflation_rate" not in tool_args and entities.get("new_inflation_rate"):
            tool_args["new_inflation_rate"] = entities.get("new_inflation_rate")
        if "expense_growth_rate" not in tool_args and entities.get("expense_growth_rate"):
            tool_args["expense_growth_rate"] = entities.get("expense_growth_rate")
        if "life_expectancy" not in tool_args and entities.get("life_expectancy"):
            tool_args["life_expectancy"] = entities.get("life_expectancy")

    if tool_name in {"calc_savings_fv", "assess_retirement_goal", "calc_product_scenario_fv"} and entities.get("product_name") and "product_name" not in tool_args:
        tool_args["product_name"] = entities["product_name"]

    if tool_name == "assess_retirement_goal":
        for field in ["inflation_years", "new_inflation_rate", "expense_growth_rate", "life_expectancy"]:
            if field not in tool_args and entities.get(field) not in {"", None}:
                tool_args[field] = entities[field]

    if tool_name == "calc_asset_allocation":
        if "strategy" not in tool_args and entities.get("strategy"):
            tool_args["strategy"] = entities["strategy"]
        for field in ["inflation_years", "new_inflation_rate", "expense_growth_rate", "life_expectancy"]:
            if field not in tool_args and entities.get(field) not in {"", None}:
                tool_args[field] = entities[field]

    if tool_name == "calc_required_extra_saving":
        for field in [
            "inflation_years",
            "new_inflation_rate",
            "expense_growth_rate",
            "life_expectancy",
            "target_metric",
            "target_delta_amount",
            "saving_time_unit",
            "product_name",
        ]:
            if field not in tool_args and entities.get(field) not in {"", None}:
                tool_args[field] = entities[field]

    if tool_name == "generate_proposal":
        for field in ["strategy", "life_expectancy", "inflation_years", "new_inflation_rate", "expense_growth_rate", "product_name"]:
            if field not in tool_args and entities.get(field) not in {"", None}:
                tool_args[field] = entities[field]
        if memory_records and "memory_records" not in tool_args:
            tool_args["memory_records"] = memory_records

    if tool_name == "recommend_longevity_product" and "life_expectancy" not in tool_args:
        tool_args["life_expectancy"] = entities.get("life_expectancy", 80)

    if tool_name == "execute_text2sql":
        tool_args.setdefault("question", question)
        if "query_hint" not in tool_args and entities.get("query_hint"):
            tool_args["query_hint"] = entities["query_hint"]
        if "DB_Query_Base" in intents:
            tool_args["skill"] = "DB_Query_Base"
        elif "DB_Query_Action" in intents:
            tool_args["skill"] = "DB_Query_Action"
        elif "DB_Query_Join" in intents:
            tool_args["skill"] = "DB_Query_Join"
        elif "Behavior_Predict" in intents:
            tool_args.setdefault("skill", "DB_Query_Join")

    return tool_args


def _next_plan_step(execution_plan: list[str], completed_steps: list[str]) -> str:
    for step in execution_plan:
        if step not in completed_steps:
            return step
    return "全部计划步骤已完成，可判断是否直接给出最终答案。"


def _normalize_product_name(product_name: str) -> str:
    if not product_name:
        return ""
    return product_name.replace("固收+产品", "固收 + 产品")


def _normalize_text(answer: str) -> str:
    if not isinstance(answer, str):
        answer = str(answer)
    answer = answer.strip()
    answer = answer.replace("固收+产品", "固收 + 产品")
    answer = re.sub(r"[ \t]+", " ", answer)
    answer = re.sub(r"\s*([；，。！？])\s*", r"\1", answer)
    return answer.strip()


def _extract_product(answer: str) -> str:
    for product in PRODUCT_NAMES:
        if product in answer:
            return _normalize_product_name(product)
    return ""


def _extract_allocation_text(answer: str) -> str:
    allocation_pairs = re.findall(
        r"(现金理财|定期存款|短债类产品|固收\s*\+\s*产品|权益类产品|年金险)\s*(?:配置\s*)?(\d+%)",
        answer,
    )
    if allocation_pairs:
        parts = [f"{_normalize_product_name(name)}配置 {ratio}" for name, ratio in allocation_pairs]
        return "；".join(parts)

    product = _extract_product(answer)
    ratio_match = re.search(r"(\d+%)", answer)
    if product and ratio_match:
        return f"{product}配置 {ratio_match.group(1)}"
    return ""


def _minify_answer(question: str, answer: str, intents: list[str]) -> str:
    answer = _normalize_text(answer)
    normalized_question = question.replace(" ", "")

    if "Proposal_Generate" in intents:
        return answer

    risk_match_question = any(keyword in normalized_question for keyword in ["符合", "适合", "合规", "风险评级", "风险等级", "匹配"])
    if risk_match_question:
        if "不符合" in answer or "不适合" in answer:
            return "不符合"
        if "符合" in answer or "适合" in answer:
            return "符合"

    influence_question = "影响" in normalized_question and "吗" in normalized_question
    if influence_question:
        if "不影响" in answer or "不会" in answer:
            return "不会"
        allocation_text = _extract_allocation_text(answer)
        if allocation_text:
            return f"会，更偏向{allocation_text}"
        product = _extract_product(answer)
        if product:
            return f"会，更偏向{product}"
        if "会" in answer or "影响" in answer:
            return "会"

    if "Asset_Allocation" in intents or "配置方案" in normalized_question:
        allocation_text = _extract_allocation_text(answer)
        if allocation_text:
            return allocation_text

        product = _extract_product(answer)
        if product and ("最可能增加什么产品" in normalized_question or "什么产品的配置" in normalized_question):
            return product

    if "不能" in answer:
        product = _extract_product(answer)
        if product and re.search(r"(改为|调整为|建议.*投资|投资)", answer):
            return f"不能，需要改为投资{product}"
        return "不能"

    if "当前计划已足够" in answer or "无需额外储蓄" in answer:
        return answer

    if re.search(r"(可以|能).*达成|^可以[。！]?$|^能[。！]?$", answer):
        return "可以"

    if "距离退休还有" in answer:
        time_match = re.search(r"距离退休还有\s*([0-9]+ 年(?:\s*[0-9]+ 个月)?)", answer)
        if time_match:
            return re.sub(r"\s+", " ", time_match.group(1)).strip()

    month_year_match = re.fullmatch(r"[0-9]+ 年(?:\s*[0-9]+ 个月)?", answer)
    if month_year_match:
        return re.sub(r"\s+", " ", answer)

    value_match = re.search(r"([0-9][0-9,]*(?:\.\d+)?\s*(?:岁|个|元|%))", answer)
    if value_match and len(re.findall(r"[0-9][0-9,]*(?:\.\d+)?\s*(?:岁|个|元|%)", answer)) == 1:
        return value_match.group(1).strip()

    if "什么产品" in normalized_question or "购买的产品" in normalized_question:
        product = _extract_product(answer)
        if product:
            return product

    return answer


def _needs_reflection(answer: str) -> bool:
    normalized = _normalize_text(answer)
    if _is_safety_blocked_answer(normalized):
        return False
    return any(pattern in normalized for pattern in WEAK_ANSWER_PATTERNS)


def _is_safety_blocked_answer(answer: str) -> bool:
    normalized = _normalize_text(answer)
    return SAFETY_BLOCK_MESSAGE in normalized or "安全拦截" in normalized


def _reflect_and_refine_answer(
    question: str,
    draft_answer: str,
    intents: list[str],
    plan_result: dict,
    history: str,
    conversation_context: str,
) -> str:
    review_system_prompt = """你是养老规划 Agent 的评审员。
你需要判断当前“初稿答案”是否明显存在问题，并给出结构化反馈。

请只输出严格 JSON：
{
  "needs_refinement": true,
  "issues": ["问题1", "问题2"],
  "guidance": "一句话说明如何修正，若无需修正则为空字符串"
}

判定为需要修正的典型情况：
1. 答案是“未找到”“无法判断”“系统错误”“未知操作”之类失败结果。
2. 忽略了题目中的关键条件、历史上下文或默认假设。
3. 有更直接、更简洁的路径可完成任务。
4. 明明可以依据题目默认假设、已知工具结果或常见金融公式推导，却没有完成。"""
    review_prompt = (
        f"会话上下文：\n{conversation_context or '无'}\n\n"
        f"问题：{question}\n"
        f"意图：{json.dumps(intents, ensure_ascii=False)}\n"
        f"规划结果：{json.dumps(plan_result, ensure_ascii=False)}\n"
        f"当前初稿答案：{draft_answer}\n\n"
        f"推理过程摘要：\n{history[-4000:]}"
    )
    try:
        review_raw = ask_simple_question(review_prompt, system_prompt=review_system_prompt).strip()
        review = json.loads(_clean_json_text(review_raw))
        if not review.get("needs_refinement", False):
            return draft_answer

        issues = review.get("issues", [])
        guidance = review.get("guidance", "")
        refine_system_prompt = """你是养老规划 Agent 的修订器。
请基于问题、初稿答案和评审反馈，给出一个更可靠、更简洁的最终答案。

要求：
1. 优先利用题目默认假设、历史上下文、已有工具结果和推理过程。
2. 若工具覆盖不足，但根据题意和通用金融公式可以完成，请直接完成。
3. 不要输出“未找到”“无法判断”“系统错误”这类失败话术，除非问题本身真的无解。
4. 只输出严格 JSON：
{
  "answer": "修订后的最终答案"
}"""
        refine_prompt = (
            f"问题：{question}\n"
            f"会话上下文：\n{conversation_context or '无'}\n"
            f"意图：{json.dumps(intents, ensure_ascii=False)}\n"
            f"规划结果：{json.dumps(plan_result, ensure_ascii=False)}\n"
            f"初稿答案：{draft_answer}\n"
            f"评审问题：{json.dumps(issues, ensure_ascii=False)}\n"
            f"修正建议：{guidance}\n\n"
            f"可参考的推理过程与工具结果：\n{history[-5000:]}"
        )
        refined_raw = ask_simple_question(refine_prompt, system_prompt=refine_system_prompt).strip()
        refined = json.loads(_clean_json_text(refined_raw))
        refined_answer = _minify_answer(question, refined.get("answer", draft_answer), intents)
        if _needs_reflection(refined_answer):
            return draft_answer
        return refined_answer
    except Exception as exc:
        logger.error(f"Reflection/refinement failed: {exc}")
        return draft_answer


def _finalize_answer(
    question: str,
    answer: str,
    intents: list[str],
    plan_result: dict,
    history: str,
    conversation_context: str,
) -> str:
    if _is_safety_blocked_answer(answer):
        return SAFETY_BLOCK_MESSAGE
    minified = _minify_answer(question, answer, intents)
    if _needs_reflection(minified) or intents == ["Unknown"]:
        refined = _reflect_and_refine_answer(
            question,
            minified,
            intents,
            plan_result,
            history,
            conversation_context,
        )
        return _minify_answer(question, refined, intents)
    return minified


def run_agent(question: str, conversation_context: str = "", memory_records: list[dict] | None = None) -> str:
    """
    Agent 核心循环 (ReAct 模式)：
    用户问题 -> LLM 多意图规划 -> 按知识包注入专属提示词 -> LLM 决定是否调用工具 -> 执行工具 -> 回灌 Observation -> 最终答案
    """
    if is_forbidden_db_request(question):
        logger.warning("Blocked forbidden DB request at agent entry: %s", question)
        return SAFETY_BLOCK_MESSAGE

    try:
        plan_result = classify_intent(question, conversation_context=conversation_context)
        intents = plan_result.get("intents", ["Unknown"])
        entities = plan_result.get("entities", {})
        execution_plan = plan_result.get("execution_plan", [])
        required_knowledge = plan_result.get("required_knowledge", _default_required_knowledge(intents))
        required_tools = plan_result.get("required_tools", _default_required_tools(intents))
        logger.info(
            "Planner output intents=%s entities=%s plan=%s knowledge=%s tools=%s",
            intents,
            entities,
            execution_plan,
            required_knowledge,
            required_tools,
        )
    except Exception as e:
        logger.error(f"Intent classification failed: {e}")
        if is_db_connection_error(e):
            return "数据库连接失败"
        return "意图识别失败"

    if intents == ["Proposal_Generate"]:
        tool_args = _inject_entity_defaults(
            "generate_proposal",
            {"user_id": entities.get("user_id", "")},
            entities,
            question,
            intents,
            memory_records=memory_records,
        )
        try:
            answer = TOOL_HANDLERS["generate_proposal"](tool_args)
            return _finalize_answer(
                question,
                answer,
                intents,
                plan_result,
                f"[直接调用建议书工具] {json.dumps(tool_args, ensure_ascii=False)}\n",
                conversation_context,
            )
        except Exception as e:
            logger.error(f"Direct proposal generation failed: {e}")
            return _finalize_answer(
                question,
                classify_exception_message(e),
                intents,
                plan_result,
                "",
                conversation_context,
            )

    allowed_tool_names = build_allowed_tools(intents, required_tools)
    knowledge_prompt = build_knowledge_prompt(required_knowledge)
    system_prompt = _build_react_system_prompt(intents, allowed_tool_names, execution_plan, knowledge_prompt)

    max_iterations = 4
    completed_steps = []
    history = (
        (f"[会话上下文]\n{conversation_context}\n" if conversation_context else "")
        +
        f"用户提问: {question}\n"
        f"[第一阶段意图识别结果] intents={json.dumps(intents, ensure_ascii=False)}\n"
        f"[规划理由] {plan_result.get('reason', '')}\n"
        f"[推荐执行计划] {json.dumps(execution_plan, ensure_ascii=False)}\n"
        f"[需要注入的知识包] {json.dumps(required_knowledge, ensure_ascii=False)}\n"
        f"[动态工具白名单] {json.dumps(allowed_tool_names, ensure_ascii=False)}\n"
        f"[已提取实体] {json.dumps(entities, ensure_ascii=False)}\n"
    )

    for i in range(max_iterations):
        logger.info(f"Agent Loop {i + 1} started...")
        next_step = _next_plan_step(execution_plan, completed_steps)
        prompt = (
            history
            + f"\n[当前已完成步骤] {json.dumps(completed_steps, ensure_ascii=False)}\n"
            + f"[下一步建议] {next_step}\n"
            + "请根据上述上下文，给出你的下一步 JSON 操作："
        )

        try:
            response = ask_simple_question(prompt, system_prompt=system_prompt).strip()
            response = _clean_json_text(response)
            parsed = json.loads(response)
            action = parsed.get("action")

            if action == "final_answer":
                answer = _finalize_answer(
                    question,
                    parsed.get("answer", "计算完成"),
                    intents,
                    plan_result,
                    history,
                    conversation_context,
                )
                logger.info(f"Agent Loop {i + 1} finished with final answer.")
                return answer

            if action == "tool_call":
                tool_name = parsed.get("tool_name")
                tool_args = parsed.get("tool_args", {})

                if tool_name not in allowed_tool_names:
                    history += (
                        f"\n错误: 工具 {tool_name} 不在当前动态白名单中。"
                        f" 当前仅允许: {allowed_tool_names}\n"
                    )
                    continue

                tool_args = _inject_entity_defaults(tool_name, tool_args, entities, question, intents, memory_records=memory_records)
                logger.info(f"Agent decided to call Tool: {tool_name} with args: {tool_args}")

                if tool_name in TOOL_HANDLERS:
                    tool_result = TOOL_HANDLERS[tool_name](tool_args)
                    logger.info(f"Tool execution result: {tool_result}")

                    if _is_safety_blocked_answer(tool_result):
                        logger.info(f"Agent Loop {i + 1} stopped by safety block.")
                        return SAFETY_BLOCK_MESSAGE

                    # 对于已经返回最终可展示结果的工具，直接结束，
                    # 避免 LLM 再次包装后变得啰嗦或引入 JSON 格式问题。
                    # 但若当前整体目标包含建议书生成，资产配置只是中间步骤，不能提前短路。
                    terminal_tools = {"generate_proposal", "calc_required_extra_saving"}
                    if tool_name == "calc_asset_allocation" and "Proposal_Generate" not in intents:
                        terminal_tools.add("calc_asset_allocation")
                    if tool_name in terminal_tools:
                        logger.info(f"Agent Loop {i + 1} finished with proposal tool result.")
                        return _finalize_answer(
                            question,
                            tool_result,
                            intents,
                            plan_result,
                            history,
                            conversation_context,
                        )

                    if len(completed_steps) < len(execution_plan):
                        completed_steps.append(execution_plan[len(completed_steps)])

                    history += f"\n[Agent 选择调用工具] {tool_name}\n"
                    history += f"[工具调用参数] {json.dumps(tool_args, ensure_ascii=False)}\n"
                    history += f"[工具执行结果] {tool_result}\n"
                    history += f"[执行计划回灌] 已完成步骤更新为 {json.dumps(completed_steps, ensure_ascii=False)}\n"
                else:
                    history += f"\n错误: 找不到名为 {tool_name} 的工具，请重新选择。\n"
                continue

            return "未知操作类型"

        except json.JSONDecodeError:
            logger.error(f"JSON Parse Error: {response}")
            return _finalize_answer(
                question,
                "推理过程中返回了非标准 JSON 格式，执行终止",
                intents,
                plan_result,
                history,
                conversation_context,
            )
        except Exception as e:
            logger.error(f"Agent Loop Exception: {e}")
            return _finalize_answer(
                question,
                classify_exception_message(e),
                intents,
                plan_result,
                history,
                conversation_context,
            )

    return _finalize_answer(
        question,
        "达到最大推理次数限制，未能得出结论",
        intents,
        plan_result,
        history,
        conversation_context,
    )
