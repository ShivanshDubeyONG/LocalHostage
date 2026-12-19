import re

import pytest

from localhostage.capture import RequestRecord
from localhostage.compare import extract_host, mask_text, pair_requests, request_key


def req(url: str, method: str = "GET", status: int | None = 200) -> RequestRecord:
    return RequestRecord(method=method, url=url, resource_type="fetch", status=status)


# masks

def test_uuid_lower_and_upper():
    assert mask_text("id=123e4567-e89b-12d3-a456-426614174000") == "id=<uuid>"
    assert mask_text("ID=123E4567-E89B-12D3-A456-426614174000!") == "ID=<uuid>!"


def test_uuid_wrong_shape_is_kept():
    assert mask_text("123e4567-e89b-12d3-a456") == "123e4567-e89b-12d3-a456"


@pytest.mark.parametrize(
    "stamp",
    [
        "2024-01-02T03:04:05Z",
        "2024-01-02T03:04:05.123Z",
        "2024-01-02T03:04:05.123456+00:00",
        "2024-01-02T03:04:05-0530",
        "2024-01-02 03:04:05",
        "2024-01-02T03:04:05",
    ],
)
def test_timestamps(stamp):
    assert mask_text(f"at {stamp} done") == "at <time> done"


def test_date_only_is_kept():
    assert mask_text("on 2024-01-02") == "on 2024-01-02"


def test_two_runs_with_different_volatile_text_match():
    a = '{"id":"123e4567-e89b-12d3-a456-426614174000","t":"2024-01-02T03:04:05Z"}'
    b = '{"id":"AAAAAAAA-e89b-12d3-a456-426614174999","t":"2025-06-07T08:09:10.5+01:00"}'
    assert mask_text(a) == mask_text(b)


def test_config_masks_applied_after_defaults():
    assert mask_text("order 12345 ok", [r"\d{5}"]) == "order <masked> ok"
    assert mask_text("a1 b2", [r"a\d", r"b\d"]) == "<masked> <masked>"


def test_no_config_masks_is_fine():
    assert mask_text("plain", None) == "plain"
    assert mask_text("plain", []) == "plain"


def test_invalid_config_regex_raises_when_built_by_hand():
    # config.py rejects this earlier; this only covers a hand-built Config
    with pytest.raises(re.error):
        mask_text("x", ["("])


# host extraction

@pytest.mark.parametrize(
    "url, host",
    [
        ("http://localhost:3000/a?q=1", "localhost:3000"),
        ("https://Example.COM/a", "example.com"),
        ("https://example.com:443/a", "example.com:443"),
        ("http://example.com:80", "example.com:80"),
        ("http://[::1]:8000/p", "[::1]:8000"),
        ("http://[::1]/p", "[::1]"),
        ("http://user:pw@host.test:81/", "host.test:81"),
        ("http://host.test:bad/", "host.test"),
        ("data:text/plain,hi", ""),
        ("about:blank", ""),
        ("", ""),
    ],
)
def test_extract_host(url, host):
    assert extract_host(url) == host


# pairing

def test_request_key_ignores_host_query_and_trailing_slash():
    assert request_key(req("http://localhost:3000/api/x/?t=1")) == ("GET", "/api/x")
    assert request_key(req("https://api.example.com/api/x")) == ("GET", "/api/x")
    assert request_key(req("https://a.com")) == ("GET", "/")
    assert request_key(req("https://a.com/", method="post")) == ("POST", "/")


def test_pairing_with_differing_hosts():
    local = [req("http://localhost:3000/api/a"), req("http://localhost:3000/api/b", "POST")]
    live = [req("https://app.example.com/api/b", "POST"), req("https://app.example.com/api/a")]
    result = pair_requests(local, live)
    assert [(a.url, b.url) for a, b in result.pairs] == [
        ("http://localhost:3000/api/a", "https://app.example.com/api/a"),
        ("http://localhost:3000/api/b", "https://app.example.com/api/b"),
    ]
    assert result.only_local == [] and result.only_live == []


def test_method_must_match():
    result = pair_requests([req("http://l/x", "GET")], [req("http://r/x", "POST")])
    assert result.pairs == []
    assert len(result.only_local) == 1 and len(result.only_live) == 1


def test_repeated_key_pairs_in_order():
    l1, l2 = req("http://l/x", status=200), req("http://l/x", status=201)
    r1, r2 = req("http://r/x", status=500), req("http://r/x", status=None)
    result = pair_requests([l1, l2], [r1, r2])
    assert result.pairs == [(l1, r1), (l2, r2)]


def test_unequal_counts_leave_the_extras_unpaired():
    l1, l2, l3 = req("http://l/x"), req("http://l/x"), req("http://l/only")
    r1 = req("http://r/x")
    result = pair_requests([l1, l2, l3], [r1])
    assert result.pairs == [(l1, r1)]
    assert result.only_local == [l2, l3]
    assert result.only_live == []


def test_only_live_keeps_live_order():
    r1, r2 = req("http://r/a"), req("http://r/b")
    result = pair_requests([], [r1, r2])
    assert result.only_live == [r1, r2]


def test_unfinished_requests_still_pair():
    pending = req("http://l/slow", status=None)
    result = pair_requests([pending], [req("http://r/slow", status=200)])
    assert len(result.pairs) == 1
    assert result.pairs[0][0].status is None


def test_identical_records_are_not_confused():
    # equal dataclasses: pairing must track objects, not compare by value
    a, b = req("http://r/x"), req("http://r/x")
    result = pair_requests([req("http://l/x")], [a, b])
    assert result.only_live == [b]
    assert result.only_live[0] is b
