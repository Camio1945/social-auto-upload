"""CLI 账号动作：B 站登录/校验依赖外部命令，这里只验证分支与结果映射。"""

import asyncio
import subprocess
from pathlib import Path

import pytest

from sau_cli import accounts


@pytest.fixture
def account(tmp_path, monkeypatch):
    path = tmp_path / "bilibili.json"
    monkeypatch.setattr(accounts, "resolve_account_file", lambda *_args: path)
    return path


def _result(returncode, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def test_bilibili_login_requires_interactive_terminal(account, monkeypatch):
    monkeypatch.setattr(accounts, "has_interactive_terminal", lambda: False)

    result = asyncio.run(accounts.login_bilibili_account("小号"))

    assert result["success"] is False
    assert "interactive terminal" in result["message"]
    assert result["account_file"] == str(account)


def test_bilibili_login_returns_command_output(account, monkeypatch):
    monkeypatch.setattr(accounts, "has_interactive_terminal", lambda: True)
    monkeypatch.setattr(accounts, "run_biliup_command", lambda args, interactive=False: _result(0, "扫码成功"))

    result = asyncio.run(accounts.login_bilibili_account("小号"))

    assert result["success"] is True
    assert result["message"] == "扫码成功"


def test_bilibili_login_reports_failure(account, monkeypatch):
    monkeypatch.setattr(accounts, "has_interactive_terminal", lambda: True)
    monkeypatch.setattr(
        accounts, "run_biliup_command", lambda args, interactive=False: _result(1, "", "登录已经过期")
    )

    result = asyncio.run(accounts.login_bilibili_account("小号"))

    assert result["success"] is False
    assert result["message"] == "登录已经过期"


def test_bilibili_login_uses_default_messages(account, monkeypatch):
    monkeypatch.setattr(accounts, "has_interactive_terminal", lambda: True)
    monkeypatch.setattr(accounts, "run_biliup_command", lambda args, interactive=False: _result(0))

    assert asyncio.run(accounts.login_bilibili_account("小号"))["message"] == "Bilibili login completed"


def test_bilibili_check_requires_account_file(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "resolve_account_file", lambda *_args: tmp_path / "none.json")

    assert asyncio.run(accounts.check_bilibili_account("小号")) is False


def test_bilibili_check_uses_renew(account, monkeypatch):
    account.write_text("{}", encoding="utf-8")
    seen = []

    def fake_run(arguments):
        seen.append(arguments)
        return _result(0)

    monkeypatch.setattr(accounts, "run_biliup_command", fake_run)

    assert asyncio.run(accounts.check_bilibili_account("小号")) is True
    assert seen[0][-1] == "renew"
    assert Path(seen[0][1]) == account
