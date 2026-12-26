import time
from unittest.mock import Mock

import pytest
import requests

from lfrx import opencode as oc
from lfrx.common import Stop

FREE = {
    "providerID": "opencode",
    "id": oc.FREE,
    "modelID": oc.FREE,
    "enabled": True,
    "limit": {"context": 200000, "output": 32000},
    "cost": [{"input": 0, "output": 0, "cache": {"read": 0, "write": 0}}],
    "variants": [{"id": "max", "settings": {"reasoningEffort": "max"}}],
}


def response(http_status=200, **data):
    res = Mock(status_code=http_status)
    res.json.return_value = data
    return res


@pytest.mark.parametrize(
    "override",
    [
        {"cost": []},
        {"cost": None},
        {"cost": [{"input": 1, "output": 0}]},
        {"cost": [{"input": 0, "output": 2}]},
        {"cost": [{"input": 0, "output": 0, "cache": {"read": 1}}]},
        {"cost": [{}]},
        {"enabled": False},
        {"variants": [{"id": "low"}]},
        {"modelID": "paid"},
        {"providerID": "other"},
        {"id": "paid"},
    ],
)
def test_fail_closed(override):
    with pytest.raises(Stop):
        oc.check_free(FREE | override)


def test_catalog():
    http = Mock()
    http.get.return_value = response(data=[FREE])
    assert oc.catalog(http, "local") == FREE


def test_request_contract():
    http = Mock()
    http.post.return_value = response(data={"text": "answer"})
    assert oc.generate_text(http, "base", oc.MODEL, "task", 0) == "answer"
    http.post.assert_called_once_with(
        "base/api/experimental/generate/text",
        json={
            "model": {"id": "deepseek-v4.1-flash-free", "providerID": "opencode", "variant": "max"},
            "prompt": "task",
        },
        allow_redirects=False,
        timeout=(5, 300),
    )


def test_cold_start(monkeypatch):
    http = Mock()
    http.post.side_effect = [
        response(404, message="Model not found: opencode/deepseek"),
        response(data={"text": "ready"}),
    ]
    monkeypatch.setattr(oc.time, "sleep", lambda _: None)
    assert oc.generate_text(http, "base", oc.MODEL, "task", time.monotonic() + 2) == "ready"
    assert http.post.call_count == 2


@pytest.mark.parametrize("status", [302, 401, 403, 404, 500, 503])
def test_no_retry(status):
    http = Mock()
    http.post.return_value = response(status, message="Endpoint missing")
    with pytest.raises(Stop):
        oc.generate_text(http, "base", oc.MODEL, "task", time.monotonic() + 10)
    assert http.post.call_count == 1


def test_quota_no_retry():
    http = Mock()
    http.post.return_value = response(429, reason="rate_limit", retryAfterMs=120000)
    with pytest.raises(oc.Quota, match="2 min"):
        oc.generate_text(http, "base", oc.MODEL, "task", time.monotonic() + 10)
    assert http.post.call_count == 1


def test_invalid_body():
    res = requests.Response()
    res.status_code = 429
    res._content = b"rate limited"
    with pytest.raises(oc.Quota):
        oc.reply(res)


@pytest.mark.parametrize("data", [{}, [], None, {"text": ""}, {"text": "   "}, {"text": []}])
def test_invalid_text(data):
    http = Mock()
    http.post.return_value = response(data=data)
    with pytest.raises(Stop, match="no model text"):
        oc.generate_text(http, "base", oc.MODEL, "task", 0)


def test_mislabeled_variant():
    with pytest.raises(Stop):
        oc.check_free(FREE | {"variants": [{"id": "max", "settings": {"reasoningEffort": "low"}}]})


@pytest.mark.parametrize(
    "cost", [{"input": False, "output": 0}, {"input": 0, "output": 0, "cache": {"write": None}}]
)
def test_bad_zero_types(cost):
    with pytest.raises(Stop):
        oc.check_free(FREE | {"cost": [cost]})


@pytest.mark.parametrize(
    "limit",
    [
        {},
        {"context": True, "output": 1},
        {"context": 100, "output": 100},
        {"context": 50, "output": 10, "input": -1},
    ],
)
def test_model_limits_invalid(limit):
    with pytest.raises(Stop):
        oc.budget({"limit": limit})


def test_route_budget():
    assert oc.budget({"limit": {"context": 200000, "output": 32000}}) == 160000
    assert oc.budget({"limit": {"context": 32000, "output": 4000, "input": 20000}}) == 18000


def test_catalog_without_generation(monkeypatch):
    import contextlib

    from lfrx import cli

    http = Mock()
    http.get.return_value = response(data=[FREE | {"limit": {"context": 200000, "output": 32000}}])
    monkeypatch.setattr(oc, "private_server", lambda p: contextlib.nullcontext((http, "local")))
    assert cli.main(["--catalog"]) == 0
    http.post.assert_not_called()
    with oc.server(None) as generate:
        assert generate.context_window == 160000


def test_free_discovery_recovers_timeout_empty_and_unavailable(monkeypatch):
    http = Mock()
    http.get.side_effect = [requests.Timeout(), response(503), response(data=[]), response(data=[FREE])]
    monkeypatch.setattr(oc.time, "sleep", lambda _: None)
    assert oc.catalog(http, "base") == FREE
    assert http.get.call_count == 4
    http.post.assert_not_called()


def test_free_discovery_bound(monkeypatch):
    http = Mock()
    http.get.return_value = response(data=[])
    monkeypatch.setattr(oc.time, "monotonic", iter([0, 1, 91]).__next__)
    with pytest.raises(Stop, match="90 seconds"):
        oc.catalog(http, "base")


def test_catalog_never_retries_quota():
    http = Mock()
    http.get.return_value = response(429, retryAfterMs=90000)
    with pytest.raises(oc.Quota):
        oc.catalog(http, "base")
    assert http.get.call_count == 1


@pytest.fixture
def service(monkeypatch):
    import contextlib

    http = Mock()
    http.get.return_value = response(data=[FREE])
    monkeypatch.setattr(oc, "private_server", lambda _: contextlib.nullcontext((http, "base")))
    return http


def test_strict_deepseek(service, monkeypatch):
    other = FREE | dict(id="another-free", modelID="another-free")
    service.get.return_value = response(data=[other, FREE | dict(variants=[])])
    with pytest.raises(Stop, match="Max"):
        with oc.server(None):
            pytest.fail()
    service.post.assert_not_called()


def test_retry_real_shape_and_no_double_action(service, monkeypatch, tmp_path):
    import json

    from lfrx import cli

    wait = Mock()
    monkeypatch.setattr(oc, "time", Mock(wraps=time, sleep=wait))
    service.post.side_effect = [
        response(
            502, _tag="ProviderRequestError", reason="rate_limit", status=429, retryAfterMs=4015000
        ),
        response(data={"text": "```python\ndef add(a, b):\n    return a + b\n```"}),
    ]
    path = tmp_path / "live.json"
    assert cli.main(["--test-agent", "--wait", "--report", str(path)]) == 0
    record = json.loads(path.read_text())
    assert record["model"] == oc.MODEL and record["status"] == "Verified"
    assert record["edits"] == record["calls"] == 1
    assert record["provider_attempts"] == [
        {"status": 429, "retry_after_seconds": 4015},
        {"status": 200},
    ]
    wait.assert_called_once_with(4016)
    assert service.get.call_count == service.post.call_count == 2
    first, second = service.post.call_args_list
    assert first == second and first.kwargs["json"]["model"] == oc.MODEL


@pytest.mark.parametrize("ms,count", [(100, 2), (0, 1), (7200001, 1), (None, 1), (True, 1), ("bad", 1)])
def test_retry_bounded(service, monkeypatch, ms, count):
    monkeypatch.setattr(oc.time, "sleep", lambda _: None)
    service.post.return_value = response(429, retryAfterMs=ms)
    with oc.server(None, wait=True) as generate, pytest.raises(oc.Quota):
        generate("x")
    assert service.post.call_count == count


def test_no_retry_on_refusal(service):
    service.post.return_value = response(502, _tag="ProviderRequestError", status=403, retryAfterMs=50)
    with oc.server(None, wait=True) as generate, pytest.raises(Stop, match="403"):
        generate("a")
    assert service.post.call_count == 1


def test_recheck_before_retry(service, monkeypatch):
    monkeypatch.setattr(oc.time, "sleep", lambda _: None)
    service.get.side_effect = [response(data=[FREE]), response(data=[FREE | dict(enabled=False)])]
    service.post.return_value = response(429, retryAfterMs=1000)
    with oc.server(None, wait=True) as generate, pytest.raises(Stop, match="disabled"):
        generate("a")
    assert service.post.call_count == 1


def test_header_and_body_delays():
    r = response(429, retryAfterMs=1234)
    r.headers = {"Retry-After": "4"}
    with pytest.raises(oc.Quota) as error:
        oc.reply(r)
    assert error.value.seconds == 4
    r.headers = {"Retry-After": "invalid"}
    assert oc.cooldown({"retryAfterMs": 1234}, r) == 2


def test_test_agent_isolated(tmp_path, service):
    from lfrx import cli

    with pytest.raises(SystemExit):
        cli.main(["--test-agent", "--verify", "exit 0"])
    service.post.return_value = response(
        data={"text": "```python\ndef add(a, b):\n    return 123\n```"}
    )
    assert cli.main(["--test-agent", "-C", str(tmp_path)]) != 0
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "argv", [["--local"], ["--model", "other-free"], ["--model", "deepseek-v4.1-flash"]]
)
def test_cli_pinned(argv):
    from lfrx import cli

    with pytest.raises(SystemExit):
        cli.main(argv)
