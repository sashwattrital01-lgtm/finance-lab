"""Exercise service boundaries without sending prompts or database writes off the machine."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from finance_lab import sample
from finance_lab.debate import debate
from finance_lab.insiders import save_new
from finance_lab.rings import network, to_neo4j


def test_claude_message_flow(monkeypatch):
    captured = sample("AAPL.json")
    responses = [*captured["arguments"].values(), captured["judge"]]
    client = MagicMock()
    client.messages.create.side_effect = [
        SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(reply))])
        for reply in responses
    ]
    anthropic = MagicMock(return_value=client)
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=anthropic))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-test-only")
    out = debate(sample("filings.json")["AAPL"], provider="claude", model="test-model")
    assert out["arguments"] == captured["arguments"]
    assert out["judge"] == captured["judge"] and out["provider"] == "claude"
    assert client.messages.create.call_count == 3
    for call in client.messages.create.call_args_list:
        prompt = call.kwargs["messages"][0]["content"]
        assert "AAPL" in prompt and "local-test-only" not in prompt


def test_postgres_parameterized_insert(monkeypatch):
    db = MagicMock()
    db.execute.side_effect = [None, SimpleNamespace(rowcount=1), SimpleNamespace(rowcount=0)]
    connect = MagicMock(return_value=db)
    monkeypatch.setitem(sys.modules, "psycopg", SimpleNamespace(connect=connect))
    event = {"alert_id": "example/2026-07-01", "issuer": "Synthetic"}
    assert save_new([event, event], dsn="postgresql://test.invalid/alerts") == [event]
    statement, args = db.execute.call_args.args
    assert "ON CONFLICT" in statement and "(%s,%s)" in statement
    assert event["alert_id"] not in statement and args[0] == event["alert_id"]
    db.close.assert_called_once()


def test_neo4j_writes_are_case_scoped(monkeypatch):
    database = MagicMock()
    driver = database.driver.return_value.__enter__.return_value
    driver.execute_query.return_value = ([{"transactions": 21}], None, None)
    monkeypatch.setitem(sys.modules, "neo4j", SimpleNamespace(GraphDatabase=database))
    graph = network(sample("transfers.json"))
    with pytest.raises(ValueError):
        to_neo4j(graph, "test", "user", "test", "bad case")
    database.driver.assert_not_called()
    assert to_neo4j(graph, "test", "user", "test", "study_001") == 21
    call = driver.execute_query.call_args
    assert "$case" in call.args[0] and "study_001" not in call.args[0]
    assert call.kwargs["case"] == "study_001"
    assert len(call.kwargs["rows"]) == 21
    assert all(isinstance(r["cents"], int) for r in call.kwargs["rows"])
