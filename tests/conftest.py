"""测试夹具：临时数据库 + 已注册全部后端蓝图的应用。

每个用例都跑在独立的临时库上：库路径通过替换 `myUtils.db.database_path`
指向临时文件，避免测试写到真实的 db/database.db。
"""

import sqlite3

import pytest
from flask import Flask

from db import createTable
from myUtils import db


def build_schema(conn):
    """按建库脚本的口径建出接口用到的表（不含评论相关表）。"""
    cursor = conn.cursor()
    cursor.execute(createTable.CREATE_USER_NAME_SQL)
    cursor.execute(createTable.CREATE_USER_INFO_SQL)
    cursor.execute(createTable.CREATE_FILE_RECORDS_SQL)
    cursor.execute(createTable.CREATE_PUBLISH_LOG_SQL)
    # 运行期配置表由 keepalive 自己建，这里预建以便测试复用同一临时库
    cursor.execute("CREATE TABLE IF NOT EXISTS app_config (key TEXT PRIMARY KEY, value TEXT)")
    createTable.ensure_published_work_table(cursor)
    conn.commit()


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    """指向临时库，并预先建表。"""
    path = tmp_path / "database.db"
    monkeypatch.setattr(db, "database_path", lambda: path)
    conn = sqlite3.connect(path)
    build_schema(conn)
    conn.close()
    return path


@pytest.fixture
def client(db_path):  # noqa: ARG001 依赖它切库与建表
    """注册全部蓝图的应用测试客户端。"""
    from myUtils.account_api import account_bp
    from myUtils.keepalive_api import keepalive_bp
    from myUtils.material_api import material_bp
    from myUtils.publish_api import publish_bp
    from myUtils.user_name_api import user_name_bp
    from myUtils.work_api import work_bp

    app = Flask(__name__)
    for blueprint in (user_name_bp, account_bp, material_bp, publish_bp, keepalive_bp, work_bp):
        app.register_blueprint(blueprint)
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.fixture
def sql(db_path):  # noqa: ARG001 依赖它切库与建表
    """直接操作测试库的便捷入口：sql("INSERT ...", (1,)) 返回游标。"""

    def run(statement, params=()):
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            cursor = conn.execute(statement, params)
            conn.commit()
            return cursor.fetchall()
        finally:
            conn.close()

    return run
