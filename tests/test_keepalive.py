"""视频号保活：配置读写、登录态判定、Cookie 回写与调度节流。"""

import asyncio
import json
from pathlib import Path

import pytest

from myUtils import keepalive, keepalive_api


class _FakeResponse:
    def __init__(self, payload, ok=True, status=200):
        self._payload = payload
        self.ok = ok
        self.status = status

    async def json(self):
        return self._payload


class _FakeRequest:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


class _FakeContext:
    """只实现 _check_login 用到的两个异步接口。"""

    def __init__(self, response, cookies=None):
        self.request = _FakeRequest(response)
        self._cookies = cookies if cookies is not None else []

    async def cookies(self):
        return self._cookies


def _login_check(payload, ok=True, status=200, cookies=None):
    context = _FakeContext(_FakeResponse(payload, ok, status), cookies)
    return asyncio.run(keepalive._check_login(context)), context


def test_config_defaults_when_nothing_stored(db_path):
    config = keepalive.load_config()

    assert config["enabled"] is False
    assert config["intervalMinutes"] == keepalive.DEFAULT_INTERVAL_MINUTES
    assert config["lastRunAt"] == ""


def test_update_config_persists_and_resets_next_run(db_path):
    keepalive.update_config(enabled=True, interval_minutes=15)
    keepalive._set(keepalive_next_run_at="2099-01-01 00:00:00")

    config = keepalive.update_config(interval_minutes=30)

    assert config["enabled"] is True
    assert config["intervalMinutes"] == 30
    assert config["nextRunAt"] == ""


@pytest.mark.parametrize("value", ["5", "1441", "abc", None])
def test_parse_interval_rejects_out_of_range(db_path, value):
    with pytest.raises(ValueError):
        keepalive._parse_interval(value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", True), ("true", True), ("off", False), ("no", False), (0, False), (True, True)],
)
def test_as_bool_reads_strings_and_booleans(value, expected):
    assert keepalive._as_bool(value) is expected


def test_check_login_returns_when_finder_present():
    checked, context = _login_check(
        {"data": {"finderUser": {"finderUsername": "finder"}}},
        cookies=[{"name": "wxuin", "value": "42"}],
    )

    assert checked is None
    _url, kwargs = context.request.calls[0]
    assert kwargs["headers"]["x-wechat-uin"] == "42"


def test_check_login_raises_when_finder_missing():
    with pytest.raises(keepalive.LoginInvalidError):
        _login_check({"data": {"finderUser": {}}})


def test_check_login_raises_on_protocol_errors():
    with pytest.raises(RuntimeError, match="HTTP 500"):
        _login_check({}, ok=False, status=500)
    with pytest.raises(RuntimeError, match="参数错误"):
        _login_check({"errCode": 1, "errMsg": "参数错误"})


def test_parse_time_handles_invalid_values():
    assert keepalive._parse_time("不是时间") is None
    assert keepalive._parse_time(None) is None
    assert keepalive._parse_time("2026-01-01 00:00:00") is not None


def test_is_due_when_never_run_or_past(db_path):
    assert keepalive._is_due() is True
    keepalive._set(keepalive_next_run_at="2099-01-01 00:00:00")
    assert keepalive._is_due() is False


def test_next_run_at_uses_configured_interval(db_path):
    keepalive.update_config(interval_minutes=60)
    now = keepalive.datetime(2026, 1, 1, 12, 0, 0)

    later = keepalive._next_run_at(now)

    assert 54 <= (later - now).total_seconds() / 60 <= 66


def test_sync_cookie_file_writes_only_on_change(tmp_path):
    cookie_path = tmp_path / "cookie.json"
    state = {"cookies": [{"name": "sid", "value": "1"}]}

    assert keepalive._sync_cookie_file(cookie_path, {}) is False
    assert keepalive._sync_cookie_file(cookie_path, state) is True
    assert keepalive._sync_cookie_file(cookie_path, state) is False
    assert json.loads(cookie_path.read_text(encoding="utf-8")) == state


def test_sync_cookie_file_rewrites_broken_local_file(tmp_path):
    cookie_path = tmp_path / "cookie.json"
    cookie_path.write_text("not json", encoding="utf-8")

    assert keepalive._sync_cookie_file(cookie_path, {"cookies": [{"name": "a"}]}) is True


def test_run_once_reports_busy_when_already_locked():
    keepalive._job_lock.acquire()
    try:
        assert keepalive.run_once()["result"] == "busy"
    finally:
        keepalive._job_lock.release()


def test_run_once_records_outcome(db_path, monkeypatch):
    monkeypatch.setattr(keepalive, "_run_accounts", lambda: {"result": "ok", "message": "好"})

    outcome = keepalive.run_once()

    assert outcome["result"] == "ok"
    assert keepalive.load_config()["lastResult"] == "ok"


def test_run_once_recovers_from_unexpected_error(db_path, monkeypatch):
    def boom():
        raise RuntimeError("炸了")

    monkeypatch.setattr(keepalive, "_run_accounts", boom)

    outcome = keepalive.run_once()

    assert outcome["result"] == "error"
    assert "炸了" in outcome["message"]


def test_tick_skips_when_disabled_or_not_due(db_path, monkeypatch):
    calls = []
    monkeypatch.setattr(keepalive, "run_once", lambda: calls.append(1))

    keepalive._tick()
    keepalive.update_config(enabled=True, interval_minutes=60)
    keepalive._set(keepalive_next_run_at="2099-01-01 00:00:00")
    keepalive._tick()

    assert calls == []


def test_tick_runs_when_due(db_path, monkeypatch):
    calls = []
    monkeypatch.setattr(keepalive, "run_once", lambda: calls.append(1))
    keepalive.update_config(enabled=True, interval_minutes=60)
    keepalive._set(keepalive_next_run_at="2000-01-01 00:00:00")

    keepalive._tick()

    assert calls == [1]


@pytest.mark.parametrize(
    ("outcomes", "expected"),
    [
        ([("ok", "a"), ("ok", "b")], "ok"),
        ([("ok", "a"), ("invalid", "b")], "invalid"),
        ([("error", "a"), ("invalid", "b")], "error"),
    ],
)
def test_merge_outcomes_prefers_worst(outcomes, expected):
    assert keepalive._merge_outcomes(outcomes)["result"] == expected


def test_tencent_accounts_filters_by_platform(sql):
    sql("INSERT INTO user_name (userName) VALUES ('视频号')")
    sql("INSERT INTO user_info (type, filePath, userName) VALUES (2, 'wx.json', '视频号')")
    sql("INSERT INTO user_name (userName) VALUES ('抖音')")
    sql("INSERT INTO user_info (type, filePath, userName) VALUES (3, 'dy.json', '抖音')")

    rows = keepalive._tencent_accounts()

    assert [row[2] for row in rows] == ["视频号"]


def test_run_account_reports_missing_cookie(tmp_path, monkeypatch, sql):
    sql("INSERT INTO user_name (userName) VALUES ('视频号')")
    sql("INSERT INTO user_info (type, filePath, userName) VALUES (2, 'wx.json', '视频号')")
    monkeypatch.setattr(keepalive, "resolve_cookie_path", lambda _p: Path(tmp_path) / "missing.json")

    result, message = keepalive._run_account((1, "wx.json", "视频号"))

    assert result == "invalid"
    assert "Cookie 文件不存在" in message
    assert sql("SELECT status FROM user_info")[0]["status"] == 0


def test_run_account_keeps_status_on_exception(tmp_path, monkeypatch, sql):
    cookie = tmp_path / "wx.json"
    cookie.write_text("{}", encoding="utf-8")
    sql("INSERT INTO user_name (userName) VALUES ('视频号')")
    sql("INSERT INTO user_info (type, filePath, userName, status) VALUES (2, 'wx.json', '视频号', 1)")
    monkeypatch.setattr(keepalive, "resolve_cookie_path", lambda _p: cookie)

    async def boom(_cookie_path):
        raise RuntimeError("网络不通")

    monkeypatch.setattr(keepalive, "_touch_account", boom)

    result, message = keepalive._run_account((1, "wx.json", "视频号"))

    assert result == "error"
    assert "网络不通" in message
    assert sql("SELECT status FROM user_info")[0]["status"] == 1


def test_run_account_writes_cookie_timestamp(tmp_path, monkeypatch, db_path):
    cookie = tmp_path / "wx.json"
    cookie.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(keepalive, "resolve_cookie_path", lambda _p: cookie)

    async def ok(_cookie_path):
        return True, "登录态有效，Cookie 已刷新", True

    monkeypatch.setattr(keepalive, "_touch_account", ok)

    result, message = keepalive._run_account((1, "wx.json", "视频号"))

    assert result == "ok"
    assert "Cookie 已刷新" in message
    assert keepalive.load_config()["lastCookieWriteAt"]


def test_run_accounts_reports_skipped_without_accounts(db_path):
    assert keepalive._run_accounts()["result"] == "skipped"


def test_safe_record_swallows_failure(monkeypatch):
    def boom(_outcome):
        raise RuntimeError("写不进去")

    monkeypatch.setattr(keepalive, "_record", boom)
    keepalive._safe_record({"result": "ok", "message": "x"})


def test_keepalive_api_reads_and_updates_config(client, db_path):
    assert client.get("/keepalive/config").get_json()["data"]["enabled"] is False

    updated = client.post("/keepalive/config", json={"enabled": True, "intervalMinutes": 20})
    assert updated.get_json()["data"]["intervalMinutes"] == 20


def test_keepalive_api_rejects_bad_interval(client, db_path):
    response = client.post("/keepalive/config", json={"intervalMinutes": 3})

    assert response.status_code == 400
    assert "保活间隔需在" in response.get_json()["msg"]


def test_keepalive_api_runs_once(client, db_path, monkeypatch):
    monkeypatch.setattr(keepalive, "run_once", lambda: {"result": "ok", "message": "好"})

    assert client.post("/keepalive/run").get_json()["data"]["result"] == "ok"
