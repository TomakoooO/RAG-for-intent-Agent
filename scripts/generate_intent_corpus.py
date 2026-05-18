import os
import sys
import json
from pathlib import Path

# Add root dir to sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from llm_utils import ask_simple_question
from route.agent_executor import INTENT_DESCRIPTIONS
from route.intent_rag import IntentRAG

def generate_queries_for_intent(intent_name: str, intent_desc: str, count: int = 15) -> list[str]:
    prompt = f"""你是一个 AI 智能体的数据增强专家。你的任务是为特定意图生成多样化的用户查询，以便用于训练或 RAG 检索。

**意图名称:** {intent_name}
**意图描述:** {intent_desc}

**要求:**
1. 生成 {count} 条与上述意图相关、但表达方式不同的用户真实提问。
2. 风格需要口语化、简洁，模拟真实用户的提问习惯，不要太书面语。
3. 覆盖不同的句式：陈述句、疑问句、缩略语等。
4. 可以少量包含客户 ID、数字、时间、产品名称等实体，但不要让句子语义依赖某个具体 ID。
5. 不要包含礼貌用语（如“请”、“谢谢”）。
6. 仅输出一个严格的 JSON 格式列表，不要包含任何其他解释性文字，不要包含 Markdown 代码块标记（如 ```json ）。例如：["查询1", "查询2"]
"""
    try:
        print(f"Generating for {intent_name}...")
        response = ask_simple_question(prompt, system_prompt="你是一个数据增强专家，只输出合法的 JSON 列表。")
        # 清理可能存在的 markdown 标记
        cleaned = response.strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:]
        if cleaned.startswith("```"):
            cleaned = cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
        
        queries = json.loads(cleaned)
        if isinstance(queries, list):
            return queries
        else:
            print(f"Failed to parse list for {intent_name}, got {type(queries)}")
            return []
    except Exception as e:
        print(f"Error generating for {intent_name}: {e}")
        return []

def main():
    corpus = []
    dedupe_keys = set()
    
    for intent_name, intent_desc in INTENT_DESCRIPTIONS.items():
        queries = generate_queries_for_intent(intent_name, intent_desc, count=20)
        for q in queries:
            normalized_query = IntentRAG.normalize_text(q)
            dedupe_key = f"{intent_name}::{normalized_query}"
            if dedupe_key in dedupe_keys:
                continue
            dedupe_keys.add(dedupe_key)
            corpus.append({
                "query": q,
                "normalized_query": normalized_query,
                "intent": intent_name
            })
            
    # Save corpus to file
    data_dir = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) / "data"
    data_dir.mkdir(exist_ok=True)
    
    corpus_path = data_dir / "intent_corpus.json"
    with open(corpus_path, "w", encoding="utf-8") as f:
        json.dump(corpus, f, ensure_ascii=False, indent=2)
        
    print(f"Corpus generated and saved to {corpus_path}")

if __name__ == "__main__":
    main()
