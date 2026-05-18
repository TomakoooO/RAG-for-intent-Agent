from __future__ import annotations


def is_db_connection_error(exc: BaseException) -> bool:
    message = str(exc).lower()

    connection_markers = [
        "can't connect to mysql server",
        "cant connect to mysql server",
        "lost connection to mysql server",
        "connection refused",
        "timed out",
        "timeout",
        "unknown mysql server host",
        "connection aborted",
    ]

    if any(marker in message for marker in connection_markers):
        return True

    error_code = None
    if getattr(exc, "args", None):
        first_arg = exc.args[0]
        if isinstance(first_arg, int):
            error_code = first_arg
        elif (
            isinstance(first_arg, tuple)
            and first_arg
            and isinstance(first_arg[0], int)
        ):
            error_code = first_arg[0]

    return error_code in {2003, 2005, 2006, 2013}


def classify_exception_message(exc: BaseException) -> str:
    if isinstance(exc, ModuleNotFoundError) and getattr(exc, "name", "") == "pymysql":
        return "数据库驱动缺失：未安装 pymysql"

    if is_db_connection_error(exc):
        return "数据库连接失败"

    return "系统发生内部错误"
