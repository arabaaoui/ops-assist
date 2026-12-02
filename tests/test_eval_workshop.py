import json
from pathlib import Path

import pytest

from ops_assist.eval_workshop import (
    LABELED,
    NOTES,
    calibrate_judge,
    error_analysis,
    example_reports,
    regression_case,
    reliability,
    scripted_judge,
    split_holdout,
)
from ops_assist.evaluation import score_report
from ops_assist.evaluation_dataset import DATA


def examples():
    fixtures = Path(__file__).parent / "fixtures/evaluation"
    passing = json.loads((fixtures / "passing/payment-latency.json").read_text())
    failing = json.loads((fixtures / "failing/payment-latency.json").read_text())
    expected = json.loads((DATA / "incidents/payment-latency/expected.json").read_text())
    abstention = json.loads((DATA / "incidents/inc-2026-0416/expected.json").read_text())
    return example_reports(passing, failing, expected, abstention), expected


def test_error_analysis():
    reports, _ = examples()
    assert error_analysis(reports, NOTES) == {
        "cause not sourced": 4,
        "unknown not admitted": 3,
        "wrong service": 3,
    }
    with pytest.raises(ValueError):
        error_analysis(reports, [{"report_id": "passing", "code": "wrong_service"}])


def test_regression():
    reports, expected = examples()
    failure = {**reports["trace-08"], "incident_id": "payment-latency", "question": "Why?"}
    case = regression_case(failure)
    assert case == {
        "id": "payment-latency",
        "question": "Why?",
        "expected": "../incidents/payment-latency/expected.json",
    }
    assert not all(score_report(failure["report"], expected).values())
    with pytest.raises(ValueError):
        regression_case({**failure, "report": reports["passing"]["report"]})


def test_calibration():
    result = calibrate_judge(scripted_judge, LABELED)
    assert (result["tp"], result["tn"], result["fp"], result["fn"]) == (18, 1, 1, 0)
    assert result["agreement"] == 0.95
    assert result["tpr"] == 1 and result["tnr"] == 0.5


def test_reliability():
    result = reliability({"a": [True, True, True], "b": [True, False, True], "c": [False] * 3})
    assert result == {"k": 3, "trial_rate": 5 / 9, "pass_at_k": 2 / 3, "pass_all_k": 1 / 3}
    assert 0.75**3 == pytest.approx(0.421875)
    with pytest.raises(ValueError):
        reliability({"a": [True], "b": [True, False]})


def test_split():
    cases = [f"case-{i}" for i in range(10)]
    dev, holdout = split_holdout(cases, 42)
    assert (dev, holdout) == split_holdout(cases, 42)
    assert not set(dev) & set(holdout)
    assert set(dev + holdout) == set(cases)
    assert len(holdout) == 2


def test_guards_and_seed():
    cases = list(range(10))
    assert split_holdout(cases, 42) != split_holdout(cases, 43)
    for invalid in ([1], [1, 1]):
        with pytest.raises(ValueError):
            split_holdout(invalid, 42)
    for invalid in ({}, {"a": []}, {"a": [1]}):
        with pytest.raises(ValueError):
            reliability(invalid)
    with pytest.raises(ValueError):
        calibrate_judge(scripted_judge, LABELED[:18])


def test_workshop_cli_and_fixtures(capsys, monkeypatch):
    from ops_assist import cli, eval_workshop

    for name in ("passing", "failing"):
        assert (DATA / f"eval/workshop-report-{name}.json").read_bytes() == (
            Path(__file__).parent / f"fixtures/evaluation/{name}/payment-latency.json"
        ).read_bytes()
    original = eval_workshop.reliability
    monkeypatch.setattr(eval_workshop, "reliability", lambda _: original({"a": [True] * 8}))
    assert cli.main(["eval", "workshop"]) == 0
    out = capsys.readouterr().out
    assert all(
        s in out
        for s in (
            "agreement=95%",
            "TNR=50%",
            "8 development, 2 holdout",
            "overlap=[]",
            "pass@8",
            "pass^8",
        )
    )
