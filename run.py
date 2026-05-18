import argparse
import os
from logger import get_logger, sanitize_text
from error_utils import classify_exception_message
from session_context import ConversationSession, SESSION_FILE

def main():
    # 1. 屏蔽一切标准输出以外的干扰信息，日志全部重定向到文件
    logger = get_logger("main")
    
    # 2. 接收命令行参数
    parser = argparse.ArgumentParser(description="养老规划 Agent")
    parser.add_argument("question", nargs="+", help="输入的用户问题文本")
    args = parser.parse_args()
    
    question = sanitize_text(" ".join(args.question)).strip()
    logger.info(f"Received question: {question}")
    
    # 3. 将问题交给原生的 ReAct Agent Executor 处理
    try:
        from route.agent_executor import run_agent

        session = ConversationSession.load()
        answer = session.maybe_answer_from_history(question)
        if not answer:
            conversation_context = session.build_context(question)
            memory_records = session.get_relevant_memory_records(question)
            # Agent 内部会自行分析意图、调用 Tool 并汇总结果
            answer = run_agent(question, conversation_context=conversation_context, memory_records=memory_records)
        answer = sanitize_text(answer)
        session.add_turn(question, answer)
        session.save()
        logger.info(f"Session saved to {os.path.abspath(SESSION_FILE)} with {len(session.turns)} turns")
        # 确保只有最终答案被打印到标准输出
        print(answer)
    except Exception as e:
        logger.error(f"Execution failed: {e}")
        # 在评测环境中如果发生致命崩溃，返回一个简洁但可区分的报错。
        print(classify_exception_message(e))

if __name__ == "__main__":
    main()
