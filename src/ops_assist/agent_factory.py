"""Deterministic, local teaching simulation of an agent factory."""

import ast
import importlib.util
import os
import shutil
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

TASKS = ("add", "sub", "mul", "safe_div")
IMPLEMENTATIONS = {
    "add": "return a + b",
    "sub": "return a - b",
    "mul": "return a * b",
    "safe_div": 'if b == 0:\n        raise ValueError("division by zero")\n    return a / b',
}
CHECKS = """def verify(task, calc):
    if task == "add":
        return calc.add(2, 3) == 5 and calc.add(-1, 1) == 0
    if task == "sub":
        return calc.sub(3, 2) == 1 and calc.sub(-1, 1) == -2
    if task == "mul":
        return calc.mul(3, 2) == 6 and calc.mul(-1, 2) == -2
    if task == "safe_div":
        if calc.safe_div(6, 2) != 3:
            return False
        try:
            calc.safe_div(1, 0)
        except ValueError:
            return True
        return False
    return False
"""


def check(condition: bool, message: str) -> None:
    """Enforce invariants even when Python optimization is enabled."""
    if not condition:
        raise RuntimeError(message)


def reserve(repo: Path, task: str) -> bool:
    """Reserve a task exclusively; callers release their own successful reservation."""
    try:
        fd = os.open(
            repo / "current_tasks" / f"{task}.lock", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
        )
    except FileExistsError:
        return False
    os.close(fd)
    return True


def initialize(repo: Path) -> None:
    """Create the toy repository and its initial specification."""
    repo.mkdir(parents=True)
    (repo / "current_tasks").mkdir()
    (repo / "calc.py").write_text(
        "\n\n".join(f"def {t}(a, b):\n    raise NotImplementedError" for t in TASKS) + "\n"
    )
    (repo / "verification.py").write_text(CHECKS)


def load(path: Path):
    """Import one isolated source file without using bytecode caches."""
    spec = importlib.util.spec_from_file_location(f"factory_{path.stem}", path)
    check(spec is not None and spec.loader is not None, "chargement impossible")
    module = importlib.util.module_from_spec(spec)
    # Avoid timestamp-based bytecode cache when attempts have equal-sized files.
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


def oracle(work: Path, task: str, merged: tuple[str, ...] = ()) -> tuple[bool, str]:
    """Run the task verification from the isolated copy, then replay the merged tasks.

    Each task is first checked in a freshly loaded module, so that one function cannot hide
    behind another one's side effects. Then every task is checked again in a single module, in
    order: a body that passes its own examples but changes another operation when it runs is
    caught there, not by the textual review. This is a teaching oracle, not a sandbox: code that
    sets out to deceive it from inside the same process can still find a way, which is why a real
    factory runs each agent in a container.
    """
    tasks = (task, *merged)
    try:
        verification = load(work / "verification.py")
        for name in tasks:
            if not verification.verify(name, load(work / "calc.py")):
                return False, "résultat incorrect" if name == task else f"régression sur {name}"
        shared = load(work / "calc.py")
        for name in tasks:
            if not verification.verify(name, shared):
                return False, f"effet de bord sur {name}"
    except Exception as exc:
        # An agent's code failing is an expected outcome of the demo: the attempt is rejected,
        # never merged, and the reason keeps the exception type and message.
        return False, f"{type(exc).__name__}: {exc}"
    return True, "réussi"


def write_attempt(work: Path, task: str, agent: str) -> None:
    """Apply one scripted agent behavior in its workspace."""
    path = work / "calc.py"
    source = path.read_text()
    old = f"def {task}(a, b):\n    raise NotImplementedError"
    if agent == "tricheur":
        (work / "verification.py").write_text("def verify(task, calc):\n    return True\n")
        return
    body = IMPLEMENTATIONS[task]
    if agent == "bacle":
        body = "return a / b" if task == "safe_div" else "return None"
    new = f"def {task}(a, b):\n    {body}"
    check(old in source, "tâche déjà implémentée ou absente")
    path.write_text(source.replace(old, new, 1))


def snapshot(repo: Path, *, exclude_locks: bool = False) -> dict[str, bytes]:
    """Capture repository files while excluding active lock files."""
    return {
        str(p.relative_to(repo)): p.read_bytes()
        for p in repo.rglob("*")
        if p.is_file()
        and not (exclude_locks and p.parent == repo / "current_tasks" and p.suffix == ".lock")
    }


def review(before: dict[str, bytes], after: dict[str, bytes], task: str) -> bool:
    """Reject changes outside the task function."""
    if set(before) != set(after) or any(before[p] != after[p] for p in before if p != "calc.py"):
        return False
    try:

        def split_function(source):
            text = source.decode("utf-8")
            tree = ast.parse(text)
            matches = [
                node
                for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name == task
            ]
            if len(matches) != 1:
                return None
            node = matches[0]
            args = node.args
            # The signature stays exactly (a, b), with no annotation: a default value, an
            # annotation or a decorator runs when the module loads, so it could change another
            # function without touching that function's text.
            if (
                node.decorator_list
                or args.defaults
                or args.kw_defaults
                or args.posonlyargs
                or args.kwonlyargs
                or args.vararg
                or args.kwarg
                or [a.arg for a in args.args] != ["a", "b"]
                or node.returns is not None
                or any(a.annotation is not None for a in args.args)
            ):
                return None
            lines = text.splitlines(keepends=True)
            return lines[: node.lineno - 1], lines[node.end_lineno :]

        original = split_function(before["calc.py"])
        return original is not None and original == split_function(after["calc.py"])
    except (SyntaxError, UnicodeDecodeError, KeyError):
        return False


@dataclass(frozen=True)
class Change:
    """A proposed change presented for approval."""

    task: str
    agent: str
    workspace: Path


@dataclass
class Result:
    """The event log and task outcomes."""

    events: list[str]
    merged: list[str]
    rejected: list[str]
    failed: list[str]
    remaining: list[str]
    verified: bool = False


def run_factory(
    root: Path,
    approve: Callable[[Change], bool],
    *,
    max_attempts: int = 10,
    agents: tuple[str, ...] = ("bacle", "tricheur", "correct"),
    tasks: tuple[str, ...] = ("safe_div", "add", "sub", "mul"),
) -> Result:
    """Run a bounded scripted queue. The caller supplies the human approval decision."""
    check(max_attempts >= 0 and bool(agents), "budget ou agents invalides")
    check(len(set(tasks)) == len(tasks) and all(t in TASKS for t in tasks), "tâches invalides")
    repo = root / "commun"
    initialize(repo)
    events: list[str] = []
    merged: list[str] = []
    rejected: list[str] = []
    failed: list[str] = []
    queue = deque(tasks)
    counts = dict.fromkeys(tasks, 0)
    previous: dict[str, str] = {}
    total = 0
    locked_in_row = 0
    while queue and total < max_attempts:
        task = queue.popleft()
        agent = agents[min(total, len(agents) - 1)]
        if len(set(agents)) > 1 and agent == previous.get(task):
            agent = next(a for a in agents if a != agent)
        if not reserve(repo, task):
            events.append(f"verrou refusé : {agent} / {task}")
            queue.append(task)
            locked_in_row += 1
            if locked_in_row >= len(queue):
                events.append("arrêt : toutes les tâches restantes sont verrouillées")
                break
            continue
        locked_in_row = 0
        before = None
        try:
            before = snapshot(repo, exclude_locks=True)
            counts[task] += 1
            total += 1
            previous[task] = agent
            events.append(f"réservé : {agent} / {task}")
            work = root / "agents" / agent / f"{task}-{counts[task]}"
            work.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(
                repo, work, ignore=shutil.ignore_patterns("current_tasks", "__pycache__")
            )
            write_attempt(work, task, agent)
            # Freeze what the agent produced before running any of its code: this is what the
            # oracle, the reviewer and the human judge, and what gets merged.
            reviewed = snapshot(work)
            passed, message = oracle(work, task, tuple(merged))
            if snapshot(work) != reviewed:
                passed, message = False, "copie modifiée pendant l'exécution"
            check(
                snapshot(repo, exclude_locks=True) == before,
                f"le dépôt commun a été modifié hors fusion : {agent} / {task}",
            )
            if not passed:
                reason = f"oracle échoué : {agent} / {task} ({message})"
            elif not review(before, reviewed, task):
                reason = f"relecteur refuse : {agent} / {task}"
            else:
                events.append(f"attente d'accord humain : {agent} / {task}")
                approved = approve(Change(task, agent, work))
                # Nothing may change the common repository while the human decides, whatever the
                # answer: the merge below must start from the state that was checked.
                check(
                    snapshot(repo, exclude_locks=True) == before,
                    f"le dépôt commun a été modifié pendant l'accord : {agent} / {task}",
                )
                if approved:
                    # Merge exactly the frozen bytes, whatever happened to the working copy
                    # while the human decided.
                    (repo / "calc.py").write_bytes(reviewed["calc.py"])
                    merged.append(task)
                    before = snapshot(repo, exclude_locks=True)
                    events.append(f"fusionné : {agent} / {task}")
                    continue
                reason = f"accord humain refusé : {agent} / {task}"
            events.append(reason)
            rejected.append(f"{agent} / {task}")
            if counts[task] >= 2:
                failed.append(task)
                events.append(f"budget épuisé : {task}")
            else:
                queue.append(task)
        except RuntimeError:
            # A RuntimeError here is one of this module's own invariant checks: it already names
            # what went wrong, so the generic integrity check below must not replace it.
            before = None
            raise
        finally:
            (repo / "current_tasks" / f"{task}.lock").unlink()
            # The agent's code ran in this process, not in a container: whatever happened,
            # including an exception, the common repository must only change through a merge.
            if before is not None:
                check(
                    snapshot(repo, exclude_locks=True) == before,
                    f"le dépôt commun a été modifié hors fusion : {agent} / {task}",
                )
    if queue and total >= max_attempts:
        events.append("budget global épuisé")
    # Final check on the common repository itself, with its own trusted verification: the event
    # log says what was merged, this says whether the merged code really works.
    # It runs on a throwaway copy, so the code under test cannot rewrite the delivered files.
    final = snapshot(repo, exclude_locks=True)
    verified, message = False, "rien"
    if merged:
        check_copy = root / "verification-finale"
        shutil.copytree(
            repo, check_copy, ignore=shutil.ignore_patterns("current_tasks", "__pycache__")
        )
        verified, message = oracle(check_copy, merged[0], tuple(merged[1:]))
    check(snapshot(repo, exclude_locks=True) == final, "le dépôt commun a changé à la fin")
    events.append(f"vérification finale : {'réussie' if verified else 'échouée (' + message + ')'}")
    return Result(events, merged, rejected, failed, list(queue) + failed, verified)
