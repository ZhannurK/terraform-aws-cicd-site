"""Checks on the site files that the browser or CloudFront would only reveal later."""

from html.parser import HTMLParser
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parent.parent / "site"
PAGES = ["index.html", "error.html"]


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.links = []
        self.lang = None
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag == "html":
            self.lang = attrs.get("lang")
        if tag == "title":
            self._in_title = True
        self.links += [attrs[a] for a in ("href", "src") if attrs.get(a)]

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def parse(page):
    parser = PageParser()
    parser.feed((SITE / page).read_text(encoding="utf-8"))
    return parser


@pytest.mark.parametrize("page", PAGES)
def test_page_has_title_and_language(page):
    parsed = parse(page)
    assert parsed.lang
    assert parsed.title.strip()


@pytest.mark.parametrize("page", PAGES)
def test_page_has_nothing_the_csp_blocks(page):
    for tag, attrs in parse(page).tags:
        assert tag not in {"script", "style"}, f"<{tag}> is blocked by the CSP"
        assert "style" not in attrs, f"style attribute on <{tag}> is blocked by the CSP"


@pytest.mark.parametrize("page", PAGES)
def test_local_links_exist_and_are_absolute(page):
    # error.html is served for any path, so relative links would break there.
    for link in parse(page).links:
        if link.startswith(("https://", "mailto:", "#")):
            continue
        assert link.startswith("/"), f"{link} must start with /"
        target = link.lstrip("/") or "index.html"
        assert (SITE / target).is_file(), f"{link} does not exist"


@pytest.mark.parametrize("page", PAGES)
def test_no_unfilled_placeholders(page):
    assert "[[TODO" not in (SITE / page).read_text(encoding="utf-8")
