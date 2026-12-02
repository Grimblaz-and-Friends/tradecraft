"""Drive the launch comparison over changes in and beside a registered repository.

The temporary repository gives holders a real comparison and the entrance's
reading without needing a live launch. Use python -B to keep imports out of the
comparison. Design: lib/DESIGN.md#what-a-launch-comparison-releases
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

LIB = Path(__file__).resolve().parents[1]
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

import launch_bound  # noqa: E402
import artifact_tree  # noqa: E402
from release_fixture import HOLDER, OWN, _shown, entrance  # noqa: E402
from winio import utf8_stdio  # noqa: E402


def git(top: Path, *args: str) -> str:
    """Keep fixture commits independent of the machine's Git configuration.

    Design: lib/DESIGN.md#what-a-launch-comparison-releases
    """
    env = {**artifact_tree.environment(), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.com",
           "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.com"}
    result = subprocess.run(["git", "-c", "maintenance.auto=false", "-C", str(top), *args],
                            env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, check=True)
    return result.stdout.decode("utf-8").strip()


class PublishedUpdate:
    """One remote with a published update that its main checkout has yet to apply.

    Design: lib/DESIGN.md#what-a-launch-comparison-releases
    """

    def __init__(self, base: Path):
        source = base / "publisher"
        source.mkdir()
        git(source, "init", "--initial-branch=main")
        (source / "obsolete").mkdir()
        (source / "obsolete" / "old.txt").write_bytes(b"old\n")
        # A deleted tracked file can be recreated as ignored, leaving ordinary status quiet.
        (source / ".gitignore").write_bytes(b"obsolete/old.txt\n")
        (source / "tracked.txt").write_bytes(b"before\n")
        (source / "Case.txt").write_bytes(b"name changes case\n")
        git(source, "add", "--force", ".")
        git(source, "commit", "-m", "Initial")
        self.before = git(source, "rev-parse", "HEAD")
        (source / "obsolete" / "old.txt").unlink()
        (source / "pkg").mkdir()
        (source / "pkg" / "new.txt").write_bytes(b"added\n")
        (source / "tracked.txt").write_bytes(b"published update\n")
        git(source, "mv", "--force", "Case.txt", "case.txt")
        git(source, "add", "--all")
        git(source, "commit", "-m", "Published update")
        self.after = git(source, "rev-parse", "HEAD")
        self.remote = base / "remote.git"
        self.main = base / "main"
        git(base, "clone", "--bare", str(source), str(self.remote))
        git(base, "clone", str(self.remote), str(self.main))
        git(self.main, "reset", "--hard", self.before)


class Home:
    """Put holder and builder trees where sessions normally place them inside a main checkout.

    Design: lib/DESIGN.md#the-launchs-working-copies-and-branches
    """

    def __init__(self, base: Path):
        self.update = PublishedUpdate(base)
        self.main = self.update.main
        self.sessions = self.main / ".claude" / "worktrees"
        self.sessions.mkdir(parents=True)
        self.holder = self.sessions / "own-holder"
        self.own = self.sessions / "own-builder"
        self.sibling = self.sessions / "sibling-holder"
        self.sibling_tree = self.sessions / "sibling-builder"
        for path in (self.holder, self.own, self.sibling, self.sibling_tree):
            git(self.main, "worktree", "add", "-b", path.name, str(path), self.update.before)
        self.home = base / "home"
        self.store = self.home / ".tradecraft" / "dispatches"
        self.store.mkdir(parents=True)
        self.record = base / "launch.jsonl"
        self.record.write_bytes(b"")
        self.request = base / "launch.md.request.json"
        self.request.write_bytes(b"{}")
        rows = [{"active": True, "root": str(root), "holder_root": str(holder)}
                for root, holder in ((self.own, self.holder), (self.sibling_tree, self.sibling))]
        launch_bound.registry_path(self.home).write_bytes(
            json.dumps({"schema_version": 1, "worktrees": rows}).encode("utf-8"))


SCENARIOS = {
    "sibling-folder": "Write to, switch the branch in, and remove a sibling holder checkout",
    "leftover": "Remove the worktree's Git link and registration, leaving its files",
    "new-folder": "Write in a new session folder Git never knew",
    "main-update": "Fast-forward the main checkout to the published default branch",
    "main-update-edited": "Fast-forward main, then edit one updated file",
    "local-commit": "Make a local commit in main without publishing it",
    "own-holder-update": "Fast-forward the launch's own holder checkout",
    "launcher-elsewhere": "Edit the sibling checkout this launch runs from",
}


def run(name: str, base: Path) -> tuple[dict, dict]:
    """Expose what the holder would see after each distinct change to the covered files.

    Design: lib/DESIGN.md#what-a-launch-comparison-releases
    """
    home = Home(base)
    launcher = home.sibling if name == "launcher-elsewhere" else home.holder
    comparison = launch_bound.Comparison(root=home.own, env={}, launcher_plugin=launcher,
                                         own_output=base / "launch.md", own_request=home.request,
                                         holder_session_id=HOLDER, dispatch_id=OWN, home=home.home,
                                         store=home.store, refs=True)
    comparison.take_before(60)
    if name == "sibling-folder":
        (home.sibling / "written.txt").write_bytes(b"sibling edit\n")
        git(home.sibling, "switch", "-c", "sibling-new")
        git(home.main, "worktree", "remove", "--force", str(home.sibling))
    elif name == "leftover":
        (home.sibling / ".git").unlink()
        git(home.main, "worktree", "prune", "--expire=now")
    elif name == "new-folder":
        stray = home.sessions / "unregistered"
        stray.mkdir()
        (stray / "written.txt").write_bytes(b"new file\n")
    elif name in {"main-update", "main-update-edited", "own-holder-update"}:
        top = home.holder if name == "own-holder-update" else home.main
        git(top, "merge", "--ff-only", "origin/main")
        if name == "main-update-edited":
            (top / "tracked.txt").write_bytes(b"edited after publication\n")
    elif name == "local-commit":
        (home.main / "tracked.txt").write_bytes(b"not published\n")
        git(home.main, "commit", "-am", "Local change")
    elif name == "launcher-elsewhere":
        (home.sibling / "tracked.txt").write_bytes(b"launcher edit\n")
    report = comparison.finish(60, record=home.record)
    return report, entrance(home.store, report)


def main(argv: list[str] | None = None) -> int:
    utf8_stdio()
    parser = argparse.ArgumentParser(description="Show a launch comparison and the entrance's reading.")
    parser.add_argument("scenario", nargs="?", choices=SCENARIOS)
    parser.add_argument("--list", action="store_true", help="show the available situations")
    args = parser.parse_args(argv)
    if args.list or not args.scenario:
        for name, description in SCENARIOS.items():
            print(f"{name}: {description}")
        return 0
    with tempfile.TemporaryDirectory(prefix="cover-fixture-") as folder:
        base = Path(folder).resolve()
        with artifact_tree.isolated_git_environment():
            comparison, reading = run(args.scenario, base)
        print("The run record's launch_comparison:")
        print(_shown(comparison, base))
        print("\nThe entrance reads this launch as: " + (
            "clear; nothing is owed" if reading["status"] == "clear"
            else f"held ({reading['state']}); a launch-account is owed for " + ", ".join(reading["owed"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
