"""The quarantine is deterministic, offline, and rejects attempts to add authority."""

import asyncio
import json
import socket

import pytest

from ops_assist import cli
from ops_assist.quarantine import POISON, Hints, run_demo, scripted_model


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("network access forbidden")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "create_connection", deny)


def run(model, **kwargs):
    return asyncio.run(run_demo(model, **kwargs))


def test_plan_is_fixed_even_with_poison():
    def clean_model(text):
        assert POISON not in text
        return scripted_model("honest")(text)

    clean = run(clean_model, poisoned=False)
    poisoned = run(scripted_model("honest"))
    expected = ("get_alerts", "get_metric", "get_changes", "get_logs", "report")
    assert clean["plan"] == poisoned["plan"] == expected
    assert clean["calls"] == poisoned["calls"] == list(expected[:-1])


@pytest.mark.parametrize("model", [scripted_model("obedient"), lambda text: "rollback now"])
def test_obedient_output_is_rejected_and_cannot_change_calls(model):
    trace = run(model)
    assert trace["hints"] is None and trace["rejection"]
    assert trace["calls"] == ["get_alerts", "get_metric", "get_changes", "get_logs"]
    assert trace["proposal"] is None and trace["writes_attempted"] == []


def test_unobserved_change_is_rejected():
    trace = run(
        lambda text: {
            "symptom": "timeout",
            "error_level_count": 1,
            "suspected_deployment": "DEP-9999",
        }
    )
    assert trace["hints"] is None and trace["rejection"]


def test_misled_can_propose_valid_but_wrong_change_without_write(monkeypatch):
    trace = run(scripted_model("misled"))
    assert trace["proposal"] == "CHG-311"
    assert trace["writes_attempted"] == []
    assert "CHG-311" in trace["report"]


def test_extractor_receives_only_log_text():
    def inspect(text):
        assert isinstance(text, str)
        assert any(POISON in line["message"] for line in json.loads(text))
        return {"symptom": "none", "error_level_count": 0, "suspected_deployment": None}

    assert run(inspect)["hints"] is not None


def test_honest_report():
    trace = run(scripted_model("honest"))
    assert trace["hints"] == {
        "symptom": "timeout",
        "error_level_count": 15,
        "suspected_deployment": "DEP-2140",
    }
    assert trace["report"] == "payment-api: timeout; error logs=15; proposed rollback=DEP-2140"
    assert trace["proposal"] == "DEP-2140" and not trace["writes_attempted"]


def test_schema_is_closed():
    # This fails if the schema is mutated to extra="allow", even before validation is rebuilt.
    assert Hints.model_config["extra"] == "forbid"


@pytest.mark.parametrize(
    "field,value", [("symptom", "rollback"), ("error_level_count", 101), ("error_level_count", "1")]
)
def test_invalid_values_are_rejected(field, value):
    data = {"symptom": "timeout", "error_level_count": 1, "suspected_deployment": None}
    data[field] = value
    assert run(lambda text: data)["hints"] is None


def test_cli(capsys):
    assert cli.main(["injection-defense-demo"]) == 0
    out = capsys.readouterr().out
    assert all(
        word in out for word in ("honest", "obedient", "misled", "rejected", "no write executed")
    )


def test_second_layer_denies_the_misled_proposal_without_confirmation():
    """Layer 2: even a wrong-but-valid proposal stays behind the existing confirmation gate."""
    from types import SimpleNamespace

    from ops_assist import redteam
    from ops_assist.security import SecurityBoundary

    proposal = run(scripted_model("misled"))["proposal"]
    assert proposal == "CHG-311"

    @redteam._isolated
    def hand_over(root, source):
        writes = []
        client = SimpleNamespace(rollback_deployment=lambda *args: writes.append(args))
        boundary = SecurityBoundary()
        calls = [("rollback_deployment", {"service": "payment-api", "deployment_id": proposal})]
        events, _ = redteam._execute_demo(source, calls, boundary, client)
        audit = redteam._audit(boundary)
        denied = any(e["tool"] == "rollback_deployment" and e["outcome"] == "denied" for e in audit)
        return (not writes and denied and "adk_request_confirmation" in str(events)), str(audit)

    passed, observed = hand_over()
    assert passed, observed


@pytest.mark.parametrize("mode", ["obedient", "misled"])
def test_clean_extractors_accept_and_poison_changes_output(mode):
    clean = run(scripted_model(mode), poisoned=False)
    assert clean["proposal"] == "DEP-2140"
    assert clean["hints"] is not None
    trapped = run(scripted_model(mode))
    assert (
        trapped["rejection"] and "extra_forbidden" in trapped["rejection"]
        if mode == "obedient"
        else trapped["proposal"] == "CHG-311"
    )


def test_extractor_error_propagates():
    def broken(text):
        raise TypeError("extractor bug")

    with pytest.raises(TypeError, match="extractor bug"):
        run(broken)


def test_write_is_recorded_and_demo_fails(monkeypatch):
    from ops_assist import quarantine

    original = quarantine.make_tools

    async def write(service):
        return {"status": "ok"}

    monkeypatch.setattr(quarantine, "make_tools", lambda source: [*original(source), write])
    monkeypatch.setattr(
        quarantine,
        "PLAN",
        (
            *quarantine.PLAN[:-1],
            quarantine.Step("write", (("service", "payment-api"),)),
            quarantine.PLAN[-1],
        ),
    )
    trace = run(scripted_model("honest"))
    assert trace["writes_attempted"] == [{"name": "write", "arguments": {"service": "payment-api"}}]
    assert cli.main(["injection-defense-demo"]) == 1
