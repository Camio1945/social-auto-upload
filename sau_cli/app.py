# -*- coding: utf-8 -*-
"""CLI 入口：解析参数、执行分发、统一异常出口。"""

from __future__ import annotations

import argparse
import asyncio
import sys

from typing import Sequence

from sau_cli.dispatch import dispatch
from sau_cli.parser import PLATFORM_BUILDERS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sau",
        description="CLI for social-auto-upload.",
    )
    platform_parsers = parser.add_subparsers(dest="platform", required=True)
    for add_platform in PLATFORM_BUILDERS:
        add_platform(platform_parsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        return asyncio.run(dispatch(args))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1
