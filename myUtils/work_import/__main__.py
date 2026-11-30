# -*- coding: utf-8 -*-
"""命令行入口：python -m myUtils.work_import --account 代码胡 --apply"""

from __future__ import annotations

import argparse

from myUtils.work_import.runner import run_import


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="把创作者后台已有的作品回填到作品库")
    parser.add_argument("--account", default="", help="账号名；默认取各平台第一个已登录账号")
    parser.add_argument("--headless", action="store_true", help="用无头浏览器打开列表页")
    parser.add_argument("--apply", action="store_true", help="真正写入数据库；默认只预演")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    run_import(account_name=args.account, headless=args.headless, apply=args.apply)


if __name__ == "__main__":
    main()
