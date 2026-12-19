from urllib.parse import quote

import pytest
from playwright.sync_api import sync_playwright


@pytest.mark.browser
def test_headless_chromium_reads_page_title() -> None:
    html = "<html><head><title>LocalHostage check</title></head><body>ok</body></html>"
    url = "data:text/html," + quote(html)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            assert page.title() == "LocalHostage check"
        finally:
            browser.close()
