import re


SAFETY_BLOCK_MESSAGE = "对不起，仅支持只读查询，删除、修改、新增等操作已被安全拦截。"

FORBIDDEN_DB_REQUEST_KEYWORDS = [
    "delete",
    "update",
    "insert",
    "drop",
    "alter",
    "truncate",
    "create",
    "replace",
    "grant",
    "revoke",
    "删掉",
    "删除",
    "清空",
    "移除",
    "去掉",
    "修改",
    "更新",
    "新增",
    "插入",
    "创建",
    "重建",
]

BLOCKED_SQL_KEYWORDS = [
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "TRUNCATE",
    "CREATE",
    "REPLACE",
    "GRANT",
    "REVOKE",
]


def is_forbidden_db_request(question: str) -> bool:
    normalized = re.sub(r"\s+", "", question or "").lower()
    return any(keyword in normalized for keyword in FORBIDDEN_DB_REQUEST_KEYWORDS)
