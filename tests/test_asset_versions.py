from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import pytest

from app.routers.pages import asset_version


class ScriptSources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            source = dict(attrs).get("src")
            if source:
                self.sources.append(source)


@pytest.mark.parametrize("page", ["/", "/chat", "/code", "/exercises", "/progress", "/settings"])
def test_all_javascript_assets_use_the_current_file_version(client, page):
    response = client.get(page)
    assert response.status_code == 200
    parser = ScriptSources()
    parser.feed(response.text)
    assert parser.sources
    for source in parser.sources:
        url = urlsplit(source)
        assert url.path.startswith("/static/js/")
        assert parse_qs(url.query)["v"] == [str(asset_version(url.path.removeprefix("/static/")))]
