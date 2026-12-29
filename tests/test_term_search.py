"""ticket_search with text and wiki_search for a whole term."""

import asyncio
import threading
from collections import OrderedDict
from types import SimpleNamespace

import pytest

from trac_mcp_server.core.client import TracClient, _CachedWikiPage
from trac_mcp_server.core.term import passages, term_parts
from trac_mcp_server.core.wiki_search import split_sections
from trac_mcp_server.mcp.tools.ticket_read import (
    _handle_search,
    _unquote,
)
from trac_mcp_server.mcp.tools.wiki_read import (
    _handle_search as _handle_wiki_search,
)


@pytest.mark.parametrize(
    ("term", "text", "found"),
    [
        ("web app", "The Web-App runs", True),
        ('"web_app"', "web app", True),
        ("web app", "cobweb app", False),
        ("web app", "web and app", False),
        ("web app 1.2.2", "File web-app.jar holds V 1.2.2", True),
        ("web app 1.2.2", "web-app-1.2.2.jar", True),
        ("web app 1.2", "web-app-1.2.2.jar", False),
        ("web app 1.2.2", "web-app " + "x " * 300 + "1.2.2", False),
        ("Prüfung", "eine prüfung", True),
        ("1.2.2", "V1.2.2", True),
    ],
)
def test_passages(term, text, found):
    assert bool(passages(text, term_parts(term))) is found


def test_unquote():
    assert _unquote('summary~="a b"&max=0') == "summary~=a b&max=0"
    assert _unquote("summary~=a") == "summary~=a"


def _client():
    client = TracClient.__new__(TracClient)
    client.config = SimpleNamespace(trac_url="http://trac.example/trac")
    return client


def _ticket(tid, **attrs):
    return [tid, "20260101T00:00:00", "20260203T04:05:06", attrs]


def test_ticket_text():
    client = _client()
    calls = []

    def rpc(service, method, *params):
        calls.append((service, method, *params))
        if method == "performSearch":
            return [
                [
                    f"http://trac.example/trac/ticket/{n}",
                    "",
                    None,
                    "",
                    "",
                ]
                for n in (1, 2, 3)
            ] + [
                [
                    "http://trac.example/trac/attachment/ticket/4/web-app.zip"
                ]
            ]
        assert method == "query"
        return [1, 2, 3, 4]

    client._rpc_request = rpc
    texts = {
        1: (_ticket(1, summary="Web App update", status="new"), []),
        2: (
            _ticket(2, summary="Other"),
            [["t", "a", "comment", "1.7", "see web_app here", 1]],
        ),
        3: (_ticket(3, summary="web", description="no app"), []),
        4: (
            _ticket(4, summary="Files"),
            [["t", "a", "attachment", "", "web-app.zip", 1]],
        ),
    }
    client.read_ticket_texts = lambda ids: {i: texts[i] for i in ids}
    result = asyncio.run(
        _handle_search(
            client, {"text": '"web-app"', "query": "status=new"}
        )
    )
    data = result.structuredContent
    assert [t["id"] for t in data["tickets"]] == [1, 4, 2]
    assert data["tickets"][2]["found_in"][0]["in"] == "comment 7"
    assert data["words_apart"] == 1 and data["not_checked"] == 0
    assert calls[0][2:] == ('"web" "app"', ["ticket"])
    assert calls[1][2] == "status=new&max=0"
    assert "match='words'" in result.content[0].text
    result = asyncio.run(
        _handle_search(client, {"text": "web app", "match": "words"})
    )
    assert result.structuredContent["total"] == 4


def test_wiki_term():
    client = _client()
    client._wiki_cache_lock = threading.Lock()
    client._wiki_scope_index = OrderedDict()
    pages = {
        "Libs": "= Libs =\nweb-app.jar\nholds V 1.2.2",
        "Web": "the web only",
        "Old": "web-app-1.2.1",
    }
    client._wiki_cache = {
        n: _CachedWikiPage(1, "20260203T04:05:06", split_sections(n, t))
        for n, t in pages.items()
    }
    client._refresh_wiki_cache = lambda: None

    def text(**args):
        return (
            asyncio.run(_handle_wiki_search(client, args))
            .content[0]
            .text
        )

    out = text(query="web app 1.2.2")
    assert "Found 1 wiki pages with the whole term" in out
    assert "http://trac.example/trac/wiki/Libs" in out
    assert "2026-02-03" in out and "2 more pages" in out
    assert "none with the whole term" in text(query="web nonsense")
    assert "Found 3 wiki pages:" in text(query="web app", match="words")
