"""Launch coverage and release decisions over snapshots, with Git proved separately.

Design: lib/DESIGN.md#the-launchs-working-copies-and-branches
Design: lib/DESIGN.md#what-a-launch-comparison-releases
"""
import shutil
from copy import deepcopy
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
import launch_bound  # noqa: E402
import launch_release  # noqa: E402
import dispatch_implementer  # noqa: E402
from cover_fixture import PublishedUpdate, git  # noqa: E402
from program_starts import may_start  # noqa: E402
from release_fixture import HOLDER, OWN, entrance  # noqa: E402


@pytest.fixture
def layout(tmp_path):
    main, second = tmp_path / "first", tmp_path / "second"
    sessions = main / ".claude" / "worktrees"
    own, holder = sessions / "builder", sessions / "holder"
    nested = (sessions / "sibling-holder", sessions / "sibling-builder")
    beside = (tmp_path / "second-holder", tmp_path / "second-builder")
    for path in (own, holder, *nested, *beside):
        path.mkdir(parents=True)
        (path / ".git").write_bytes(b"gitdir: elsewhere\n")
        (path / "base.txt").write_bytes(b"before\n")
    second.mkdir()
    launcher = tmp_path / "launcher"
    launcher.mkdir()
    store = tmp_path / "store"
    store.mkdir()
    home = tmp_path / "home"
    settings = {"root": own, "home": home, "env": {}, "launcher_plugin": launcher,
                "store": store, "own_request": tmp_path / "launch.request.json",
                "rows": [{"root": root, "holder_root": keeper}
                         for keeper, root in ((holder, own), nested, beside)],
                "main_clones": {launch_bound.path_key(path): main if path not in beside else second
                                for path in (own, holder, *nested, *beside)}}
    return settings, main, second, sessions, nested, beside


def refs(main, *others, head="a" * 40):
    values = [(main, head, "main"), *((other, "a" * 40, other.name) for other in others)]
    return {"status": "compared", "default": "main", "default_ref": "refs/remotes/origin/main",
            "copies": {launch_bound.path_key(path): {"path": str(path), "head": tip,
                                                    "branch": "refs/heads/" + branch}
                       for path, tip, branch in values}, "branches": {"refs/heads/main": head}}


def plan_with_refs(settings, main, second=None):
    plan = launch_bound.coverage_from_values(**settings)
    for path in (main, second) if second else (main,):
        plan.append({"method": launch_bound.REFS_METHOD, "item": f"refs:{path}", "path": str(path)})
    return plan


def snapshot(plan, settings, *states):
    return launch_bound.snapshot([item for item in plan if item["method"] != launch_bound.REFS_METHOD],
                                 seconds=30, own_output=settings["own_request"]) | {
        item["item"]: state for item, state in zip(
            (item for item in plan if item["method"] == launch_bound.REFS_METHOD), states, strict=True)}


def compare(plan, settings, before, after):
    record = settings["own_request"].with_name("stream.jsonl")
    record.write_bytes(b"")
    return launch_bound.compare(plan, before, after, root=settings["root"], holder_session_id=HOLDER,
                                store=settings["store"], own_dispatch=OWN, before_at="2026-12-02T04:11:00Z",
                                after_at="2026-12-02T04:12:00Z", elapsed_seconds=60, record=record)


def test_cover_keeps_both_main_checkouts_the_own_holder_and_the_entrance(layout):
    settings, main, second, _, nested, _ = layout
    holder = settings["rows"][0]["holder_root"]
    plan = launch_bound.coverage_from_values(**settings)
    assert {item["item"] for item in plan if item["method"] != "checkout"} == {
        "switch", "cloud-switch", "keep-warm-switch", "rulings", "claude-settings", "claude-md", "plugins",
        "registry", "dispatch-records", "own-request"}
    assert {item["path"] for item in plan if item["method"] == "checkout"} == {
        str(path) for path in (main, second, holder, settings["launcher_plugin"])}
    assert {item["path"] for item in plan if item.get("main")} == {str(main), str(second)}
    assert {item["path"] for item in plan if item.get("own_holder")} == {str(holder)}

    plan = launch_bound.coverage_from_values(**(settings | {"launcher_plugin": nested[0]}))
    assert [item["path"] for item in plan if item["item"] == "launcher-plugin"] == [str(nested[0])]

    settings["rows"][0]["holder_root"] = main
    plan = launch_bound.coverage_from_values(**(settings | {"launcher_plugin": main}))
    assert [item for item in plan if item["path"] == str(main)] == [
        {"item": f"checkout:{main}", "path": str(main), "method": "checkout", "main": True,
         "own_holder": True}]


def test_sibling_activity_is_listed_and_writes_to_watched_folders_hold(layout):
    settings, main, second, _, nested, beside = layout
    holder = settings["rows"][0]["holder_root"]
    plan = plan_with_refs(settings, main, second)
    main_state, second_state = refs(main, *nested), refs(second, *beside)
    before = snapshot(plan, settings, main_state, second_state)
    for tree in (*nested, *beside):
        (tree / "base.txt").write_bytes(b"a file was edited\n")
    switched_main, switched_second = deepcopy((main_state, second_state))
    for state, paths in ((switched_main, nested), (switched_second, beside)):
        for path in paths:
            state["copies"][launch_bound.path_key(path)]["branch"] = "refs/heads/switched-" + path.name
    after = snapshot(plan, settings, switched_main, switched_second)
    result = compare(plan, settings, before, after)
    assert result["findings"] == []
    assert {entry["path"] for entry in result["listed"]} == {str(path) for path in (*nested, *beside)}

    for tree in (*nested, *beside):
        shutil.rmtree(tree)
    written = [top / "written.txt" for top in (main, second, holder)]
    for path in written:
        path.write_bytes(b"write in the watched checkout\n")
    after = snapshot(plan, settings, refs(main), refs(second))
    result = compare(plan, settings, before, after)
    assert result["status"] == "findings"
    assert {entry["path"] for entry in result["findings"]} == {str(path) for path in written}


def test_the_checkout_the_entrance_runs_from_stays_watched(layout):
    settings, main, second, _, nested, beside = layout
    settings["launcher_plugin"] = nested[0]
    plan = plan_with_refs(settings, main, second)
    states = (refs(main, *nested), refs(second, *beside))
    before = snapshot(plan, settings, *states)
    path = nested[0] / "base.txt"
    path.write_bytes(b"launcher edit\n")
    result = compare(plan, settings, before, snapshot(plan, settings, *states))
    assert [(finding["item"], finding["path"]) for finding in result["findings"]] == [
        ("launcher-plugin", str(path))]


def test_neutral_launch_watches_the_holder_named_by_its_entrance(layout):
    settings, main, second, _, nested, beside = layout
    holder = settings["rows"][0]["holder_root"]
    settings.update(root=settings["launcher_plugin"] / "consumer", holder_root=holder)
    plan = plan_with_refs(settings, main, second)
    states = (refs(main, *nested), refs(second, *beside))
    before = snapshot(plan, settings, *states)
    path = holder / "base.txt"
    path.write_bytes(b"edit to the holder's checkout\n")
    result = compare(plan, settings, before, snapshot(plan, settings, *states))
    assert [finding["path"] for finding in result["findings"]] == [str(path)]


def test_failed_main_discovery_cannot_leave_a_covered_repository_unwatched(layout, monkeypatch):
    settings, _, _, _, _, _ = layout
    registered = settings["rows"][0]["root"]
    monkeypatch.setattr(launch_bound, "_registry_rows", lambda _: [{"active": True, "root": str(registered)}])
    def failed_git(*args, **kwargs):
        return SimpleNamespace(returncode=128, stdout=b"", stderr=b"fatal: could not read worktree state")

    monkeypatch.setattr(launch_bound, "_git_run", failed_git)
    monkeypatch.setattr(launch_bound, "run_read", failed_git)
    args = SimpleNamespace(stage="build", holder_session_id=HOLDER)
    comparison, reason = dispatch_implementer._plan_comparison(
        args, registered, {}, settings["store"] / "result.md", settings["own_request"], OWN, None)
    assert comparison is None
    assert "main checkout" in reason and "could not read worktree state" in reason


@pytest.mark.parametrize("listing", ["before", "after", "unknown", "uncompared"])
def test_only_confirmed_worktree_leftovers_are_excluded(layout, listing):
    settings, main, _, sessions, nested, _ = layout
    leftover = nested[0]
    plan = plan_with_refs(settings, main)
    listed = refs(main, leftover)
    unlisted = refs(main)
    before = snapshot(plan, settings, listed if listing in {"before", "uncompared"} else unlisted)
    (leftover / ".git").unlink()
    new = sessions / "unregistered"
    new.mkdir()
    (new / "written.txt").write_bytes(b"a new file\n")
    state = listed if listing == "after" else unlisted
    if listing == "uncompared":
        state = {"status": "uncompared", "reason": "git ran out of time"}
    result = compare(plan, settings, before, snapshot(plan, settings, state))
    item = f"checkout:{main}"
    paths = {entry["path"] for entry in result["findings"] if entry["item"] == item}
    cover = next(entry for entry in result["coverage"] if entry["item"] == item)
    expected = {str(new), str(new / "written.txt")}
    if listing in {"before", "after"}:
        assert paths == expected
        assert cover["former_copies"] == [str(leftover)]
    else:
        assert paths == expected | {str(leftover), str(leftover / "base.txt")}
        assert "former_copies" not in cover


def update_reading(**changes):
    return {"before": "a" * 40, "after": "b" * 40, "ref": "refs/remotes/origin/main", "tip": "b" * 40,
            "forward": True, "on_remote": True, "changed": {"pkg/new.txt", "old/removed.txt", "tracked.txt"},
            "dirty": set()} | changes


@pytest.mark.parametrize(("plan_flags", "reading", "extra", "held"), [
    ({"main": True}, {}, None, set()),
    ({"main": True}, {}, "new.txt", {"new.txt"}),
    ({"main": True}, {}, "pkg/later.pyc", {"pkg/later.pyc"}),
    ({"main": True}, {"dirty": {"tracked.txt"}}, None, {"tracked.txt"}),
    ({"main": True}, {"forward": False}, None, None),
    ({"main": True}, {"on_remote": False}, None, None),
    ({"main": True, "own_holder": True}, {}, None, None),
    ({"own_holder": True}, {}, None, None),
])
def test_published_update_releases_path_by_path(plan_flags, reading, extra, held):
    top = "/main"
    plan = [{"item": "checkout:/main", "path": top, **plan_flags}]
    changes = {"pkg": "added", "pkg/new.txt": "added", "old": "removed", "old/removed.txt": "removed",
               "tracked.txt": "modified"}
    if extra:
        changes[extra] = "added"
    entries = [{"item": plan[0]["item"], "path": f"{top}/{path}", "change": change}
               for path, change in changes.items()]
    released = launch_release.default_branch_releases(
        plan, entries, {plan[0]["item"]: update_reading(**reading)},
        entry_of=lambda entry: "dir" if entry["path"] in {"/main/pkg", "/main/old"} else "file", windows=False)
    assert {path for index, path in enumerate(changes) if index not in released} == (
        held if held is not None else set(changes))
    assert all(entry == {"kind": "default-branch-update", "basis": "fast-forward aaaaaaa..bbbbbbb to origin/main"}
               for entry in released.values())


@pytest.mark.parametrize("extra", [False, True])
def test_the_entrance_holds_only_the_extra_file_after_an_update(layout, monkeypatch, extra):
    settings, main, _, _, nested, _ = layout
    plan = plan_with_refs(settings, main)
    before = snapshot(plan, settings, refs(main, *nested))
    (main / "tracked.txt").write_bytes(b"published\n")
    pkg = main / "pkg"
    pkg.mkdir()
    (pkg / "new.txt").write_bytes(b"published\n")
    if extra:
        (pkg / "later.pyc").write_bytes(b"compiled afterwards\n")
    after = snapshot(plan, settings, refs(main, *nested, head="b" * 40))
    monkeypatch.setattr(launch_bound, "_read_default_update", lambda *_: update_reading())
    result = compare(plan, settings, before, after)
    assert {entry["path"] for entry in result["released"]} == {
        str(main / "tracked.txt"), str(pkg), str(pkg / "new.txt")}
    assert all(entry["basis"] == "fast-forward aaaaaaa..bbbbbbb to origin/main" for entry in result["released"])
    reading = entrance(settings["store"], result)
    if extra:
        finding, = result["findings"]
        assert result["status"] == "findings" and finding["path"] == str(pkg / "later.pyc")
        assert reading["status"] == "held" and reading["owed"] == [finding["id"]]
    else:
        assert result["status"] == "clean" and reading == {"status": "clear", "state": "clear", "owed": []}


def test_an_update_cannot_use_a_different_default_branch_identified_after_the_run(layout, monkeypatch):
    settings, main, _, _, nested, _ = layout
    plan = plan_with_refs(settings, main)
    before = snapshot(plan, settings, refs(main, *nested))
    path = main / "tracked.txt"
    path.write_bytes(b"change from a different branch\n")
    state = refs(main, *nested, head="b" * 40) | {"default_ref": "refs/remotes/origin/another"}
    monkeypatch.setattr(launch_bound, "_read_default_update", lambda *_: update_reading())
    result = compare(plan, settings, before, snapshot(plan, settings, state))
    assert result["released"] == []
    assert [finding["path"] for finding in result["findings"]] == [str(path)]


@pytest.mark.parametrize("alias", [True, False])
def test_a_recreated_name_is_dirty_unless_it_resolves_to_the_renamed_file(tmp_path, monkeypatch, alias):
    old, new = tmp_path / "Case.txt", tmp_path / "case.txt"
    lstat = Path.lstat

    def file_identity(path):
        if path.parent != tmp_path or path.name not in {old.name, new.name}:
            return lstat(path)
        return SimpleNamespace(st_dev=1, st_ino=1 if alias or path.name == new.name else 2,
                               st_mode=stat.S_IFREG)

    monkeypatch.setattr(launch_bound, "_git_out", lambda *args, **kwargs: ["# branch.oid tip"]
                        if args[2] == "status" else ["H case.txt"])
    monkeypatch.setattr(launch_bound, "path_key", str)
    monkeypatch.setattr(Path, "lstat", file_identity)
    assert launch_bound._dirty_update_paths(tmp_path, float("inf"), "tip", {old.name: "D", new.name: "A"}) == (
        set() if alias else {old.name})


@pytest.fixture(scope="module")
@may_start(13)
def published(tmp_path_factory):
    return PublishedUpdate(tmp_path_factory.mktemp("published-update"))


@pytest.mark.starts(37)
def test_git_reads_remote_ancestry_and_working_tree_and_index_changes(published):
    main, old, new = published.main, published.before, published.after
    git(main, "merge", "--ff-only", "origin/main")
    state = launch_bound._refs_state({"git": str(main)}, float("inf"))
    ref = state["default_ref"]
    assert ref == "refs/remotes/origin/main"
    reading = launch_bound._read_default_update(main, float("inf"), old, new, ref)
    assert reading == update_reading(before=old, after=new, tip=new, changed={
        "obsolete/old.txt", "pkg/new.txt", "tracked.txt", "Case.txt", "case.txt"})

    # Recreating an ignored deletion also diverges from the published tree.
    obsolete = main / "obsolete"
    obsolete.mkdir()
    (obsolete / "old.txt").write_bytes(b"recreated\n")
    (main / "tracked.txt").write_bytes(b"edited after the checkout\n")
    (main / "pkg" / "new.txt").write_bytes(b"staged edit\n")
    git(main, "add", "pkg/new.txt")
    (main / "pkg" / "new.txt").write_bytes(b"added\n")
    git(main, "update-index", "--assume-unchanged", "tracked.txt")
    git(main, "update-index", "--skip-worktree", "case.txt")
    reading = launch_bound._read_default_update(main, float("inf"), old, new, ref)
    assert reading["dirty"] == {"obsolete/old.txt", "tracked.txt", "pkg/new.txt", "case.txt"}

    git(main, "update-index", "--no-assume-unchanged", "--no-skip-worktree", "tracked.txt", "case.txt")
    git(main, "commit", "-am", "Local commit")
    local = git(main, "rev-parse", "HEAD")
    reading = launch_bound._read_default_update(main, float("inf"), new, local, ref)
    assert reading["forward"] and not reading["on_remote"]

    git(main, "reset", "--hard", old)
    reading = launch_bound._read_default_update(main, float("inf"), new, old, ref)
    assert not reading["forward"] and reading["on_remote"]

    git(main, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    state = launch_bound._refs_state({"git": str(main)}, float("inf"))
    assert state["default_ref"] is None
    assert "reason" in launch_bound._read_default_update(main, float("inf"), new, old, state["default_ref"])
