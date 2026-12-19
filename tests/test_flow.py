from pathlib import Path

import pytest

from localhostage.flow import DEFAULT_VARIANT, FlowError, Step, Variant, expand_steps, load_flow, parse_flow

ROOT = Path(__file__).resolve().parent.parent


def flow_data(**changes):
    data = {"name": "t", "steps": [{"goto": "/"}]}
    data.update(changes)
    return data


def test_example_file_loads():
    flow = load_flow(ROOT / "flows" / "example.flow.yaml")
    assert flow.name == "ask a question"
    assert [s.kind for s in flow.steps] == ["goto", "fill", "click", "wait_for", "capture"]
    assert [v.name for v in flow.variants] == ["a", "b"]
    assert flow.steps[4].args == {"name": "answer", "selector": "#answer"}


def test_all_step_forms_parse():
    flow = parse_flow(flow_data(steps=[
        {"goto": "/x"}, {"fill": {"selector": "#q", "value": "hi"}}, {"click": "#b"},
        {"wait_for": "#r"}, {"capture": {"name": "out", "selector": "#r"}},
    ]))
    assert flow.steps[0] == Step("goto", {"value": "/x"})
    assert flow.steps[1] == Step("fill", {"selector": "#q", "value": "hi"})
    assert flow.steps[2] == Step("click", {"value": "#b"})


def test_substitution_per_variant():
    flow = load_flow(ROOT / "flows" / "example.flow.yaml")
    a = expand_steps(flow, flow.variants[0])
    b = expand_steps(flow, flow.variants[1])
    assert a[1].args["value"] == "What is the capital of France?"
    assert b[1].args["value"] == "How do magnets work?"
    assert flow.steps[1].args["value"] == "${q}"  # original is not modified


def test_substitution_inside_longer_text():
    flow = parse_flow(flow_data(
        steps=[{"goto": "/u/${id}?x=${id}"}],
        variants=[{"name": "v", "values": {"id": "7"}}]))
    assert expand_steps(flow, flow.variants[0])[0].args["value"] == "/u/7?x=7"


def test_no_variants_runs_once():
    flow = parse_flow(flow_data())
    assert flow.variants == [Variant(DEFAULT_VARIANT, {})]
    assert expand_steps(flow, flow.variants[0])[0].args["value"] == "/"


def test_placeholder_without_value_is_an_error():
    with pytest.raises(FlowError, match=r"\$\{q\}.*variant 'a'.*'q'"):
        parse_flow(flow_data(steps=[{"click": "${q}"}], variants=[{"name": "a", "values": {"z": "1"}}]))


def test_placeholder_with_no_variants_is_an_error():
    with pytest.raises(FlowError, match=r"\$\{q\}.*'default'"):
        parse_flow(flow_data(steps=[{"click": "${q}"}]))


def test_unknown_step_names_step_and_lists_valid():
    with pytest.raises(FlowError) as e:
        parse_flow(flow_data(steps=[{"goto": "/"}, {"hover": "#x"}]))
    msg = str(e.value)
    assert "steps item 1" in msg and "'hover'" in msg
    for valid in ("goto", "fill", "click", "wait_for", "capture"):
        assert valid in msg


@pytest.mark.parametrize("steps, match", [
    ([{"goto": "/", "click": "#a"}], "exactly one step name"),
    ([{}], "exactly one step name"),
    (["goto"], "exactly one step name"),
    ([{"goto": True}], "goto.*Put quotes"),
    ([{"wait_for": 123}], "wait_for.*Put quotes"),
    ([{"click": None}], "click.*non-empty string"),
    ([{"fill": "#q"}], "fill.*mapping"),
    ([{"fill": {"selector": "#q"}}], "fill.*missing value"),
    ([{"fill": {"selector": "#q", "value": 42}}], "'value'.*Put quotes"),
    ([{"capture": {"name": "a", "selector": "#r", "extra": "x"}}], "unknown keys"),
    ([], "non-empty list"),
])
def test_bad_steps(steps, match):
    with pytest.raises(FlowError, match=match):
        parse_flow(flow_data(steps=steps))


def test_missing_steps_key():
    with pytest.raises(FlowError, match="'steps'"):
        parse_flow({"name": "x"})


@pytest.mark.parametrize("variants, match", [
    ([], "non-empty list"),
    ("a", "non-empty list"),
    (["a"], "variants item 0 must be a mapping"),
    ([{"values": {}}], "'name'"),
    ([{"name": "a", "values": [1]}], "'values' must be a mapping"),
    ([{"name": "a", "values": {"q": True}}], "Put quotes"),
    ([{"name": "a", "oops": 1}], "unknown keys"),
    ([{"name": "a"}, {"name": "a"}], "unique"),
])
def test_bad_variants(variants, match):
    with pytest.raises(FlowError, match=match):
        parse_flow(flow_data(variants=variants))


@pytest.mark.parametrize("data", [None, ["a"], "text"])
def test_non_mapping_flow(data):
    with pytest.raises(FlowError, match="YAML mapping"):
        parse_flow(data)


def test_empty_file(tmp_path):
    f = tmp_path / "e.yaml"
    f.write_text("", encoding="utf-8")
    with pytest.raises(FlowError, match="YAML mapping"):
        load_flow(f)


def test_unquoted_placeholder_in_braces_is_reported(tmp_path):
    f = tmp_path / "u.yaml"
    f.write_text("steps:\n  - fill: {selector: a, value: ${q}}\n", encoding="utf-8")
    with pytest.raises(FlowError, match="not valid YAML"):
        load_flow(f)


def test_missing_file(tmp_path):
    with pytest.raises(FlowError, match="Cannot read flow file"):
        load_flow(tmp_path / "nope.yaml")
