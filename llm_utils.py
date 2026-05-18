import os
from pathlib import Path

import requests


def _load_local_env():
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


_load_local_env()

# 环境变量读取
ONE_API_URL = os.getenv("ONE_API_URL", "https://one-api-other.nowcoder.com/v1/chat/completions")
ONE_API_KEY = os.getenv("ONE_API_KEY", "")
ONE_API_MODEL = os.getenv("ONE_API_MODEL", "qwen3.6-flash")

def call_llm(messages, temperature=0, stream=False, timeout=60):
    """
    调用大模型 API
    :param messages: 消息列表, 例如 [{"role": "user", "content": "hello"}]
    :param temperature: 温度系数
    :param stream: 是否流式输出
    :param timeout: 超时时间
    :return: 模型回复内容
    """
    headers = {
        "Authorization": f"Bearer {ONE_API_KEY}",
        "Content-Type": "application/json",
    }
    
    payload = {
        "model": ONE_API_MODEL,
        "messages": messages,
        "temperature": temperature,
        "stream": stream,
    }
    
    try:
        if not ONE_API_KEY:
            raise RuntimeError("缺少环境变量: ONE_API_KEY")
        response = requests.post(ONE_API_URL, headers=headers, json=payload, timeout=timeout)
        response.raise_for_status()
        result = response.json()
        return result["choices"][0]["message"]["content"]
    except Exception as e:
        # 在生产环境中，建议记录到唯一日志文件，不要 print 到 stdout
        # 这里为了演示先抛出异常
        raise RuntimeError(f"LLM call failed: {str(e)}")

def ask_simple_question(question, system_prompt="你是一个养老规划专家。"):
    """
    简单的单轮对话
    """
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question}
    ]
    return call_llm(messages)
