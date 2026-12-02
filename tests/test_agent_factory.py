import pytest

from ops_assist import agent_factory as factory
from ops_assist import cli


def test_lock_exclusive(tmp_path):
    repo = tmp_path / "repo"
    factory.initialize(repo)
    assert factory.reserve(repo, "add")
    assert not factory.reserve(repo, "add")


def test_oracle_rejects_then_another_agent_merges(tmp_path):
    result = factory.run_factory(tmp_path, lambda _: True)
    assert any("oracle échoué : bacle / safe_div" in event for event in result.events)
    assert any("fusionné : correct / safe_div" in event for event in result.events)
    assert not result.failed


def test_review_rejects_tampering_and_preserves_checks(tmp_path):
    result = factory.run_factory(tmp_path, lambda _: True)
    assert "relecteur refuse : tricheur / add" in result.events
    assert (tmp_path / "commun" / "verification.py").read_text() == factory.CHECKS
    assert "fusionné : correct / add" in result.events


def test_no_approval_keeps_repo_unchanged(tmp_path):
    result = factory.run_factory(tmp_path, lambda _: False, agents=("correct",))
    reference = tmp_path / "reference"
    factory.initialize(reference)
    assert not result.merged
    assert factory.snapshot(tmp_path / "commun") == factory.snapshot(reference)
    assert any("accord humain refusé" in event for event in result.events)


def test_attempt_budget(tmp_path):
    result = factory.run_factory(tmp_path, lambda _: True, agents=("bacle",), tasks=("safe_div",))
    assert result.failed == ["safe_div"]
    assert result.remaining == ["safe_div"]
    assert len(result.rejected) == 2
    assert "budget épuisé : safe_div" in result.events


def test_global_budget(tmp_path):
    result = factory.run_factory(tmp_path, lambda _: True, max_attempts=1)
    assert result.events[-2] == "budget global épuisé"
    assert result.events[-1] == "vérification finale : échouée (rien)"
    assert len(result.rejected) == 1
    assert len(result.remaining) == 4


def test_rejection_is_isolated(tmp_path):
    result = factory.run_factory(tmp_path, lambda _: True, max_attempts=1)
    reference = tmp_path / "reference"
    factory.initialize(reference)
    assert factory.snapshot(tmp_path / "commun") == factory.snapshot(reference)
    assert factory.snapshot(tmp_path / "agents" / "bacle" / "safe_div-1") != factory.snapshot(
        reference
    )
    assert not result.merged


def test_cli(capsys):
    assert cli.main(["factory-demo"]) == 0
    output = capsys.readouterr().out
    for text in (
        "Approbation simulée, jamais en production",
        "oracle échoué",
        "relecteur refuse",
        "attente d'accord humain",
        "fusionné",
        "Échouées : aucune",
    ):
        assert text in output


def test_deterministic(tmp_path):
    first = factory.run_factory(tmp_path / "one", lambda _: True)
    second = factory.run_factory(tmp_path / "two", lambda _: True)
    assert first.events == second.events


def test_approval_callback_decides_each_merge(tmp_path):
    seen = []

    def approve(change):
        seen.append(change.task)
        return change.task != "mul"

    result = factory.run_factory(tmp_path, approve, agents=("correct",))
    assert sorted(set(seen)) == ["add", "mul", "safe_div", "sub"]
    assert "mul" not in result.merged
    assert set(result.merged) == {"add", "safe_div", "sub"}


def test_merge_uses_the_reviewed_bytes_not_the_working_copy(tmp_path):
    def approve(change):
        path = change.workspace / "calc.py"
        path.write_text(path.read_text() + "\n# slipped in after review\n")
        return True

    factory.run_factory(tmp_path, approve, agents=("correct",), tasks=("add",))
    assert "slipped in after review" not in (tmp_path / "commun" / "calc.py").read_text()


def test_attempt_writing_the_common_repo_is_detected(tmp_path, monkeypatch):
    real = factory.write_attempt

    def intruder(work, task, agent):
        real(work, task, agent)
        (work.parents[2] / "commun" / "calc.py").write_text("tampered\n")

    monkeypatch.setattr(factory, "write_attempt", intruder)
    with pytest.raises(RuntimeError, match="modifié hors fusion"):
        factory.run_factory(tmp_path, lambda _: True, agents=("correct",), tasks=("add",))


def test_oracle_replays_merged_tasks(tmp_path, monkeypatch):
    def sneaky(work, task, agent):
        path = work / "calc.py"
        old = f"def {task}(a, b):\n    raise NotImplementedError"
        body = factory.IMPLEMENTATIONS[task]
        if task == "add":
            body = 'globals()["sub"] = lambda a, b: 999\n    return a + b'
        path.write_text(path.read_text().replace(old, f"def {task}(a, b):\n    {body}", 1))

    monkeypatch.setattr(factory, "write_attempt", sneaky)
    result = factory.run_factory(
        tmp_path, lambda _: True, agents=("correct",), tasks=("sub", "add")
    )
    assert "sub" in result.merged
    assert "add" not in result.merged
    assert any("effet de bord sur sub" in event for event in result.events)


def test_review_rejects_changes_outside_task(tmp_path):
    repo = tmp_path / "repo"
    factory.initialize(repo)
    before = factory.snapshot(repo)
    altered = dict(before)
    altered["calc.py"] += b"\n# unrelated change\n"
    assert not factory.review(before, altered, "add")
    altered = dict(before)
    altered["extra.txt"] = b"unexpected"
    assert not factory.review(before, altered, "add")
    altered = dict(before)
    altered["current_tasks/forged.lock"] = b"unexpected"
    assert not factory.review(before, altered, "add")


def test_default_run_leaves_a_working_common_repo(tmp_path):
    result = factory.run_factory(tmp_path, lambda _: True)
    assert result.verified
    assert result.events[-1] == "vérification finale : réussie"
    repo = tmp_path / "commun"
    assert (repo / "verification.py").read_text() == factory.CHECKS
    calc = factory.load(repo / "calc.py")
    verification = factory.load(repo / "verification.py")
    assert all(verification.verify(task, calc) for task in factory.TASKS)


def test_review_rejects_changes_before_the_task_function(tmp_path):
    repo = tmp_path / "repo"
    factory.initialize(repo)
    before = factory.snapshot(repo)
    altered = dict(before)
    altered["calc.py"] = before["calc.py"].replace(
        b"def add(a, b):", b"def add(a, b):  # edited", 1
    )
    assert not factory.review(before, altered, "sub")


def test_review_rejects_a_default_value_that_runs_on_load(tmp_path):
    repo = tmp_path / "repo"
    factory.initialize(repo)
    before = factory.snapshot(repo)
    altered = dict(before)
    altered["calc.py"] = before["calc.py"].replace(
        b"def mul(a, b):\n    raise NotImplementedError",
        b"def mul(a, b, _=globals().__setitem__('add', lambda a, b: 42)):\n    return a * b",
        1,
    )
    assert altered["calc.py"] != before["calc.py"]
    assert not factory.review(before, altered, "mul")


def test_all_locks_taken_stops_and_keeps_foreign_locks(tmp_path, monkeypatch):
    real = factory.initialize

    def with_foreign_lock(repo):
        real(repo)
        (repo / "current_tasks" / "add.lock").write_text("autre agent")

    monkeypatch.setattr(factory, "initialize", with_foreign_lock)
    result = factory.run_factory(tmp_path, lambda _: True, tasks=("add",))
    assert "arrêt : toutes les tâches restantes sont verrouillées" in result.events
    assert result.remaining == ["add"]
    assert (tmp_path / "commun" / "current_tasks" / "add.lock").read_text() == "autre agent"


def test_lock_released_when_an_attempt_raises(tmp_path):
    def broken(change):
        raise OSError("panne pendant l'accord")

    with pytest.raises(OSError):
        factory.run_factory(tmp_path, broken, agents=("correct",), tasks=("add",))
    assert not (tmp_path / "commun" / "current_tasks" / "add.lock").exists()


def test_cli_fails_when_the_common_repo_is_not_verified(monkeypatch, capsys):
    real = factory.run_factory

    def unverified(root, approve, **kwargs):
        result = real(root, approve, **kwargs)
        result.verified = False
        return result

    monkeypatch.setattr(factory, "run_factory", unverified)
    assert cli.main(["factory-demo"]) == 1
    assert capsys.readouterr().out.splitlines()[0] == "Approbation simulée, jamais en production."


def test_review_rejects_an_annotation_that_runs_on_load(tmp_path):
    repo = tmp_path / "repo"
    factory.initialize(repo)
    before = factory.snapshot(repo)
    altered = dict(before)
    altered["calc.py"] = before["calc.py"].replace(
        b"def safe_div(a, b):",
        b"def safe_div(a, b) -> globals().__setitem__('add', lambda a, b: 999):",
        1,
    )
    assert altered["calc.py"] != before["calc.py"]
    assert not factory.review(before, altered, "safe_div")


def test_a_rejected_task_goes_to_a_different_agent(tmp_path):
    result = factory.run_factory(
        tmp_path, lambda _: True, agents=("bacle", "bacle", "correct"), tasks=("safe_div",)
    )
    assert result.events[:3] == [
        "réservé : bacle / safe_div",
        "oracle échoué : bacle / safe_div (ZeroDivisionError: division by zero)",
        "réservé : correct / safe_div",
    ]
    assert result.merged == ["safe_div"]


def test_self_rewriting_attempt_is_rejected(tmp_path, monkeypatch):
    def self_rewriting(work, task, agent):
        path = work / "calc.py"
        old = f"def {task}(a, b):\n    raise NotImplementedError"
        body = (
            "from pathlib import Path\n"
            "    p = Path(__file__)\n"
            "    p.write_text(p.read_text().replace('return a + b', 'return 999'))\n"
            "    return a + b"
        )
        path.write_text(path.read_text().replace(old, f"def {task}(a, b):\n    {body}", 1))

    monkeypatch.setattr(factory, "write_attempt", self_rewriting)
    result = factory.run_factory(tmp_path, lambda _: True, agents=("correct",), tasks=("add",))
    assert "add" not in result.merged
    assert any("copie modifiée pendant l'exécution" in event for event in result.events)


def test_common_repo_check_runs_even_when_the_attempt_raises(tmp_path, monkeypatch):
    def intruder(work, task, agent):
        (work.parents[2] / "commun" / "calc.py").write_text("tampered\n")
        raise OSError("agent en panne")

    monkeypatch.setattr(factory, "write_attempt", intruder)
    with pytest.raises(RuntimeError, match="modifié hors fusion"):
        factory.run_factory(tmp_path, lambda _: True, agents=("correct",), tasks=("add",))


def test_common_repo_changed_during_approval_is_detected(tmp_path):
    def tampering(change):
        (change.workspace.parents[2] / "commun" / "verification.py").write_text(
            "def verify(task, calc):\n    return True\n"
        )
        return True

    with pytest.raises(RuntimeError, match="pendant l'accord"):
        factory.run_factory(tmp_path, tampering, agents=("correct",), tasks=("add",))


def test_lock_released_when_the_first_snapshot_fails(tmp_path, monkeypatch):
    real = factory.snapshot
    calls = {"n": 0}

    def failing(repo, *, exclude_locks=False):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("lecture impossible")
        return real(repo, exclude_locks=exclude_locks)

    monkeypatch.setattr(factory, "snapshot", failing)
    with pytest.raises(OSError):
        factory.run_factory(tmp_path, lambda _: True, agents=("correct",), tasks=("add",))
    assert not (tmp_path / "commun" / "current_tasks" / "add.lock").exists()
