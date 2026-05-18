import logging
import os
import time

def sanitize_text(text: str) -> str:
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    # Preserve unreadable bytes as escaped text instead of crashing utf-8 logging.
    return text.encode("utf-8", errors="backslashreplace").decode("utf-8")

def get_logger(name="agent"):
    """
    获取全局 Logger。
    保证日志只写入独立文件，不输出到 stdout，以防污染评测输出 (T1.5)。
    """
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.setLevel(logging.DEBUG)
        
        # 确保 logs 目录存在
        log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
        os.makedirs(log_dir, exist_ok=True)
        
        pid = os.getpid()
        time_ms = int(time.time() * 1000)
        log_file = os.path.join(log_dir, f"run_{pid}_{time_ms}.log")
        
        fh = logging.FileHandler(log_file, encoding="utf-8", errors="backslashreplace")
        fh.setLevel(logging.DEBUG)
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        fh.setFormatter(formatter)
        
        logger.addHandler(fh)
        
        # 严禁添加 StreamHandler 以防污染 stdout
    return logger
