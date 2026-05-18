import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db_utils

def get_user_favorite_product(user_id: str):
    """
    计算客户最可能偏好/行为最多的产品 (Q3)
    :param user_id: 客户ID
    """
    table = db_utils.ACTION_TABLE
    sql = f"""
    WITH scored_actions AS (
        SELECT
            CASE
                WHEN rsk_lvl IN ('R4','R5') AND prod_typ='基金' THEN '权益类产品'
                WHEN rsk_lvl='R2' AND prod_typ IN ('基金','理财') THEN '短债类产品'
                WHEN rsk_lvl='R3' AND prod_typ IN ('基金','理财') THEN '固收+产品'
                WHEN prod_typ='存款' AND REPLACE(REPLACE(prod_sub_typ, ' ', ''), '　', '') IN ('一般性', '定期存款') THEN '定期存款'
                WHEN REPLACE(REPLACE(prod_sub_typ, ' ', ''), '　', '')='现金' THEN '现金理财'
                WHEN REPLACE(REPLACE(prod_sub_typ, ' ', ''), '　', '') IN ('税延养老年金','养老年金') THEN '年金险'
                ELSE '其他'
            END AS product,
            CASE
                WHEN action_typ='购买' THEN 5
                WHEN action_typ='收藏' THEN 3
                WHEN action_typ='浏览详情' THEN 2
                WHEN action_typ='浏览持仓' THEN 1
                ELSE 1
            END AS action_score
        FROM {table}
        WHERE user_id=%s AND prod_typ NOT IN ('非财富')
    )
    SELECT
        product,
        COUNT(*) AS cnt,
        SUM(action_score) AS score
    FROM scored_actions
    GROUP BY product
    ORDER BY
        CASE WHEN product='其他' THEN 1 ELSE 0 END ASC,
        score DESC,
        cnt DESC,
        product ASC
    LIMIT 1
    """
    res = db_utils.query_one(sql, (user_id,))
    return res['product'] if res else "其他"

def get_avg_age_by_product_view(view_cnt_threshold: int = 2):
    """
    计算浏览特定产品(权益类产品)超过特定次数的用户的平均年龄 (Q4)
    """
    action_table = db_utils.ACTION_TABLE
    base_table = db_utils.BASE_TABLE
    
    sql = f"""
    WITH T AS (
        SELECT user_id, COUNT(*) AS view_cnt
        FROM {action_table}
        WHERE action_typ IN ('浏览详情','浏览持仓')
          AND prod_typ='基金'
          AND rsk_lvl IN ('R4','R5')
        GROUP BY user_id
        HAVING view_cnt >= %s
    )
    SELECT AVG(b.Age) as avg_age
    FROM T INNER JOIN {base_table} b ON b.User_ID = T.user_id
    """
    res = db_utils.query_one(sql, (view_cnt_threshold,))
    return res['avg_age'] if res and res['avg_age'] is not None else 0


def predict_next_product_by_behavior(user_id: str):
    """
    规则版行为预测工具。
    当前项目尚未引入序列模型时，用历史行为偏好作为下一周最可能购买产品的近似预测。
    对应 Q10。
    """
    return get_user_favorite_product(user_id)
