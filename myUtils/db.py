"""SQLite 访问入口：库路径与连接参数的唯一来源。

库路径在**调用时**解析，测试只要替换 `database_path()` 就能指向临时库，
不会碰到真实 `db/database.db`，也不必在 import 阶段建表。
"""

import sqlite3
from pathlib import Path

from conf import BASE_DIR

DB_RELATIVE_PATH = Path("db") / "database.db"


def database_path() -> Path:
    """数据库文件位置；延迟解析，便于测试替换。"""
    return Path(BASE_DIR) / DB_RELATIVE_PATH


def connect(timeout: int = 30, row_factory=None, foreign_keys: bool = False):
    """按项目约定打开连接；需要按列名取值或校验外键时传对应参数。"""
    conn = sqlite3.connect(database_path(), timeout=timeout)
    if row_factory is not None:
        conn.row_factory = row_factory
    if foreign_keys:
        # SQLite 默认不校验外键，需按连接开启
        conn.execute("PRAGMA foreign_keys = ON")
    return conn
