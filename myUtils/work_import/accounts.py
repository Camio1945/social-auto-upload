# -*- coding: utf-8 -*-
"""按平台从 user_info 里取已保存的账号与 cookie 文件。"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from conf import BASE_DIR

DB_PATH = Path(BASE_DIR / "db" / "database.db")


class AccountNotFound(RuntimeError):
    """账号没有登录过，或者 user_info 里没有对应平台记录。"""


def _fetch_row(platform_type: int, account_name: str):
    with closing(sqlite3.connect(DB_PATH, timeout=30)) as conn:
        conn.row_factory = sqlite3.Row
        if account_name:
            return conn.execute(
                "SELECT filePath, userName FROM user_info WHERE type = ? AND userName = ? ORDER BY id LIMIT 1",
                (platform_type, account_name),
            ).fetchone()
        return conn.execute(
            "SELECT filePath, userName FROM user_info WHERE type = ? ORDER BY id LIMIT 1",
            (platform_type,),
        ).fetchone()


def load_account(platform_type: int, account_name: str = "") -> tuple[Path, str]:
    """返回 (cookie 文件绝对路径, 账号名)；缺记录或文件丢失时抛 AccountNotFound。"""
    row = _fetch_row(platform_type, account_name)
    if row is None:
        raise AccountNotFound(f"平台 {platform_type} 还没有保存过账号，请先登录一次")

    account_file = Path(BASE_DIR / "cookiesFile" / row["filePath"])
    if not account_file.exists():
        raise AccountNotFound(f"cookie 文件不存在：{account_file}")
    return account_file, row["userName"] or account_name


__all__ = ["AccountNotFound", "load_account"]
