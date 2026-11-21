"""ticket_changelog with ticket_ids: the change logs of several tickets in
system.multicall batches, one entry per ticket, an error entry for a ticket
that does not load."""

import asyncio

from trac_mcp_server.core.client import TracClient
from trac_mcp_server.mcp.tools.ticket_read import (
    CHANGELOG_MULTICALL_BATCH,
    _handle_changelog,
)

LOGS = {
    1: [[1700000000, "alice", "status", "new", "assigned", 1]],
    2: [[1700000100, "bob", "comment", "1", "Looks good", 1]],
    4: [],
}


def _client(mock_config):
    client = TracClient(mock_config)
    calls = []

    def rpc(service, method, *params):
        full = f"{service}.{method}"
        calls.append(full)
        if full == "system.multicall":
            out = []
            for call in params[0]:
                tid = call["params"][0]
                if tid in LOGS:
                    out.append([LOGS[tid]])
                else:
                    out.append(
                        {
                            "faultCode": 404,
                            "faultString": f"Ticket {tid} does not exist.",
                        }
                    )
            return out
        if full == "ticket.changeLog":
            return LOGS[params[0]]
        raise AssertionError(full)

    client._rpc_request = rpc
    return client, calls


def test_several_tickets_in_one_multicall(mock_config):
    client, calls = _client(mock_config)
    result = asyncio.run(
        _handle_changelog(client, {"ticket_ids": [1, 2, 3, 4, 1]})
    )
    assert calls == ["system.multicall"]
    data = result.structuredContent
    assert data["count"] == 4 and data["failed"] == 1
    assert [t["ticket_id"] for t in data["tickets"]] == [1, 2, 3, 4]
    assert data["tickets"][0]["changelog"][0]["field"] == "status"
    assert (
        data["tickets"][1]["changelog"][0]["newvalue"] == "Looks good"
    )
    assert data["tickets"][2] == {
        "ticket_id": 3,
        "error": "not readable",
    }
    assert data["tickets"][3]["changelog"] == []
    text = result.content[0].text
    assert (
        "Changelog for ticket #1:" in text
        and "#3: not readable" in text
        and "#4:\n- no entries" in text
    )


def test_batches_of_the_multicall_size(mock_config):
    client, calls = _client(mock_config)
    LOGS.update(
        {n: [] for n in range(10, 10 + CHANGELOG_MULTICALL_BATCH + 1)}
    )
    ids = list(range(10, 10 + CHANGELOG_MULTICALL_BATCH + 1))
    result = asyncio.run(_handle_changelog(client, {"ticket_ids": ids}))
    assert calls == ["system.multicall", "system.multicall"]
    assert result.structuredContent["failed"] == 0


def test_invalid_lists(mock_config):
    client, _ = _client(mock_config)
    for args in (
        {"ticket_ids": []},
        {"ticket_ids": ["1"]},
        {"ticket_ids": [0]},
        {"ticket_ids": list(range(1, 52))},
        {"ticket_ids": [1], "ticket_id": 2},
        {},
    ):
        result = asyncio.run(_handle_changelog(client, args))
        assert result.isError, args


def test_single_ticket_unchanged(mock_config):
    client, calls = _client(mock_config)
    result = asyncio.run(_handle_changelog(client, {"ticket_id": 1}))
    assert calls == ["ticket.changeLog"]
    assert result.structuredContent["ticket_id"] == 1
    assert result.content[0].text.startswith(
        "Changelog for ticket #1:\n- "
    )
