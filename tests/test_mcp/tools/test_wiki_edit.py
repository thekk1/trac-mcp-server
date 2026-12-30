"""wiki_edit: replace passages of a page, leave the rest as stored."""

import asyncio
import xmlrpc.client
from unittest.mock import MagicMock

import pytest

from trac_mcp_server.core.client import WikiPageConflict
from trac_mcp_server.mcp.tools import wiki_write
from trac_mcp_server.mcp.tools.wiki_write import (
    WIKI_WRITE_SPECS,
    _handle_edit,
)

PAGE = "= Title =\n\n\n\nFirst line.\n\n== Teams ==\n\nOld text.\n\n\n"


def _client(content=PAGE, version=7):
    client = MagicMock()
    client.get_wiki_page_info.return_value = {"version": version}
    client.get_wiki_page.return_value = content
    client.put_wiki_page.return_value = {"version": version + 1}
    return client


@pytest.fixture(autouse=True)
def no_gate(monkeypatch):
    async def gate(*args, **kwargs):
        return None, []

    monkeypatch.setattr(wiki_write, "gate_or_refuse", gate)


def _edit(client, *edits, **extra):
    args = {
        "page_name": "Page",
        "edits": [{"old_text": o, "new_text": n} for o, n in edits],
        **extra,
    }
    return asyncio.run(_handle_edit(client, args))


def _stored(client):
    return client.put_wiki_page.call_args.args


def test_registered_with_modify_permission():
    spec = next(
        s for s in WIKI_WRITE_SPECS if s.tool.name == "wiki_edit"
    )
    assert spec.permissions == frozenset({"WIKI_MODIFY"})
    assert spec.handler is _handle_edit


def test_insert_leaves_the_rest_byte_for_byte():
    client = _client()
    result = _edit(
        client,
        ("== Teams ==\n\n", "== Teams ==\n\nNew sentence.\n\n"),
        comment="why",
    )
    assert not result.isError
    assert _stored(client) == (
        "Page",
        PAGE.replace("Old text.", "New sentence.\n\nOld text."),
        "why",
        7,
    )
    assert "to version 8" in result.content[0].text
    assert "+New sentence." in result.content[1].text


def test_reads_the_content_of_the_version_it_checks():
    client = _client()
    _edit(client, ("Old text.", "New text."))
    client.get_wiki_page.assert_called_once_with("Page", 7)


def test_edits_apply_in_order_and_empty_text_deletes():
    client = _client()
    _edit(
        client,
        ("Title =\n\n\n\n", "Title =\n\n"),
        ("First line.", "Second line."),
        ("Second line.\n\n", ""),
    )
    assert _stored(client)[1] == (
        "= Title =\n\n== Teams ==\n\nOld text.\n\n\n"
    )
    client.put_wiki_page.assert_called_once()


@pytest.mark.parametrize(
    "old, message",
    [
        ("missing", "edit 2: old_text is not in the page"),
        ("t", "occurs 4 times"),
        ("\n\n", "occurs 7 times (starting in lines 1, 2, 3, 5, 7"),
        ("", "edit 2: old_text is required"),
    ],
)
def test_one_bad_edit_stores_nothing(old, message):
    client = _client()
    result = _edit(client, ("Old text.", "New text."), (old, "x"))
    assert result.isError
    assert message in result.content[0].text
    assert "Nothing was stored" in result.content[0].text
    client.put_wiki_page.assert_not_called()


def test_crlf_page_matches_plain_line_ends():
    client = _client("a\r\nb\r\nc\r\n")
    _edit(client, ("a\nb", "a\nnew\nb"))
    assert _stored(client)[1] == "a\r\nnew\r\nb\r\nc\r\n"


def test_stale_version_is_refused_before_the_write():
    client = _client()
    result = _edit(client, ("Old text.", "New text."), version=6)
    assert result.isError
    assert "version_conflict" in result.content[0].text
    client.put_wiki_page.assert_not_called()


def test_page_changed_during_the_call_is_a_conflict():
    client = _client()
    client.put_wiki_page.side_effect = WikiPageConflict(
        "changed", "Page", 7, 8
    )
    result = _edit(client, ("Old text.", "New text."))
    assert result.isError
    assert "version_conflict" in result.content[0].text


def test_missing_page():
    client = _client()
    client.get_wiki_page_info.side_effect = xmlrpc.client.Fault(
        404, 'Wiki page "Page" does not exist'
    )
    result = _edit(client, ("a", "b"))
    assert result.isError
    assert "not_found" in result.content[0].text


def test_missing_arguments():
    for args in (
        {},
        {"page_name": "Page"},
        {"page_name": "P", "edits": []},
    ):
        result = asyncio.run(_handle_edit(_client(), args))
        assert result.isError
        assert "validation_error" in result.content[0].text
