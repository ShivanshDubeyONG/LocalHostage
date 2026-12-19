from pathlib import Path

import pytest
import yaml

from localhostage.config import Config, ConfigError, FallbackSignal, is_loopback_url, load_config, parse_config

ROOT = Path(__file__).resolve().parent.parent
MINIMAL = {"local_url": "http://localhost:5173", "live_url": "https://app.example.com", "flow": "f.yaml"}


def with_(**changes):
    data = dict(MINIMAL)
    data.update(changes)
    return data


def test_example_file_loads():
    cfg = load_config(ROOT / "localhostage.example.yaml")
    assert cfg.expected_api_host == "api-v2.example.com"
    assert cfg.live_is_remote is True
    assert cfg.slow_ms == 5000
    assert len(cfg.masks) == 1
    assert cfg.fallback_signal == FallbackSignal("header", "x-fallback", "true")


def test_minimal_gets_defaults():
    cfg = parse_config(MINIMAL)
    assert cfg == Config("http://localhost:5173", "https://app.example.com", "f.yaml",
                         None, True, 5000, [], None)


def test_load_from_file(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(MINIMAL), encoding="utf-8")
    assert load_config(p).flow == "f.yaml"


@pytest.mark.parametrize("key", ["local_url", "live_url", "flow"])
def test_missing_required_field(key):
    data = dict(MINIMAL)
    del data[key]
    with pytest.raises(ConfigError, match=key):
        parse_config(data)


@pytest.mark.parametrize("key", ["local_url", "live_url", "flow"])
def test_required_field_null_or_empty(key):
    for bad in (None, "", "  "):
        with pytest.raises(ConfigError, match=key):
            parse_config(with_(**{key: bad}))


@pytest.mark.parametrize("key", ["local_url", "live_url", "flow"])
def test_required_field_wrong_type(key):
    with pytest.raises(ConfigError, match=key):
        parse_config(with_(**{key: 123}))


@pytest.mark.parametrize("url", ["localhost:5173", "my-app.example.com", "ftp://x.com", "http://"])
def test_bad_url(url):
    with pytest.raises(ConfigError, match="live_url"):
        parse_config(with_(live_url=url))


@pytest.mark.parametrize("value", ["5000", 1.5, True, False, 0, -1, [1]])
def test_bad_slow_ms(value):
    with pytest.raises(ConfigError, match="slow_ms"):
        parse_config(with_(slow_ms=value))


def test_slow_ms_valid():
    assert parse_config(with_(slow_ms=250)).slow_ms == 250


def test_bad_types_for_optional_fields():
    with pytest.raises(ConfigError, match="expected_api_host"):
        parse_config(with_(expected_api_host=["a"]))
    with pytest.raises(ConfigError, match="masks"):
        parse_config(with_(masks="abc"))
    with pytest.raises(ConfigError, match="masks"):
        parse_config(with_(masks=[1]))
    with pytest.raises(ConfigError, match="live_is_remote"):
        parse_config(with_(live_is_remote="yes"))


def test_invalid_regex_in_masks():
    with pytest.raises(ConfigError, match="'masks' item 1 is not a valid regex"):
        parse_config(with_(masks=["ok", "("]))


def test_valid_masks():
    assert parse_config(with_(masks=[r"\d+"])).masks == [r"\d+"]


@pytest.mark.parametrize("url", [
    "http://localhost:5173", "http://localhost", "http://127.0.0.1:3000/x",
    "http://[::1]:8080/", "HTTP://LOCALHOST:80",
])
def test_loopback_urls(url):
    assert is_loopback_url(url)
    assert parse_config(with_(live_url=url)).live_is_remote is False


@pytest.mark.parametrize("url", [
    "https://app.example.com", "https://app.example.com:8443/x", "http://192.168.1.5:3000",
    "http://localhost.example.com",
])
def test_remote_urls(url):
    assert not is_loopback_url(url)
    assert parse_config(with_(live_url=url)).live_is_remote is True


def test_explicit_remote_overrides_detection():
    assert parse_config(with_(live_url="https://app.example.com", live_is_remote=False)).live_is_remote is False
    assert parse_config(with_(live_url="http://localhost:3000", live_is_remote=True)).live_is_remote is True


def test_explicit_null_means_detect():
    assert parse_config(with_(live_is_remote=None)).live_is_remote is True


def test_fallback_header_and_json_field():
    cfg = parse_config(with_(fallback_signal={"header": "x-fallback", "value": "true"}))
    assert cfg.fallback_signal == FallbackSignal("header", "x-fallback", "true")
    cfg = parse_config(with_(fallback_signal={"json_field": "mode", "value": "demo"}))
    assert cfg.fallback_signal == FallbackSignal("json_field", "mode", "demo")


@pytest.mark.parametrize("signal, expected", [
    ("nope", "fallback_signal"),
    ({"value": "true"}, "exactly one"),
    ({"header": "a", "json_field": "b", "value": "x"}, "exactly one"),
    ({"header": "a"}, "fallback_signal.value"),
    ({"header": "a", "value": True}, "fallback_signal.value"),
    ({"header": 5, "value": "x"}, "fallback_signal.header"),
    ({"header": "a", "value": "x", "extra": 1}, "unknown keys"),
])
def test_bad_fallback_signal(signal, expected):
    with pytest.raises(ConfigError, match=expected):
        parse_config(with_(fallback_signal=signal))


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="Cannot read"):
        load_config(tmp_path / "nope.yaml")


def test_directory_instead_of_file(tmp_path):
    with pytest.raises(ConfigError, match="Cannot read"):
        load_config(tmp_path)


def test_invalid_yaml(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("local_url: [\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config(p)


@pytest.mark.parametrize("text", ["", "null\n", "yes\n", "- a\n- b\n"])
def test_non_mapping_file(tmp_path, text):
    p = tmp_path / "c.yaml"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_config(p)
