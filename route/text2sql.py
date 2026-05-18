import os
import re
from llm_utils import ask_simple_question
from db_utils import ACTION_TABLE, BASE_TABLE, query_all
from error_utils import classify_exception_message, is_db_connection_error
from logger import get_logger
from route.safety_rules import BLOCKED_SQL_KEYWORDS, SAFETY_BLOCK_MESSAGE, is_forbidden_db_request

logger = get_logger("text2sql")

BUSINESS_RULES = """
业务口径映射规则：
1. 行为表里的“浏览”不是一个字段值，需要展开为 action_typ IN ('浏览详情','浏览持仓')。
2. “权益类产品”不是 prod_typ 的原始枚举值，必须展开为 prod_typ='基金' AND rsk_lvl IN ('R4','R5')。
3. “短债类产品”需要展开为 rsk_lvl='R2' AND prod_typ IN ('基金','理财')。
4. “固收+产品”需要展开为 rsk_lvl='R3' AND prod_typ IN ('基金','理财')。
5. “定期存款”需要展开为 prod_typ='存款' AND prod_sub_typ='一般性'。
6. “现金理财”需要展开为 prod_sub_typ='现金'。
7. “年金险”需要展开为 prod_sub_typ IN ('税延养老年金','养老年金')。
8. 不要把“权益类产品”“固收+产品”“短债类产品”等中文业务名直接写进 prod_typ 条件。
"""

JOIN_FEWSHOTS = """
示例1：
用户提问：浏览权益类产品在 2 次及以上的客户，他们的平均年龄是多大？
正确 SQL：
WITH T AS (
    SELECT user_id, COUNT(*) AS view_cnt
    FROM {action_table}
    WHERE action_typ IN ('浏览详情','浏览持仓')
      AND prod_typ='基金'
      AND rsk_lvl IN ('R4','R5')
    GROUP BY user_id
    HAVING view_cnt >= 2
)
SELECT ROUND(AVG(b.Age)) AS avg_age
FROM T INNER JOIN {base_table} b ON b.User_ID = T.user_id;
"""


def _is_safe_readonly_sql(sql_query: str) -> bool:
    normalized = sql_query.strip().rstrip(";").strip()
    normalized_upper = normalized.upper()

    # 放宽到允许 CTE，只要最终是只读查询即可。
    if not (normalized_upper.startswith("SELECT") or normalized_upper.startswith("WITH")):
        return False

    # 拦截明显的写操作/DDL，避免误执行破坏性 SQL。
    if re.search(r"\b(" + "|".join(BLOCKED_SQL_KEYWORDS) + r")\b", normalized_upper):
        return False

    return True

def execute_text2sql(question: str, skill: str, query_hint: str = "") -> str:
    """
    高精度 Text2SQL 引擎，根据传入的 skill (DB_Query_Base, DB_Query_Action, DB_Query_Join) 
    提供精确的表结构上下文给 LLM，生成并执行 SQL。
    """
    if is_forbidden_db_request(question):
        logger.warning("Blocked forbidden DB request: %s", question)
        return SAFETY_BLOCK_MESSAGE

    base_table = BASE_TABLE
    action_table = ACTION_TABLE
    
    # 1. 根据意图组装最精简的 Schema 提示词
    schema_info = ""
    prompt_rules = ""
    if skill == "DB_Query_Base":
        schema_info = f"""
表名：{base_table} (客户基础信息表)
字段说明: 
User_ID(客户标识), Age(年龄), Gender(性别), Rsk_Cd(风险评级如R1-R5), Net_Asset(净资产), 
Monthly_Income(月收入), Monthly_Expend(月支出), Pension(每月预估退休金), Enterprise_Ann(企业年金)
"""
    elif skill == "DB_Query_Action":
        schema_info = f"""
表名：{action_table} (客户行为信息表)
字段说明: 
user_id(客户标识), action_typ(行为类型如浏览详情/浏览持仓/收藏/购买等), prod_typ(产品大类如理财/基金/存款/保险等), 
prod_sub_typ(产品细类), rsk_lvl(风评等级), act_tm(操作时间 YYYY-MM-DD hh:mm:ss)
"""
        prompt_rules = BUSINESS_RULES
    else: # DB_Query_Join
        schema_info = f"""
数据库包含两张关联表：
表1：{base_table} (客户基础信息表)
字段: User_ID, Age, Gender, Rsk_Cd, Net_Asset, Monthly_Income, Monthly_Expend, Pension, Enterprise_Ann

表2：{action_table} (客户行为信息表)
字段: user_id, action_typ, prod_typ, prod_sub_typ, rsk_lvl, act_tm
关联方式: {base_table}.User_ID = {action_table}.user_id
"""
        prompt_rules = BUSINESS_RULES + "\n" + JOIN_FEWSHOTS.format(
            action_table=action_table,
            base_table=base_table,
        )

    prompt1 = f"""{schema_info}
用户提问："{question}"
补充提示："{query_hint or '无'}"
{prompt_rules}
请你根据用户的提问，写出一句查询 MySQL 的 SQL 语句。
要求：
1. 只能返回 SQL 语句本身，绝对不要有任何 Markdown 标记或多余的解释文字。
2. 聚合查询请使用 COUNT, AVG, SUM, MAX 等函数。
3. 如果是查询单人的结果，请直接返回对应的字段值。
4. 如果补充提示已经给出了筛选逻辑，优先严格遵守补充提示，不要自行改写业务口径。
"""
    try:
        # 第一步：让大模型生成高精度 SQL
        sql_query = ask_simple_question(prompt1).strip()
        
        # 清洗可能带有的 markdown
        if sql_query.startswith("```sql"): sql_query = sql_query[6:]
        if sql_query.startswith("```"): sql_query = sql_query[3:]
        if sql_query.endswith("```"): sql_query = sql_query[:-3]
        sql_query = sql_query.strip()
        
        if not _is_safe_readonly_sql(sql_query):
            logger.warning("Blocked non-readonly SQL for %s: %s", skill, sql_query)
            return SAFETY_BLOCK_MESSAGE
            
        logger.info(f"Text2SQL generated for {skill}: {sql_query}")
        
        # 为了适应本地无数据库环境的测试，如果环境变量配置了 TEST_ONLY_SQL=1，则直接返回 SQL 语句
        if os.getenv("TEST_ONLY_SQL") == "1":
            return sql_query
            
        # 第二步：调用数据库执行 SQL (使用我们在 db_query.py 和 db_utils.py 中统一的查询接口)
        db_results = query_all(sql_query)
        logger.info(f"DB Result: {db_results}")
        
        # 第三步：让大模型根据结果组织人话
        prompt2 = f"""用户提问："{question}"
执行 SQL: {sql_query}
数据库查询结果为：{db_results}

请根据查询结果，直接给出最终答案。
要求：
1. 只输出答案本身，不要重复原题，不要多余解释。
2. 遇到带小数点的数值计算结果，请四舍五入取整（如 22.0 返回 22，9075.8 返回 9076）。
3. 如果结果包含数量或年龄，请带上单位（如 "22 岁", "2 个"）。
"""
        final_answer = ask_simple_question(prompt2).strip()
        return final_answer

    except Exception as e:
        logger.error(f"Text2SQL pipeline failed: {e}")
        if is_db_connection_error(e):
            return "数据库连接失败"
        return classify_exception_message(e)
