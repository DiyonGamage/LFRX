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
    "cost": [{"input": 0, "output": 0, "cache": {"read": 0, "write": 0}}],
    "variants": [{"id": "max", "settings": {"reasoningEffort": "max"}}],
}


def response(status=200, **data):
    res = Mock(status_code=status)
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
