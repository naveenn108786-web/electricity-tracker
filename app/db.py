"""Small helper for opening a MySQL connection using app config."""
import pymysql
from flask import current_app


def get_connection():
    cfg = current_app.config
    return pymysql.connect(
        host=cfg["DB_HOST"],
        port=cfg["DB_PORT"],
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        database=cfg["DB_NAME"],
        connect_timeout=5,
        cursorclass=pymysql.cursors.DictCursor,
    )
