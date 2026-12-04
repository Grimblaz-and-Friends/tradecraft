"""Exercises environment isolation, version failures and temporary ownership."""
import importlib.util
import json
from collections import namedtuple
from pathlib import Path
import subprocess
import sys
import venv

import pytest

SPEC = importlib.util.spec_from_file_location("dev", Path(__file__).parents[1] / "dev.py")
dev = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dev)

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_real_environment_isolation_is_required": 1,
    "test_environment_interpreter_must_belong_to_this_worktree": 1,
    "test_existing_environment_can_be_selected_by_an_older_outer_python": 1,
    "test_scratch_with_git_ancestry_is_refused": 6,
    "test_external_scratch_keeps_real_fixtures_outside_git": 2,
}


def test_wrong_interpreter_reports_required_version(tmp_path):
    (tmp_path / ".python-version").write_text("0.0", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Use Python 0.0"):
        dev.require_version(tmp_path)


def test_missing_environment_does_not_fall_back_to_global_python(tmp_path):
    with pytest.raises(RuntimeError, match="No worktree environment"):
        dev.verify_environment(tmp_path, "3.14")


def test_setup_keeps_an_existing_environment_and_uses_its_python(tmp_path, monkeypatch):
    folder = tmp_path / ".venv"
    folder.mkdir()
    sentinel = folder / "consumer-work"
    sentinel.write_text("keep", encoding="utf-8")
    python = dev.environment_python(tmp_path)
    monkeypatch.setattr(dev, "verify_environment", lambda root, wanted: python)
    calls = []
    monkeypatch.setattr(dev.subprocess, "run", lambda command, **kwargs: calls.append((command, kwargs)))
    assert dev.setup(tmp_path, "3.14") == 0
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert calls[0][0][0] == str(python)
    assert calls[0][0][-1] == str(tmp_path / "requirements-dev.txt")


def test_wrong_environment_is_rejected_before_install(tmp_path, monkeypatch):
    python = dev.environment_python(tmp_path)
    python.parent.mkdir(parents=True)
    python.touch()
    (tmp_path / ".venv/pyvenv.cfg").write_text("include-system-site-packages = false\n", encoding="utf-8")
    info = {"version": "3.12", "prefix": str(tmp_path / ".venv"), "base_prefix": "elsewhere"}
    monkeypatch.setattr(dev.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, json.dumps(info), ""))
    with pytest.raises(RuntimeError, match="Move it aside"):
        dev.setup(tmp_path, "3.14")
    assert python.exists()


def test_partial_environment_names_recovery_and_preserves_contents(tmp_path):
    folder = tmp_path / ".venv"
    folder.mkdir()
    sentinel = folder / "consumer-work"
    sentinel.write_text("keep", encoding="utf-8")
    for _ in range(2):
        with pytest.raises(RuntimeError, match="Move it aside"):
            dev.setup(tmp_path, "3.14")
        assert sentinel.read_text(encoding="utf-8") == "keep"


@pytest.mark.parametrize("system_packages", [False, True])
def test_real_environment_isolation_is_required(tmp_path, system_packages):
    venv.EnvBuilder(with_pip=False, system_site_packages=system_packages).create(tmp_path / ".venv")
    if system_packages:
        with pytest.raises(RuntimeError, match="isolated worktree environment"):
            dev.verify_environment(tmp_path, "3.14")
    else:
        assert dev.verify_environment(tmp_path, "3.14") == dev.environment_python(tmp_path)


def test_environment_interpreter_must_belong_to_this_worktree(tmp_path, monkeypatch):
    venv.EnvBuilder(with_pip=False).create(tmp_path / ".venv")
    monkeypatch.setattr(dev, "environment_python", lambda root: Path(sys.executable))
    with pytest.raises(RuntimeError, match="isolated worktree environment"):
        dev.verify_environment(tmp_path, "3.14")


def test_existing_environment_can_be_selected_by_an_older_outer_python(tmp_path, monkeypatch):
    (tmp_path / ".python-version").write_text("3.14", encoding="utf-8")
    venv.EnvBuilder(with_pip=False).create(tmp_path / ".venv")
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    version = namedtuple("Version", "major minor micro releaselevel serial")(3, 12, 0, "final", 0)
    monkeypatch.setattr(sys, "version_info", version)
    seen = []
    monkeypatch.setattr(dev, "run_checks", lambda root, python, action, extra: seen.append(python) or 0)
    assert dev.main(["test"]) == 0
    assert seen == [dev.environment_python(tmp_path)]


def test_setup_still_requires_the_declared_python_for_creation(tmp_path, monkeypatch):
    (tmp_path / ".python-version").write_text("0.0", encoding="utf-8")
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    assert dev.main(["setup"]) == 1
    assert not (tmp_path / ".venv").exists()


@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("relative", [".", "scratch/../scratch"])
def test_scratch_in_checkout_is_refused_before_pytest(tmp_path, monkeypatch, explicit, relative):
    scratch = tmp_path / relative
    scratch.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("PYTEST_DEBUG_TEMPROOT", raising=False)
    if explicit:
        monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(scratch))
    else:
        monkeypatch.setattr(dev.tempfile, "gettempdir", lambda: str(scratch))
    def unexpected(*args, **kwargs):
        pytest.fail("pytest must not run with scratch inside the checkout")
    monkeypatch.setattr(dev.subprocess, "run", unexpected)
    with pytest.raises(RuntimeError, match="outside .*checkout"):
        dev.run_checks(tmp_path, Path(sys.executable), "test", [])


@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("layout", ["enclosing", "unrelated", "linked"])
def test_scratch_with_git_ancestry_is_refused(tmp_path, monkeypatch, explicit, layout):
    repository = tmp_path / "repository"
    subprocess.run(["git", "init", str(repository)], stdin=subprocess.DEVNULL,
                   capture_output=True, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@invalid",
         "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m", "Baseline"],
        cwd=repository, stdin=subprocess.DEVNULL, capture_output=True, check=True,
    )
    root = repository / ".claude/worktrees/task"
    subprocess.run(["git", "worktree", "add", "--detach", str(root)],
                   cwd=repository, stdin=subprocess.DEVNULL, capture_output=True, check=True)
    if layout == "enclosing":
        scratch = repository / "scratch"
    elif layout == "unrelated":
        other = tmp_path / "other"
        subprocess.run(["git", "init", str(other)], stdin=subprocess.DEVNULL,
                       capture_output=True, check=True)
        scratch = other / "scratch"
    else:
        other = tmp_path / "linked"
        subprocess.run(["git", "worktree", "add", "--detach", str(other)],
                       cwd=repository, stdin=subprocess.DEVNULL, capture_output=True, check=True)
        assert (other / ".git").is_file()
        scratch = other / "scratch"
    scratch.mkdir()
    sentinel = scratch / "consumer-work"
    sentinel.write_text("keep", encoding="utf-8")
    assert not scratch.is_relative_to(root)
    probe = tmp_path / "test_checkout_discovery.py"
    probe.write_text(
        "def test_no_repository_above_fixture(tmp_path):\n"
        "    assert not any((p / '.git').exists() for p in (tmp_path, *tmp_path.parents))\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("PYTEST_DEBUG_TEMPROOT", raising=False)
    if explicit:
        monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(scratch))
    else:
        monkeypatch.setattr(dev.tempfile, "gettempdir", lambda: str(scratch))
    with pytest.raises(RuntimeError, match="outside .*Git checkout"):
        dev.run_checks(root, Path(sys.executable), "test", [str(probe), "-q"])
    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_external_scratch_keeps_real_fixtures_outside_git(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    subprocess.run(["git", "init", str(root)], stdin=subprocess.DEVNULL,
                   capture_output=True, check=True)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(scratch))
    # The nested run loads the checker by module name from its own checkout.
    (root / "tools" / "starts").mkdir(parents=True)
    (root / "tools" / "starts" / "checker.py").write_text("", encoding="utf-8")
    probe = tmp_path / "test_checkout_discovery.py"
    observed = tmp_path / "observed-fixture.txt"
    probe.write_text(
        "from pathlib import Path\n"
        "def test_no_repository_above_fixture(tmp_path):\n"
        f"    Path({str(observed)!r}).write_text(str(tmp_path), encoding='utf-8')\n"
        "    git_parents = [p for p in (tmp_path, *tmp_path.parents) if (p / '.git').exists()]\n"
        "    assert not git_parents, git_parents\n",
        encoding="utf-8",
    )
    # A nested pytest cannot inherit pytest's Windows capture handles reliably
    # after a linked-worktree probe has opened and closed more process handles.
    real_run = subprocess.run
    def quiet_run(command, **kwargs):
        return real_run(
            command, stdin=subprocess.DEVNULL, capture_output=True, **kwargs
        )
    monkeypatch.setattr(dev.subprocess, "run", quiet_run)
    result = dev.run_checks(root, Path(sys.executable), "test", [str(probe), "-q"])
    fixture = observed.read_text(encoding="utf-8") if observed.exists() else "not created"
    assert result == 0, f"nested fixture: {fixture}"


@pytest.mark.parametrize("extra", [
    ["chosen_test.py", "-q"],
    ["tools/tests", "skills", "lib/tests", "-q"],
    ["chosen_test.py", "-n", "2", "--dist", "load"],
])
def test_nested_test_runs_have_separate_scratch_and_forward_arguments(tmp_path, monkeypatch, extra):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(scratch))
    root = tmp_path / "checkout"
    root.mkdir()
    seen = []
    python = Path(sys.executable)

    def launch(command, *, cwd, env):
        current = Path(env["PYTEST_DEBUG_TEMPROOT"])
        assert current.is_dir()
        assert current.parent == scratch
        assert not current.is_relative_to(root)
        assert cwd == root
        assert command == [str(python), "-m", "pytest", "-p", "tools.starts.checker", *extra]
        seen.append(current)
        if len(seen) == 1:
            assert dev.run_checks(root, python, "test", extra) == 7
            assert current.is_dir()
        return subprocess.CompletedProcess(command, 7)

    monkeypatch.setattr(dev.subprocess, "run", launch)
    assert dev.run_checks(root, python, "test", extra) == 7
    assert seen[0] != seen[1]
    assert all(not path.exists() for path in seen)


@pytest.mark.parametrize("action", ["test", "check"])
def test_full_suite_uses_ci_parallel_flags(tmp_path, monkeypatch, action):
    calls = []
    root = tmp_path / "checkout"
    root.mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("PYTEST_DEBUG_TEMPROOT", str(scratch))
    python = Path(sys.executable)

    def launch(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(dev.subprocess, "run", launch)
    assert dev.run_checks(root, python, action, []) == 0
    assert calls[-2] == [str(python), "-m", "pytest", "-p", "tools.starts.checker", "tools/tests",
                         "skills", "lib/tests", "-q", "-n", "auto", "--dist", "loadfile"]
    assert calls[-1] == [str(python), "-m", "pytest", "-p", "tools.starts.checker",
                         "tools/holder_pane/builder_view_tests", "-q"]
    if action == "check":
        assert calls[0] == [str(python), str(root / "tools/lint.py")]
        assert len(calls) == 3
    else:
        assert len(calls) == 2


def test_check_refuses_extra_arguments_before_environment_selection(monkeypatch):
    monkeypatch.setattr(dev, "verify_environment", lambda *_args: pytest.fail("must not run"))
    with pytest.raises(SystemExit) as exc:
        dev.main(["check", "-n", "2"])
    assert exc.value.code == 2


def test_failed_lint_prevents_later_checks(tmp_path, monkeypatch):
    calls = []

    def launch(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 4)

    monkeypatch.setattr(dev.subprocess, "run", launch)
    assert dev.run_checks(tmp_path, Path(sys.executable), "check", []) == 4
    assert len(calls) == 1
