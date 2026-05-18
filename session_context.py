import json
import os
import re
import tempfile
from dataclasses import dataclass, field

from llm_utils import ask_simple_question
from logger import get_logger, sanitize_text
from question_structuring import build_view_summary, extract_structured_view, extract_user_ids, normalize_text

logger = get_logger("session_context")

SESSION_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "session_history.json")
MAX_TURNS = 10

def _clean_json_text(text: str) -> str:
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()


def _safe_parse_json(text: str) -> dict:
    return json.loads(_clean_json_text(text))
def _sanitize_structured_data(data):
    if isinstance(data, dict):
        return {sanitize_text(str(key)): _sanitize_structured_data(value) for key, value in data.items()}
    if isinstance(data, list):
        return [_sanitize_structured_data(item) for item in data]
    if isinstance(data, str):
        return sanitize_text(data)
    return data


def _fallback_turn_analysis(question: str) -> dict:
    return {
        "category": "neutral",
        "summary": "",
        "should_persist": False,
        "structured_data": {},
    }


def _normalize_turn_category(question: str, category: str, structured_data: dict) -> str:
    normalized = normalize_text(question)
    strong_hypothesis = (
        normalized.startswith(("如果", "假如", "假设"))
        or "在这种情况下" in normalized
        or "在该情况下" in normalized
        or "在这个场景下" in normalized
    )
    strong_view = any(keyword in normalized for keyword in ["想要", "希望", "认为", "预期", "倾向", "打算"])

    if strong_hypothesis:
        return "hypothesis"
    if strong_view and structured_data:
        return "view"
    if strong_view and category == "neutral":
        return "view"
    return category


def analyze_turn_semantics(question: str) -> dict:
    system_prompt = """你是养老规划多轮对话中的上下文分析器。
你的任务是判断“本轮用户问题”是否包含需要跨轮保留的观点，或仅是临时假设。

分类规则：
1. `view`：表示客户稳定的观点、偏好、意愿、预期、目标，应影响后续回答。
2. `hypothesis`：表示临时假设、情景推演、what-if 条件，只对当前轮有效，不应写入长期会话记忆。
3. `neutral`：普通事实查询或不需要跨轮继承的信息，也不应写入长期会话记忆。

请只输出严格 JSON：
{
  "category": "view | hypothesis | neutral",
  "summary": "若 category 不是 neutral，则用一句话概括应记录的信息；neutral 则为空字符串",
  "should_persist": true,
  "structured_data": {
    "user_id": "",
    "strategy": "",
    "life_expectancy": 80,
    "retirement_goal_mode": "",
    "expense_growth_rate": 0.0,
    "target_metric": "",
    "target_delta_amount": 0.0,
    "saving_time_unit": "",
    "product_name": ""
  }
}

约束：
1. 不是只看关键词，要结合语义判断。
2. hypothesis 的 should_persist 必须为 false。
3. neutral 的 summary 为空字符串，should_persist 为 false。
4. 只有 view 可以写入长期会话记忆。
5. view 的 summary 要尽量抽取可复用观点，如“客户想要最小化风险波动”。"""
    try:
        result = ask_simple_question(f"本轮用户问题：{question}", system_prompt=system_prompt)
        parsed = _safe_parse_json(result)
        structured_data = parsed.get("structured_data", {})
        if not isinstance(structured_data, dict):
            structured_data = {}
        extracted = extract_structured_view(question)
        structured_data.update(extracted)

        category = parsed.get("category", "neutral")
        if category not in {"view", "hypothesis", "neutral"}:
            return _fallback_turn_analysis(question)
        category = _normalize_turn_category(question, category, structured_data)
        summary = parsed.get("summary", "").strip()
        if category == "view" and not summary:
            summary = build_view_summary(structured_data, question)
        should_persist = bool(parsed.get("should_persist", False)) or category == "view"
        if category == "hypothesis":
            should_persist = False
        if category == "neutral":
            summary = ""
            should_persist = False
            structured_data = {}
        return {
            "category": category,
            "summary": summary,
            "should_persist": should_persist,
            "structured_data": structured_data,
        }
    except Exception as exc:
        logger.error(f"Failed to analyze turn semantics: {exc}")
        fallback = _fallback_turn_analysis(question)
        structured_data = extract_structured_view(question)
        category = _normalize_turn_category(question, "neutral", structured_data)
        if category == "view":
            fallback.update(
                {
                    "category": "view",
                    "summary": build_view_summary(structured_data, question),
                    "should_persist": True,
                    "structured_data": structured_data,
                }
            )
        elif category == "hypothesis":
            fallback.update({"category": "hypothesis", "structured_data": structured_data})
        return fallback


def should_reference_last_hypothesis(current_question: str, last_hypothesis_summary: str) -> bool:
    if not last_hypothesis_summary:
        return False

    system_prompt = """你是养老规划多轮对话中的承接关系判断器。
请判断“当前问题”是否明确承接了“上一轮临时假设”。

返回严格 JSON：
{
  "use_last_hypothesis": true
}

判断标准：
1. 只有当当前问题明显在延续、追问或引用上一轮假设时，才返回 true。
2. 如果只是开始了一个新问题，没有明确承接，就返回 false。
3. 不要保守放大继承范围。"""
    prompt = (
        f"上一轮临时假设：{last_hypothesis_summary}\n"
        f"当前问题：{current_question}"
    )
    try:
        result = ask_simple_question(prompt, system_prompt=system_prompt)
        parsed = _safe_parse_json(result)
        return bool(parsed.get("use_last_hypothesis", False))
    except Exception as exc:
        logger.error(f"Failed to analyze hypothesis reference: {exc}")
        return False


def classify_history_request(current_question: str) -> str:
    system_prompt = """你是养老规划多轮对话中的历史引用判断器。
请判断当前问题对历史会话的使用方式，只能输出严格 JSON：
{
  "intent": "recall | followup | none"
}

含义：
1. recall：用户只是想知道“刚才聊了什么/进行到哪里”，应直接返回历史摘要。
2. followup：用户是在上一轮前提下继续提新问题，应该继承历史上下文继续求解，不能直接返回历史摘要。
3. none：当前问题和历史引用无关，按普通新问题处理。

判断要求：
1. 必须基于语义，不要只看某几个固定词。
2. “在刚才的前提下，如果……那现在怎么算”属于 followup。
3. “我们刚才在讨论什么来着”属于 recall。"""
    try:
        result = ask_simple_question(f"当前问题：{current_question}", system_prompt=system_prompt)
        parsed = _safe_parse_json(result)
        intent = parsed.get("intent", "none")
        if intent in {"recall", "followup", "none"}:
            return intent
    except Exception as exc:
        logger.error(f"Failed to classify history request: {exc}")
    return "none"


@dataclass
class TurnRecord:
    question: str
    answer: str
    category: str = "neutral"
    summary: str = ""
    structured_data: dict = field(default_factory=dict)


@dataclass
class ConversationSession:
    turns: list[TurnRecord] = field(default_factory=list)

    @classmethod
    def load(cls, file_path: str = SESSION_FILE) -> "ConversationSession":
        if not os.path.exists(file_path):
            return cls()

        try:
            with open(file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
            turns = [TurnRecord(**item) for item in data.get("turns", []) if isinstance(item, dict)]
            return cls(turns=turns[-MAX_TURNS:])
        except Exception as exc:
            logger.error(f"Failed to load session file: {exc}")
            return cls()

    def save(self, file_path: str = SESSION_FILE) -> None:
        payload = {
            "turns": [
                {
                    "question": sanitize_text(turn.question),
                    "answer": sanitize_text(turn.answer),
                    "category": sanitize_text(turn.category),
                    "summary": sanitize_text(turn.summary),
                    "structured_data": _sanitize_structured_data(turn.structured_data),
                }
                for turn in self.turns[-MAX_TURNS:]
            ]
        }
        directory = os.path.dirname(os.path.abspath(file_path))
        os.makedirs(directory, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", dir=directory) as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
            temp_path = file.name
        os.replace(temp_path, file_path)

    def add_turn(self, question: str, answer: str) -> None:
        question = sanitize_text(question).strip()
        answer = sanitize_text(answer).strip()
        analysis = analyze_turn_semantics(question)
        if analysis.get("category") != "view" or not analysis.get("summary", "").strip():
            return
        record = TurnRecord(
            question=question,
            answer="",
            category=analysis.get("category", "neutral"),
            summary=sanitize_text(analysis.get("summary", "")).strip(),
            structured_data=_sanitize_structured_data(analysis.get("structured_data", {})),
        )
        self.turns.append(record)
        self.turns = self.turns[-MAX_TURNS:]

    def _persistent_views(self) -> list[TurnRecord]:
        views = []
        for turn in self.turns:
            if turn.category != "view":
                continue
            key = json.dumps(turn.structured_data, ensure_ascii=False, sort_keys=True) if turn.structured_data else turn.summary
            if key and key not in views:
                views.append(key)
        records = []
        seen = set()
        for turn in self.turns:
            if turn.category != "view":
                continue
            key = json.dumps(turn.structured_data, ensure_ascii=False, sort_keys=True) if turn.structured_data else turn.summary
            if key and key not in seen:
                seen.add(key)
                records.append(turn)
        return records[-MAX_TURNS:]

    def _persistent_view_summaries(self) -> list[str]:
        items = []
        for turn in self._persistent_views():
            if turn.summary and turn.summary not in items:
                items.append(turn.summary)
        return items[-MAX_TURNS:]

    def _last_hypothesis_summary(self) -> str:
        return ""

    def _last_user_id(self) -> str:
        for turn in reversed(self.turns):
            candidates = extract_user_ids(
                f"{turn.question}\n{turn.answer}\n{turn.summary}"
            )
            if candidates:
                return candidates[-1]
        return ""

    def _resolve_target_user(self, current_question: str = "") -> str:
        explicit_users = extract_user_ids(current_question)
        if explicit_users:
            return explicit_users[-1]
        return self._last_user_id()

    def get_relevant_memory_records(self, current_question: str = "") -> list[dict]:
        target_user = self._resolve_target_user(current_question)
        records = []
        for turn in self._persistent_views():
            record_user = (turn.structured_data or {}).get("user_id", "")
            if target_user:
                if not record_user:
                    continue
                if record_user != target_user:
                    continue
            records.append(
                {
                    "question": turn.question,
                    "category": turn.category,
                    "summary": turn.summary,
                    "structured_data": turn.structured_data or {},
                }
            )
        return records[-MAX_TURNS:]

    def _recent_topic_summaries(self, limit: int = 3, target_user: str = "", include_hypothesis: bool = False) -> list[str]:
        items = []
        for turn in reversed(self.turns):
            if target_user:
                record_user = (turn.structured_data or {}).get("user_id", "")
                if record_user != target_user:
                    continue
            text = turn.summary or turn.question
            if text and text not in items:
                items.append(text)
            if len(items) >= limit:
                break
        return list(reversed(items))

    def maybe_answer_from_history(self, current_question: str) -> str:
        history_intent = classify_history_request(current_question)
        if history_intent != "recall":
            return ""
        if not self.turns:
            return "目前还没有历史对话记录"

        target_user = self._resolve_target_user(current_question)

        relevant_turns = self.turns
        if target_user:
            filtered = [
                turn
                for turn in self.turns
                if target_user in f"{turn.question}\n{turn.answer}\n{turn.summary}"
            ]
            if filtered:
                relevant_turns = filtered

        latest = relevant_turns[-1]
        topic = latest.summary or latest.question
        if target_user:
            return f"当前已记录的持久观点中，最近一条与 {target_user} 相关的是：{topic}"
        return f"当前已记录的持久观点中，最近一条是：{topic}"

    def build_context(self, current_question: str) -> str:
        lines = [
            "【会话上下文规则】",
            "1. 下面标记为“持久观点”的内容需要跨轮持续生效。",
            "2. 这里的历史内容只作为前置条件，不得直接复用历史答案代替当前问题的重新计算或重新查询。",
            "3. 若当前问题需要数值结果、判断结果或工具调用，必须基于当前问题重新执行。",
            "4. 若当前问题与持久观点冲突，以当前问题为准。",
        ]

        relevant_memory_records = self.get_relevant_memory_records(current_question)
        if relevant_memory_records:
            lines.append("【持久观点】")
            for item in relevant_memory_records[-5:]:
                lines.append(f"- {item['summary']}")

            lines.append("【持久观点结构化信息】")
            for item in relevant_memory_records[-5:]:
                if item["structured_data"]:
                    lines.append(f"- {json.dumps(item['structured_data'], ensure_ascii=False, sort_keys=True)}")

        active_user_id = self._last_user_id()
        if active_user_id and not extract_user_ids(current_question):
            lines.append("【当前默认客户】")
            lines.append(f"- 若当前问题未明确指定客户，默认沿用最近讨论客户 {active_user_id}")

        recent_topics = self._recent_topic_summaries(target_user=self._resolve_target_user(current_question))
        if recent_topics:
            lines.append("【最近话题摘要】")
            for item in recent_topics:
                lines.append(f"- {item}")

        if len(lines) <= 4:
            return ""
        return "\n".join(lines)
