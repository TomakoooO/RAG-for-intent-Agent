import os
from decimal import Decimal
from pathlib import Path

import pymysql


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
        if (
            len(value) >= 2
            and value[0] == value[-1]
            and value[0] in {'"', "'"}
        ):
            value = value[1:-1]
        os.environ.setdefault(key, value)


_load_local_env()

def _require_env(name, *, allow_empty=False):
    value = os.getenv(name)
    if value is None and allow_empty:
        return ""
    if value is None:
        raise RuntimeError(f"缺少环境变量: {name}")
    if not allow_empty and value == "":
        raise RuntimeError(f"环境变量不能为空: {name}")
    return value


# 数据库配置必须显式通过环境变量提供，避免误连默认库。
DB_HOST = _require_env("TASK2_DB_HOST")
DB_PORT = int(_require_env("TASK2_DB_PORT"))
DB_USER = _require_env("TASK2_DB_USER")
DB_PASSWORD = _require_env("TASK2_DB_PASSWORD", allow_empty=True)
DB_NAME = _require_env("TASK2_DB_NAME")
BASE_TABLE = _require_env("TASK2_BASE_TABLE")
ACTION_TABLE = _require_env("TASK2_ACTION_TABLE")


def _normalize_db_value(value):
    """将数据库返回值递归归一化为 Python 基础类型。"""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return {key: _normalize_db_value(val) for key, val in value.items()}
    if isinstance(value, list):
        return [_normalize_db_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_normalize_db_value(item) for item in value)
    return value

def get_db_connection():
    """获取数据库连接"""
    return pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
        read_timeout=10,
        write_timeout=10,
    )

def query_one(sql, params=None):
    """执行 SQL 并返回单条结果"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return _normalize_db_value(cur.fetchone())
    finally:
        conn.close()

def query_all(sql, params=None):
    """执行 SQL 并返回所有结果"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return _normalize_db_value(cur.fetchall())
    finally:
        conn.close()
