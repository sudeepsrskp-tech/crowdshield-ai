# db.py - Tiny MySQL helper used across all route modules.

import pymysql
from config import Config


def get_db():
    return pymysql.connect(
        host=Config.MYSQL_HOST,
        user=Config.MYSQL_USER,
        password=Config.MYSQL_PASSWORD,
        database=Config.MYSQL_DB,
        port=Config.MYSQL_PORT,
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )


def query_db(sql, args=(), one=False, commit=False):
    """Run a query. Pass commit=True for INSERT/UPDATE/DELETE.
    Returns lastrowid on commit, a single dict if one=True, else a list of dicts.
    """
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            if commit:
                conn.commit()
                return cur.lastrowid
            result = cur.fetchone() if one else cur.fetchall()
            return result
    finally:
        conn.close()
