import pymysql
from db_utils import BASE_TABLE, DB_HOST, DB_NAME, DB_PASSWORD, DB_PORT, DB_USER

conn = pymysql.connect(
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

try:
    with conn.cursor() as cur:
        cur.execute(f"SELECT Age FROM {BASE_TABLE} WHERE User_ID=%s", ("V500001",))
        row = cur.fetchone()
finally:
    conn.close()

print(f"{row['Age']}岁")
