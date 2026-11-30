# -*- coding: utf-8 -*-
"""各平台账号登录与 cookie 校验。"""

from __future__ import annotations

from uploader.alipay_uploader.main import alipay_setup
from uploader.alipay_uploader.main import cookie_auth as alipay_cookie_auth
from uploader.baijiahao_uploader.main import baijiahao_setup
from uploader.baijiahao_uploader.main import cookie_auth as baijiahao_cookie_auth
from uploader.bilibili_uploader.runtime import run_biliup_command
from uploader.douyin_uploader.main import cookie_auth as douyin_cookie_auth
from uploader.douyin_uploader.main import douyin_setup
from uploader.hupu_uploader.main import cookie_auth as hupu_cookie_auth
from uploader.hupu_uploader.main import hupu_setup
from uploader.ks_uploader.main import cookie_auth as kuaishou_cookie_auth
from uploader.ks_uploader.main import ks_setup
from uploader.tencent_uploader.main import cookie_auth as tencent_cookie_auth
from uploader.tencent_uploader.main import tencent_setup
from uploader.weibo_uploader.main import cookie_auth as weibo_cookie_auth
from uploader.weibo_uploader.main import weibo_setup
from uploader.xiaohongshu_uploader.main import cookie_auth as xiaohongshu_cookie_auth
from uploader.xiaohongshu_uploader.main import xiaohongshu_setup
from uploader.youtube_uploader.main import cookie_auth as youtube_cookie_auth
from uploader.youtube_uploader.main import youtube_setup
from sau_cli.helpers import has_interactive_terminal
from sau_cli.helpers import resolve_account_file


async def login_douyin_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("douyin", account_name)
    return await douyin_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_douyin_account(account_name: str) -> bool:
    account_file = resolve_account_file("douyin", account_name)
    if not account_file.exists():
        return False
    return await douyin_cookie_auth(str(account_file))


async def login_kuaishou_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("kuaishou", account_name)
    return await ks_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_kuaishou_account(account_name: str) -> bool:
    account_file = resolve_account_file("kuaishou", account_name)
    if not account_file.exists():
        return False
    return await kuaishou_cookie_auth(str(account_file))


async def login_xiaohongshu_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("xiaohongshu", account_name)
    return await xiaohongshu_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_xiaohongshu_account(account_name: str) -> bool:
    account_file = resolve_account_file("xiaohongshu", account_name)
    if not account_file.exists():
        return False
    return await xiaohongshu_cookie_auth(str(account_file))


async def login_bilibili_account(account_name: str) -> dict:
    account_file = resolve_account_file("bilibili", account_name)
    if not has_interactive_terminal():
        return {
            "success": False,
            "message": (
                "Bilibili login requires a local interactive terminal. "
                f"Please run `sau bilibili login --account {account_name}` yourself in a local terminal. "
                "If the terminal QR code does not render completely, open `./qrcode.png` and scan that image."
            ),
            "account_file": str(account_file),
        }

    result = run_biliup_command(["-u", str(account_file), "login"], interactive=True)
    success = result.returncode == 0
    return {
        "success": success,
        "message": (result.stderr or result.stdout or "").strip() or "Bilibili login completed"
        if success
        else (result.stderr or result.stdout or "").strip() or "Bilibili login failed",
        "account_file": str(account_file),
    }


async def check_bilibili_account(account_name: str) -> bool:
    account_file = resolve_account_file("bilibili", account_name)
    if not account_file.exists():
        return False
    result = run_biliup_command(["-u", str(account_file), "renew"])
    return result.returncode == 0


async def login_tencent_account(account_name: str, headless: bool = True) -> dict:
    account_file = resolve_account_file("tencent", account_name)
    return await tencent_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_tencent_account(account_name: str) -> bool:
    account_file = resolve_account_file("tencent", account_name)
    if not account_file.exists():
        return False
    return await tencent_cookie_auth(str(account_file))


async def login_youtube_account(account_name: str, headless: bool = False) -> dict:
    account_file = resolve_account_file("youtube", account_name)
    return await youtube_setup(str(account_file), handle=True, return_detail=True, headless=headless)


async def check_youtube_account(account_name: str) -> bool:
    account_file = resolve_account_file("youtube", account_name)
    if not account_file.exists():
        return False
    return await youtube_cookie_auth(str(account_file))


async def login_baijiahao_account(account_name: str, headless: bool = True, qrcode_callback=None) -> dict:
    account_file = resolve_account_file("baijiahao", account_name)
    return await baijiahao_setup(
        str(account_file), handle=True, return_detail=True, headless=headless, qrcode_callback=qrcode_callback
    )


async def check_baijiahao_account(account_name: str) -> bool:
    account_file = resolve_account_file("baijiahao", account_name)
    if not account_file.exists():
        return False
    return await baijiahao_cookie_auth(str(account_file))


async def login_alipay_account(account_name: str, headless: bool = True, qrcode_callback=None) -> dict:
    account_file = resolve_account_file("alipay", account_name)
    return await alipay_setup(
        str(account_file), handle=True, return_detail=True, headless=headless, qrcode_callback=qrcode_callback
    )


async def check_alipay_account(account_name: str) -> bool:
    account_file = resolve_account_file("alipay", account_name)
    if not account_file.exists():
        return False
    return await alipay_cookie_auth(str(account_file))


async def login_weibo_account(account_name: str, headless: bool = True, qrcode_callback=None) -> dict:
    account_file = resolve_account_file("weibo", account_name)
    return await weibo_setup(
        str(account_file), handle=True, return_detail=True, headless=headless, qrcode_callback=qrcode_callback
    )


async def check_weibo_account(account_name: str) -> bool:
    account_file = resolve_account_file("weibo", account_name)
    if not account_file.exists():
        return False
    return await weibo_cookie_auth(str(account_file))


async def login_hupu_account(account_name: str, headless: bool = False, qrcode_callback=None) -> dict:
    account_file = resolve_account_file("hupu", account_name)
    return await hupu_setup(
        str(account_file), handle=True, return_detail=True, headless=headless, qrcode_callback=qrcode_callback
    )


async def check_hupu_account(account_name: str) -> bool:
    account_file = resolve_account_file("hupu", account_name)
    if not account_file.exists():
        return False
    return await hupu_cookie_auth(str(account_file))
