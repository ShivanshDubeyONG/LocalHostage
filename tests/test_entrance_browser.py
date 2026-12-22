"""The entrance of New Check, frame by frame: what the browser draws, when, and that the form never waits for it."""
from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Page

from tests.test_dashboard_browser import env  # noqa: F401  (env is a fixture)
from tests.test_new_check_browser import words
from tests.test_saved_flows import add_flow

pytestmark = pytest.mark.browser

# written down on every frame the browser draws, from the first one: where each part is, and whether the form moved
WATCH = """(() => { const log = window.__frames = [];
    const still = 'h1, .check-form input, .run-button, .form-foot summary, .form-foot a, .dash-nav a, .artwork';
    const style = s => getComputedStyle(document.querySelector(s));
    const matrix = s => new DOMMatrix(style(s).transform), down = (word, n) => matrix(`.art-wide.art-local .art-word-${word} > g > g:nth-child(${n}) path`).m42;
    const frame = () => { if (document.querySelector('.site-footer')) log.push({t: performance.now(), shown: style('.artwork').visibility === 'visible',
            down: [down(1, 1), down(1, 5), down(2, 1), down(2, 7)], live: matrix('.art-window').m41, ground: matrix('.art-ground').m41,
            loose: style('.art-wide .art-loose').transform,
            form: [...document.querySelectorAll(still)].map(e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height, getComputedStyle(e).opacity].join(); }).join('|')});
        if (performance.now() < 6000) requestAnimationFrame(frame); };
    requestAnimationFrame(frame); })()"""
# a browser that has just been opened computes one frame and then needs a while before anything is on the screen
SLOW_START = """(() => { const wait = () => { if (!window.__frames.length) return requestAnimationFrame(wait);
    const t = performance.now(); while (performance.now() - t < 900); }; requestAnimationFrame(wait); })()"""


def entrance(env: dict, *scripts: str) -> list[dict]:  # noqa: F811
    page = env["page"].context.browser.new_page()
    try:
        page.set_viewport_size({"width": 1280, "height": 800})
        for script in (WATCH, *scripts):
            page.add_init_script(script)
        page.goto(f"{env['dash']}/")
        page.wait_for_timeout(4500)  # the page's policy forbids waiting for an expression, and the entrance ends well before this
        return page.evaluate("window.__frames")
    finally:
        page.close()


def test_entrance_raises_the_name_crosses_it_with_live_and_comes_back(env: dict) -> None:  # noqa: F811
    frames = entrance(env)
    assert not frames[0]["shown"], "nothing of the name is there before it enters"
    seen = [f for f in frames if f["shown"]]

    def first(test) -> float:  # noqa: ANN001
        return next(f["t"] for f in seen if test(f))
    for letter in range(4):
        path = [f["down"][letter] for f in seen]
        assert path[0] == 312 and path == sorted(path, reverse=True) and path[-1] == 0, "each letter rises and stops without going past its place"
    begins = [first(lambda f, n=n: f["down"][n] < 300) for n in range(4)]
    assert begins[0] < begins[1] and begins[0] < begins[2] < begins[3], "letter by letter, LOCAL first"
    full, rest = first(lambda f: f["live"] == 0), seen[-1]["live"]
    out, back = [f["live"] for f in seen if f["t"] <= full], [f["live"] for f in seen if f["t"] >= full]
    assert out[0] >= 1280 and out == sorted(out, reverse=True) and back == sorted(back) and 0 < rest < 1280, "over the whole name once and back to rest"
    assert all(abs(f["live"] + f["ground"]) < 0.01 for f in seen), "only the edge moves; the hollow letters stand still"
    slips = first(lambda f: f["loose"] != seen[0]["loose"])
    assert full - 200 <= slips <= first(lambda f: f["t"] > full and f["live"] > 13), "the letter comes loose while all of live is in view"
    took = first(lambda f: f["t"] > full and f["live"] == rest) - seen[0]["t"]
    assert 2200 <= took <= 3200, f"long enough to be followed, short enough not to wait for: {took:.0f} ms"


def test_a_slow_first_paint_delays_the_entrance_instead_of_skipping_it(env: dict) -> None:  # noqa: F811
    frames = entrance(env, SLOW_START)
    gap = max(range(1, len(frames)), key=lambda i: frames[i]["t"] - frames[i - 1]["t"])
    assert frames[gap]["t"] - frames[gap - 1]["t"] >= 800, "the fixture did stall the first frames"
    assert not frames[gap]["shown"], "the clock must not have run while nothing was on the screen"
    assert len({f["down"][0] for f in frames[gap:] if f["shown"]}) > 8, "and the whole movement is drawn afterwards"
    assert min(f["live"] for f in frames[gap:]) == 0
    seen = [f for f in frames if f["shown"]]
    assert next(f for f in seen if f["loose"] != seen[0]["loose"])["live"] <= 13, "the loose letter waits for the same clock"


def test_form_and_text_stay_put_and_usable_during_the_entrance(env: dict) -> None:  # noqa: F811
    assert len({f["form"] for f in entrance(env)}) == 1, "form, text and stage have one position and full opacity on every frame"
    page: Page = env["page"]
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{env['dash']}/")
    page.click("#local", timeout=1000)  # Playwright checks that the input is still and that nothing covers it
    page.keyboard.type("http://localhost:1")
    assert page.input_value("#local") == "http://localhost:1"
    at_rest = words(page)
    page.emulate_media(reduced_motion="reduce")
    page.goto(f"{env['dash']}/")
    assert words(page) == at_rest, "without motion the name is where the entrance ends"


@pytest.mark.parametrize("width", [1280, 390])
def test_an_error_is_shown_without_playing_the_entrance_again(env: dict, tmp_path: Path, width: int) -> None:  # noqa: F811
    page: Page = env["page"]
    page.set_viewport_size({"width": width, "height": 900})
    add_flow(tmp_path, "localhostage.search.yaml", "search")
    page.goto(f"{env['dash']}/")
    (tmp_path / "localhostage.search.yaml").unlink()
    page.click(".saved-list button")  # not about one field, so the message stands above the form
    head, error, form = (page.locator(s).bounding_box() for s in ("h1", ".form-error", ".check-form"))
    assert head["y"] + head["height"] + 8 <= error["y"] and error["y"] + error["height"] + 8 <= form["y"], "the message has air on both sides"
    assert page.locator(".page-enters").count() == 0
