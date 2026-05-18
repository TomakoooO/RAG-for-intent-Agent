import os
import sys

# 将根目录添加到环境变量，以便引入 db_utils
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db_utils

def get_user_base_info(user_id: str):
    """
    查询用户基础信息 (T2.2)
    :param user_id: 客户ID
    """
    table = db_utils.BASE_TABLE
    sql = f"SELECT * FROM {table} WHERE User_ID=%s"
    return db_utils.query_one(sql, (user_id,))

def get_user_count_by_age(min_age: int):
    """
    聚合查询示例：年龄大于等于 min_age 的人数 (T2.2)
    :param min_age: 最小年龄
    """
    table = db_utils.BASE_TABLE
    sql = f"SELECT COUNT(*) as cnt FROM {table} WHERE Age >= %s"
    res = db_utils.query_one(sql, (min_age,))
    return res['cnt'] if res else 0
