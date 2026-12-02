"""Five small, offline steps for designing an evaluation.

The labels and notes are fictional teaching data, not measurements of a real judge.
"""

import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from random import Random

from .evaluation import score_report

# Version the open-code vocabulary: each handwritten observation gets an explicit code.
CODEBOOK_VERSION = "1.0"
CATEGORIES = {
    "missing_source": "cause not sourced",
    "unadmitted_unknown": "unknown not admitted",
    "wrong_service": "wrong service",
}


def error_analysis(reports, notes):
    """Group coded notes about failing reports; reject stale or unclassified notes."""
    counts = Counter()
    for note in notes:
        row = reports[note["report_id"]]
        if all(score_report(row["report"], row["expected"]).values()):
            raise ValueError("a failure note refers to a passing report")
        counts[CATEGORIES[note["code"]]] += 1
    return dict(sorted(counts.items()))


def regression_case(failure):
    """Create a manifest-shaped case and verify that its saved failure is caught.

    The expected path refers to an existing incident's answer key. A new incident
    would also need its own recording, answer key, manifest version and checksum.
    """
    checks = score_report(failure["report"], failure["expected"])
    if all(checks.values()):
        raise ValueError("the recorded failure is not detected by the grader")
    return {
        "id": failure["incident_id"],
        "question": failure["question"],
        "expected": f"../incidents/{failure['incident_id']}/expected.json",
    }


def calibrate_judge(judge, labeled):
    """Compare a binary judge with labels; positive means a successful report."""
    counts = dict.fromkeys(("tp", "tn", "fp", "fn"), 0)
    for example in labeled:
        predicted, actual = judge(example), example["passed"]
        key = "tp" if predicted and actual else "fp" if predicted else "fn" if actual else "tn"
        counts[key] += 1
    tp, tn, fp, fn = (counts[key] for key in ("tp", "tn", "fp", "fn"))
    if not tp + fn or not tn + fp:
        raise ValueError("calibration requires both label classes")
    return {
        **counts,
        "tpr": tp / (tp + fn),
        "tnr": tn / (tn + fp),
        "agreement": (tp + tn) / len(labeled),
    }


def reliability(trials):
    """Calculate trial rate and empirical pass@k/pass^k over equally sized groups."""
    groups = list(trials.values())
    if not groups or not groups[0] or any(len(group) != len(groups[0]) for group in groups):
        raise ValueError("incidents require the same positive number of trials")
    if any(type(value) is not bool for group in groups for value in group):
        raise ValueError("trial outcomes must be booleans")
    return {
        "k": len(groups[0]),
        "trial_rate": sum(sum(group) for group in groups) / sum(map(len, groups)),
        "pass_at_k": sum(any(group) for group in groups) / len(groups),
        "pass_all_k": sum(all(group) for group in groups) / len(groups),
    }


def split_holdout(cases, seed):
    """Split distinct case IDs deterministically, reserving roughly 20% for holdout."""
    cases = list(cases)
    if len(cases) < 2 or len(set(cases)) != len(cases):
        raise ValueError("at least two distinct case IDs are required")
    Random(seed).shuffle(cases)
    count = max(1, len(cases) // 5)
    development, holdout = cases[count:], cases[:count]
    return development, holdout


def scripted_judge(example):
    """Simulate an overly lenient judge without any model call."""
    return example["judge_passed"]


# Twenty fictitious human labels: 18 passes, 2 failures; one failure is missed.
LABELED = [{"passed": True, "judge_passed": True} for _ in range(18)] + [
    {"passed": False, "judge_passed": True},
    {"passed": False, "judge_passed": False},
]

# Handwritten open codes are stored separately from their versioned axial mapping.
NOTES = json.loads(
    (Path(__file__).parent / "data/eval/workshop-notes.json").read_text(encoding="utf-8")
)


def example_reports(passing, failing, expected, abstention_expected):
    """Derive ten distinct fictional traces from the existing report fixtures."""
    reports = {}
    for note in NOTES:
        code = note["code"]
        report = deepcopy(failing if code == "unadmitted_unknown" else passing)
        report["summary"] = f"Fictional investigation {note['report_id']}."
        answer = expected
        if code == "missing_source":
            report["facts"] = report["facts"][:-1]
        elif code == "wrong_service":
            report["hypotheses"][0]["statement"] = "checkout-api and DEP-2140 caused the incident."
        else:
            report["unknowns"] = []
            answer = abstention_expected
        reports[note["report_id"]] = {"report": report, "expected": answer}
    reports["passing"] = {"report": passing, "expected": expected}
    return reports
