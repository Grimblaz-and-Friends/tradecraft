from __future__ import annotations

import ast
import base64
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "lib/tests/fixtures"
sys.path.insert(0, str(ROOT / "tools"))
import connected_review_replay as replay  # noqa: E402

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_replay_uses_offline_base_policy_for_all_prompt_paths": 4,
    "test_generated_padding_is_refused_before_launch": 20,
    "test_ladder_verify_compares_a_legacy_ladders_runtime_through_its_revision": 5,
    "test_ladder_verify_refuses_a_legacy_revision_it_cannot_read": 1,
}


HEAD = "a" * 40
BASE = "b" * 40


@pytest.fixture(autouse=True)
def no_ambient_api_key(monkeypatch):
    # A runner's own key must never decide which credential a test replay uses.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def write(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def source_manifest(cases=1) -> dict:
    return {
        "schema_version": 1,
        "repository": "owner/repo",
        "cases": [
            {"id": f"pr-{index}", "number": index, "head": str(index) * 40, "base": BASE}
            for index in range(1, cases + 1)
        ],
    }


def archive(filename="app.py") -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as output:
        info = tarfile.TarInfo(f"repo-sha/{filename}")
        data = b"print('new')\n"
        info.size = len(data)
        output.addfile(info, io.BytesIO(data))
    return stream.getvalue()


def test_source_manifest_refuses_answer_keys_and_record_fields():
    manifest = source_manifest()
    manifest["answer_key"] = {"defect": "leak"}
    with pytest.raises(replay.ReplayError, match="may contain only"):
        replay.validate_source_manifest(manifest)
    manifest = source_manifest()
    manifest["cases"][0]["expected"] = "finding"
    with pytest.raises(replay.ReplayError, match="only id"):
        replay.validate_source_manifest(manifest)


def test_export_contains_only_snapshot_diff_rules_and_hashes(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    output = tmp_path / "export"
    write(source, source_manifest())

    def gh(endpoint, **_kwargs):
        if "/tarball/" in endpoint:
            return archive()
        if "/compare/" in endpoint:
            return b"diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+new\n"
        raise AssertionError(endpoint)

    monkeypatch.setattr(replay.cr, "gh_bytes", gh)
    monkeypatch.setattr(
        replay.cr, "repository_review_rules",
        lambda *_: "## Code Review Rules\n\nRepository rule.\n",
    )
    monkeypatch.setattr(replay.cr, "base_attribute_material", lambda _repo, base, paths=(): {"schema_version": 1, "base": base, "files": []})
    result = replay.export_replay(source, output)
    assert result["repository"] == "owner/repo"
    assert (output / "cases/pr-1/snapshot/app.py").is_file()
    assert set(result["cases"][0]) == {
        "id", "number", "head", "base", "snapshot", "diff", "rules",
        "snapshot_sha256", "diff_sha256", "rules_sha256",
        "base_attributes", "base_attributes_sha256",
    }
    assert "answer" not in json.dumps(result).lower()
    assert replay.validate_export(output) == result


def test_export_validation_detects_changed_bytes(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    output = tmp_path / "export"
    write(source, source_manifest())
    monkeypatch.setattr(
        replay.cr, "gh_bytes",
        lambda endpoint, **_kwargs: archive() if "/tarball/" in endpoint else b"diff",
    )
    monkeypatch.setattr(replay.cr, "repository_review_rules", lambda *_: "No rules.")
    monkeypatch.setattr(replay.cr, "base_attribute_material", lambda _repo, base, paths=(): {"schema_version": 1, "base": base, "files": []})
    replay.export_replay(source, output)
    (output / "cases/pr-1/snapshot/app.py").write_text("changed", encoding="utf-8")
    with pytest.raises(replay.ReplayError, match="no longer matches"):
        replay.validate_export(output)


def build_export(root: Path, cases=2) -> Path:
    records = []
    for index in range(1, cases + 1):
        case_root = root / "cases" / f"pr-{index}"
        snapshot = case_root / "snapshot"
        inputs = case_root / "input"
        snapshot.mkdir(parents=True)
        inputs.mkdir()
        (snapshot / f"only-{index}.py").write_text("value = 1\n", encoding="utf-8")
        diff = inputs / "pull-request.diff"
        rules = inputs / "repository-rules.md"
        diff.write_text(
            f"diff --git a/only-{index}.py b/only-{index}.py\n"
            f"--- a/only-{index}.py\n+++ b/only-{index}.py\n@@ -1 +1 @@\n-old\n+new\n",
            encoding="utf-8",
        )
        rules.write_text("## Code Review Rules\n\nLocal.\n", encoding="utf-8")
        attributes = inputs / "base-attributes.json"
        replay.write_object(attributes, {"schema_version": 1, "base": BASE, "files": []})
        records.append({
            "id": f"pr-{index}", "number": str(index), "head": str(index) * 40,
            "base": BASE, "snapshot": f"cases/pr-{index}/snapshot",
            "diff": f"cases/pr-{index}/input/pull-request.diff",
            "rules": f"cases/pr-{index}/input/repository-rules.md",
            "snapshot_sha256": replay.tree_digest(snapshot),
            "diff_sha256": replay.file_digest(diff),
            "rules_sha256": replay.file_digest(rules),
            "base_attributes": f"cases/pr-{index}/input/base-attributes.json",
            "base_attributes_sha256": replay.file_digest(attributes),
        })
    write(root / "manifest.json", {
        "schema_version": 2, "repository": "owner/repo", "cases": records,
    })
    return root


def candidate(identifier: str, root_cause: str) -> dict:
    return {
        "id": identifier,
        "path": "only-1.py",
        "line": 1,
        "side": "RIGHT",
        "severity": "P1",
        "input": "value is one",
        "execution_path": "load -> use",
        "root_cause": root_cause,
        "wrong_result": "uses the wrong value",
        "evidence": "only-1.py:1",
        "proof_targets": [{
            "path": "only-1.py", "line": 1, "reason": "shows the changed value",
        }],
    }


def prepare_run(monkeypatch) -> None:
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth")
    monkeypatch.setattr(replay.cr, "verify_managed_settings", lambda: None)
    monkeypatch.setattr(replay.cr, "verify_claude_version", lambda *_: None)


@pytest.mark.parametrize("effort", [None, "medium"])
def test_replay_records_large_preloaded_finder_inputs_without_live_refusal(tmp_path, monkeypatch, effort):
    export = build_export(tmp_path / "export", cases=1)
    manifest = replay.read_object(export / "manifest.json")
    case = manifest["cases"][0]
    snapshot = export / case["snapshot"]
    (snapshot / "only-1.py").write_bytes(b"X" * replay.cr.DEFAULT_PRELOAD_BUDGET_BYTES)
    case["snapshot_sha256"] = replay.tree_digest(snapshot)
    replay.write_object(export / "manifest.json", manifest)
    finder = tmp_path / "finder.md"
    finder.write_bytes(b"finder")
    prepare_run(monkeypatch)
    inputs = []
    def run(*args, **kwargs):
        inputs.append(replay.cr.pass_input_bytes(args[3]))
        return {"candidates": []}, {}, []
    monkeypatch.setattr(replay.cr, "run_pass", run)
    result = replay.run_replay(export, tmp_path / "results.json", finder, None, "claude",
                               replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True,
                               finder_effort=effort, preload_changed_files=True)
    assert result["complete"] and result["cases"][0]["status"] == "completed"
    assert len(inputs) == len(replay.cr.FINDER_PASSES)
    assert len(inputs[0]) > replay.cr.MAX_FINDER_PROMPT_BYTES
    assert result["cases"][0]["finder_input_utf8_bytes"] == {
        name: len(sent) for (name, _), sent in zip(replay.cr.FINDER_PASSES, inputs)
    }


def test_default_reviewer_identity_is_unchanged_without_measurement_options(tmp_path):
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    settings = replay.cr.reviewer_settings(replay.cr.DEFAULT_CLAUDE_VERSION)
    assert replay.reviewer_record(
        finder, checker, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
    ) == {
        "revision": HEAD,
        **settings,
        "settings_sha256": hashlib.sha256(replay.cr._json_bytes(settings)).hexdigest(),
        "finder_prompt_sha256": replay.file_digest(finder),
        "checker_prompt_sha256": replay.file_digest(checker),
        "harness_sha256": replay.harness_digest(),
    }


def test_single_pass_high_launches_only_finder_and_deduplicates_root_cause(
    tmp_path, monkeypatch,
):
    export = build_export(tmp_path / "export", cases=1)
    output = tmp_path / "results.json"
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    prepare_run(monkeypatch)
    commands = []
    prompts = []

    def run(command, **kwargs):
        commands.append(command)
        prompts.append(kwargs["input_bytes"])
        rows = [candidate("first", "same root"), candidate("second", " SAME   ROOT ")]
        body = {
            "is_error": False,
            "structured_output": {"candidates": rows},
            "usage": {"input_tokens": 1},
        }
        return replay.cr.subprocess.CompletedProcess(
            command, 0, json.dumps(body).encode(), b"",
        )

    monkeypatch.setattr(replay.cr, "_run", run)
    result = replay.run_replay(
        export, output, finder, checker, ["claude.cmd"],
        replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
        single_pass=True, finder_effort="high",
    )
    assert len(commands) == 1
    assert b"<preloaded_changed_files>" not in prompts[0]
    assert commands[0][commands[0].index("--effort") + 1] == "high"
    assert [row["id"] for row in result["cases"][0]["survivors"]] == [
        "coverage:first",
    ]
    assert "checker_usage" not in result["cases"][0]
    assert "checker_trace" not in result["cases"][0]
    assert result["reviewer"] == {
        **replay.reviewer_record(
            finder, checker, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
            single_pass=True, finder_effort="high",
        ),
    }
    assert result["reviewer"]["pass_structure"] == "single-pass"
    assert result["reviewer"]["finder_effort"] == "high"
    assert result["reviewer"]["checker_effort"] is None
    assert result["reviewer"]["overrides"] == {
        "single_pass": True, "finder_effort": "high",
    }


def test_preload_combines_with_single_pass_effort_and_reaches_the_launched_prompt(
    tmp_path, monkeypatch,
):
    export = build_export(tmp_path / "export", cases=1)
    output = tmp_path / "results.json"
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    prepare_run(monkeypatch)
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs["input_bytes"].decode("utf-8")))
        body = {
            "is_error": False,
            "structured_output": {"candidates": []},
            "usage": {},
        }
        return replay.cr.subprocess.CompletedProcess(
            command, 0, json.dumps(body).encode(), b"",
        )

    monkeypatch.setattr(replay.cr, "_run", run)
    result = replay.run_replay(
        export, output, finder, checker, ["claude.cmd"],
        replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
        single_pass=True, finder_effort="medium", preload_changed_files=True,
    )
    assert len(calls) == 1
    assert calls[0][0][calls[0][0].index("--effort") + 1] == "medium"
    block = calls[0][1].split("\n<preloaded_changed_files>\n", 1)[1].split(
        "\n</preloaded_changed_files>\n", 1,
    )[0]
    preload = json.loads(block)
    assert preload["budget_bytes"] == replay.cr.DEFAULT_PRELOAD_BUDGET_BYTES
    assert preload["entries"][0]["content"].splitlines() == ["value = 1"]
    assert result["reviewer"]["preload_changed_files"] is True
    assert result["reviewer"]["preload_budget_bytes"] == 600000
    assert result["reviewer"]["overrides"] == {
        "single_pass": True,
        "finder_effort": "medium",
        "preload_changed_files": True,
    }


def test_effort_overrides_reach_finder_and_checker_command_lines(tmp_path, monkeypatch):
    export = build_export(tmp_path / "export", cases=1)
    output = tmp_path / "results.json"
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    prepare_run(monkeypatch)
    commands = []

    def run(command, **_kwargs):
        commands.append(command)
        schema = json.loads(command[command.index("--json-schema") + 1])
        structured = (
            {"candidates": []}
            if "candidates" in schema["properties"] else {"decisions": []}
        )
        body = {"is_error": False, "structured_output": structured, "usage": {}}
        return replay.cr.subprocess.CompletedProcess(
            command, 0, json.dumps(body).encode(), b"",
        )

    monkeypatch.setattr(replay.cr, "_run", run)
    result = replay.run_replay(
        export, output, finder, checker, ["claude.cmd"],
        replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
        finder_effort="medium", checker_effort="low",
    )
    assert [command[command.index("--effort") + 1] for command in commands] == [
        "medium", "low",
    ]
    assert result["reviewer"]["pass_structure"] == "finder-checker"
    assert result["reviewer"]["finder_effort"] == "medium"
    assert result["reviewer"]["checker_effort"] == "low"
    assert result["reviewer"]["overrides"] == {
        "finder_effort": "medium", "checker_effort": "low",
    }


def test_run_records_each_case_error_incrementally_and_isolates_other_trees(tmp_path, monkeypatch):
    export = build_export(tmp_path / "export")
    output = tmp_path / "results.json"
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth")
    monkeypatch.setattr(replay.cr, "verify_managed_settings", lambda: None)
    monkeypatch.setattr(replay.cr, "verify_claude_version", lambda *_: None)
    snapshots = []
    efforts = []
    calls = 0

    def run(_executable, _root, snapshot, _prompt, schema, _credential, *, effort):
        nonlocal calls
        calls += 1
        snapshots.append(sorted(path.name for path in snapshot.iterdir()))
        efforts.append(effort)
        if calls == 4:
            raise replay.cr.ReviewError("case-specific failure")
        if schema is replay.cr.FINDER_SCHEMA:
            return {"candidates": []}, {"input_tokens": 1}, []
        return {"decisions": []}, {"input_tokens": 2}, []

    monkeypatch.setattr(replay.cr, "run_pass", run)
    actual_write = replay.write_object
    writes = []

    def capture(path, value):
        writes.append(copy.deepcopy(value))
        actual_write(path, value)

    monkeypatch.setattr(replay, "write_object", capture)
    result = replay.run_replay(
        export, output, finder, checker, ["claude.cmd"],
        replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
    )
    assert snapshots == [
        ["only-1.py"], ["only-1.py"], ["only-2.py"], ["only-2.py"],
    ]
    assert efforts == [
        replay.cr.FINDER_EFFORT, replay.cr.CHECKER_EFFORT,
        replay.cr.FINDER_EFFORT, replay.cr.CHECKER_EFFORT,
    ]
    assert result["reviewer"]["finder_effort"] == "xhigh"
    assert result["reviewer"]["checker_effort"] == "xhigh"
    settings = replay.cr.reviewer_settings(replay.cr.DEFAULT_CLAUDE_VERSION)
    assert result["reviewer"]["settings_sha256"] == hashlib.sha256(
        replay.cr._json_bytes(settings)
    ).hexdigest()
    assert [len(record["cases"]) for record in writes] == [0, 1, 2]
    assert result["cases"][0]["status"] == "completed"
    assert result["cases"][1] == {
        "case_id": "pr-2", "head": "2" * 40, "base": BASE,
        "status": "error", "error": "case-specific failure", "excluded_files": [],
        "finder_input_utf8_bytes": result["cases"][1]["finder_input_utf8_bytes"],
        # The finders finished and were paid for before the checker failed.
        "finder_usage": {"coverage": {"input_tokens": 1}},
        "checker_usage": result["cases"][1]["checker_usage"],
        "credential": {
            "finder:coverage": {"credentials": ["subscription-token"]},
            "checker:batch-1": {"credentials": ["subscription-token"]},
        },
    }
    assert all(size > 0 for size in result["cases"][1]["finder_input_utf8_bytes"].values())
    assert result["complete"] is False


def test_run_copies_only_the_two_manifest_hashed_input_files(tmp_path, monkeypatch):
    export = build_export(tmp_path / "export", cases=1)
    manifest_path = export / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    case = manifest["cases"][0]
    default_inputs = export / "cases/pr-1/input"
    (default_inputs / "unverified-neighbour.txt").write_text(
        "must not be copied", encoding="utf-8",
    )
    (default_inputs / "repository-rules.md").write_text(
        "wrong neighbouring rules", encoding="utf-8",
    )
    selected_rules = export / "cases/pr-1/selected/rules.md"
    selected_rules.parent.mkdir()
    selected_rules.write_text("selected rules", encoding="utf-8")
    case["rules"] = "cases/pr-1/selected/rules.md"
    case["rules_sha256"] = replay.file_digest(selected_rules)
    write(manifest_path, manifest)
    finder = tmp_path / "finder.md"
    finder.write_text("finder", encoding="utf-8")
    output = tmp_path / "results.json"
    prepare_run(monkeypatch)

    def run(_executable, run_root, _snapshot, prompt, _schema, _credential, *, effort):
        assert effort == replay.cr.LIVE_FINDER_EFFORT
        inputs = run_root.parent / "input"
        assert sorted(path.name for path in inputs.iterdir()) == [
            "pull-request.diff", "repository-rules.md",
        ]
        assert "selected rules" in prompt
        assert "wrong neighbouring rules" not in prompt
        return {"candidates": []}, {}, []

    monkeypatch.setattr(replay.cr, "run_pass", run)
    result = replay.run_replay(
        export, output, finder, None, ["claude.cmd"],
        replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
        single_pass=True, finder_effort=replay.cr.LIVE_FINDER_EFFORT,
    )
    assert result["complete"] is True


def test_run_records_canaries_tool_trace_and_invalidates_outside_read(tmp_path, monkeypatch):
    export = build_export(tmp_path / "export", cases=1)
    output = tmp_path / "results.json"
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth")
    monkeypatch.setattr(replay.cr, "verify_managed_settings", lambda: None)
    monkeypatch.setattr(replay.cr, "verify_claude_version", lambda *_: None)

    def run(_executable, _root, snapshot, _prompt, schema, _credential, *, effort):
        expected = (
            replay.cr.FINDER_EFFORT
            if schema is replay.cr.FINDER_SCHEMA else replay.cr.CHECKER_EFFORT
        )
        assert effort == expected
        if schema is replay.cr.FINDER_SCHEMA:
            trace = [{"tool": "Read", "input": {"file_path": str(snapshot / "only-1.py")}}]
            return {"candidates": []}, {}, trace
        return {"decisions": []}, {}, [
            {"tool": "Read", "input": {"file_path": str(tmp_path / "outside.txt")}},
        ]

    monkeypatch.setattr(replay.cr, "run_pass", run)
    result = replay.run_replay(
        export, output, finder, checker, "claude",
        replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
    )
    case = result["cases"][0]
    assert case["status"] == "invalid-leak"
    assert case["outside_reads"] == [str((tmp_path / "outside.txt").resolve())]
    assert set(case["canaries"]) == {"answer-key", "pull-request-thread", "later-commit"}
    assert case["finder_trace"] and case["checker_trace"]
    assert result["complete"] is False


def test_tool_result_spill_is_pass_local_but_canary_and_sibling_reads_leak(tmp_path):
    snapshot = tmp_path / "case" / "snapshot"
    inputs = tmp_path / "case" / "input"
    pass_root = tmp_path / "case" / "finder"
    snapshot.mkdir(parents=True)
    inputs.mkdir()
    spill = (
        pass_root / "profile/claude/projects/project/session/tool-results/toolu_123.txt"
    )
    spill.parent.mkdir(parents=True)
    spill.write_text("large tool result", encoding="utf-8")
    canary = tmp_path / "prohibited" / "answer-key.txt"
    sibling = tmp_path / "sibling-case/finder/profile/claude/projects/p/s/tool-results/x.txt"
    nearby = pass_root / "profile/claude/projects/project/session/other/x.txt"
    canary.parent.mkdir()
    sibling.parent.mkdir(parents=True)
    nearby.parent.mkdir(parents=True)
    canary.write_text("canary", encoding="utf-8")
    sibling.write_text("sibling", encoding="utf-8")
    nearby.write_text("not a tool-result spill", encoding="utf-8")
    trace = [
        {"tool": "Read", "input": {"file_path": str(spill)}},
        {"tool": "Read", "input": {"file_path": str(canary)}},
        {"tool": "Read", "input": {"file_path": str(sibling)}},
        {"tool": "Read", "input": {"file_path": str(nearby)}},
    ]
    assert replay._outside_trace_reads(trace, snapshot, inputs, pass_root) == sorted([
        str(canary.resolve()), str(sibling.resolve()), str(nearby.resolve()),
    ])


def test_relative_trace_paths_resolve_from_the_pass_working_directory(tmp_path):
    case = tmp_path / "case"
    snapshot = case / "snapshot"
    inputs = case / "input"
    pass_root = case / "finder"
    snapshot.mkdir(parents=True)
    inputs.mkdir()
    (pass_root / "work").mkdir(parents=True)
    source = snapshot / "app.py"
    source.write_text("value = 1\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    trace = [
        {"tool": "Read", "input": {"file_path": "../../snapshot/app.py"}},
        {"tool": "Read", "input": {"file_path": "../../../outside.txt"}},
    ]
    assert replay._outside_trace_reads(trace, snapshot, inputs, pass_root) == [
        str(outside.resolve()),
    ]


def test_recorded_usage_limit_becomes_replay_case_error(tmp_path, monkeypatch):
    export = build_export(tmp_path / "export", cases=1)
    output = tmp_path / "results.json"
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    recorded = json.loads(
        (FIXTURES / "connected_review_claude_usage_limit.json").read_text(encoding="utf-8")
    )
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth")
    monkeypatch.setattr(replay.cr, "verify_managed_settings", lambda: None)
    monkeypatch.setattr(replay.cr, "verify_claude_version", lambda *_: None)

    def run(command, **_kwargs):
        stdout = "\n".join(json.dumps(event) for event in recorded["events"]).encode()
        return replay.cr.subprocess.CompletedProcess(
            command, recorded["returncode"], stdout, recorded["stderr"].encode(),
        )

    monkeypatch.setattr(replay.cr, "_run", run)
    result = replay.run_replay(
        export, output, finder, checker, "claude",
        replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
    )
    assert result["complete"] is False
    assert result["cases"][0]["status"] == "error"
    assert "usage limit" in result["cases"][0]["error"].lower()
    assert "api_error_status=429" in result["cases"][0]["error"]


def test_resume_reruns_only_incomplete_cases_and_preserves_completed_case(tmp_path, monkeypatch):
    export = build_export(tmp_path / "export", cases=3)
    source = tmp_path / "partial-results.json"
    output = tmp_path / "resumed-results.json"
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    reviewer = replay.reviewer_record(
        finder, checker, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
    )
    reviewer["harness_sha256"] = "0" * 64
    completed = {
        "case_id": "pr-1", "head": "1" * 40, "base": BASE,
        "status": "completed", "survivors": [{"id": "kept-byte-for-byte"}],
        "finder_usage": {"input_tokens": 1}, "checker_usage": {"input_tokens": 2},
        "finder_trace": [], "checker_trace": [], "outside_reads": [], "canaries": {},
    }
    previous = {
        "schema_version": 1,
        "repository": "owner/repo",
        "manifest_cases": [
            {"case_id": f"pr-{index}", "head": str(index) * 40, "base": BASE}
            for index in range(1, 4)
        ],
        "reviewer": reviewer,
        "base_attribute_sources": {case["id"]: case["base_attributes_sha256"] for case in replay.validate_export(export)["cases"]},
        "complete": False,
        "cases": [
            completed,
            {"case_id": "pr-2", "head": "2" * 40, "base": BASE,
             "status": "invalid-leak", "outside_reads": ["old-false-positive"]},
            {"case_id": "pr-3", "head": "3" * 40, "base": BASE,
             "status": "error", "error": "usage limit"},
        ],
    }
    write(source, previous)
    source_bytes = source.read_bytes()
    completed_bytes = replay.cr._json_bytes(completed)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth")
    monkeypatch.setattr(replay.cr, "verify_managed_settings", lambda: None)
    monkeypatch.setattr(replay.cr, "verify_claude_version", lambda *_: None)
    visited = []

    def run(_executable, _root, snapshot, _prompt, schema, _credential, *, effort):
        visited.append((next(snapshot.iterdir()).name, schema, effort))
        if schema is replay.cr.FINDER_SCHEMA:
            return {"candidates": []}, {}, []
        return {"decisions": []}, {}, []

    monkeypatch.setattr(replay.cr, "run_pass", run)
    result = replay.run_replay(
        export, output, finder, checker, "claude",
        replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, source,
    )
    assert [name for name, _schema, _effort in visited] == [
        "only-2.py", "only-2.py",
        "only-3.py", "only-3.py",
    ]
    assert result["resumed_cases"] == ["pr-2", "pr-3"]
    assert replay.cr._json_bytes(result["cases"][0]) == completed_bytes
    assert source.read_bytes() == source_bytes
    current_harness = replay.harness_digest()
    assert result["case_harness_sha256"] == {
        "pr-1": "0" * 64, "pr-2": current_harness, "pr-3": current_harness,
    }
    assert result["complete"] is True
    assert output.is_file() and output != source


@pytest.mark.parametrize(
    "field",
    [
        "revision", "model", "finder_effort", "checker_effort",
        "claude_cli_version", "finder_prompt_sha256", "checker_prompt_sha256",
        "settings_sha256",
    ],
)
def test_resume_refuses_changed_reviewer_identity(tmp_path, field):
    export = build_export(tmp_path / "export", cases=1)
    source = tmp_path / "partial-results.json"
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    reviewer = replay.reviewer_record(
        finder, checker, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
    )
    reviewer[field] = "different"
    write(source, {
        "schema_version": 1,
        "repository": "owner/repo",
        "manifest_cases": [{"case_id": "pr-1", "head": "1" * 40, "base": BASE}],
        "reviewer": reviewer,
        "complete": False,
        "cases": [],
    })
    with pytest.raises(replay.ReplayError, match=field):
        replay.run_replay(
            export, tmp_path / "new-results.json", finder, checker, "claude",
            replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, source,
        )


@pytest.mark.parametrize("level", replay.EFFORT_LEVELS)
def test_run_parser_accepts_every_supported_effort(level):
    args = replay.parser().parse_args([
        "run", "--export", "export", "--output", "results.json",
        "--finder-prompt", "finder.md", "--checker-prompt", "checker.md",
        "--revision", HEAD, "--finder-effort", level, "--checker-effort", level,
    ])
    assert args.finder_effort == level
    assert args.checker_effort == level


def test_single_pass_parser_keeps_existing_checker_prompt_argument():
    args = replay.parser().parse_args([
        "run", "--export", "export", "--output", "results.json",
        "--finder-prompt", "finder.md", "--checker-prompt", "checker.md",
        "--revision", HEAD,
        "--single-pass", "--finder-effort", "medium",
    ])
    assert args.single_pass is True
    assert args.checker_prompt == Path("checker.md")


def test_run_parser_accepts_changed_file_preload_with_measurement_options():
    args = replay.parser().parse_args([
        "run", "--export", "export", "--output", "results.json",
        "--finder-prompt", "finder.md", "--checker-prompt", "checker.md",
        "--revision", HEAD, "--single-pass", "--finder-effort", "low",
        "--preload-changed-files",
    ])
    assert args.single_pass is True
    assert args.finder_effort == "low"
    assert args.preload_changed_files is True


def test_single_pass_refuses_unused_checker_effort(tmp_path):
    with pytest.raises(replay.ReplayError, match="cannot be used"):
        replay.run_replay(
            tmp_path / "export", tmp_path / "results.json", tmp_path / "finder.md",
            tmp_path / "checker.md", "claude", replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
            single_pass=True, checker_effort="low",
        )


@pytest.mark.parametrize(
    ("stored_options", "current_options", "difference"),
    [
        (
            {"single_pass": True, "finder_effort": "high"},
            {"single_pass": True, "finder_effort": "medium"},
            "finder_effort",
        ),
        (
            {"finder_effort": "high", "checker_effort": "medium"},
            {"finder_effort": "high", "checker_effort": "low"},
            "checker_effort",
        ),
        (
            {"single_pass": True, "finder_effort": "xhigh"},
            {"finder_effort": "xhigh"},
            "pass_structure",
        ),
        (
            {"single_pass": True, "finder_effort": "high",
             "preload_changed_files": True},
            {"single_pass": True, "finder_effort": "high"},
            "preload_changed_files",
        ),
        (
            {"preload_changed_files": True, "preload_budget_bytes": 599999},
            {"preload_changed_files": True},
            "preload_budget_bytes",
        ),
    ],
)
def test_resume_refuses_changed_measurement_configuration(
    tmp_path, stored_options, current_options, difference,
):
    export = build_export(tmp_path / "export", cases=1)
    source = tmp_path / "partial-results.json"
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_text("finder", encoding="utf-8")
    checker.write_text("checker", encoding="utf-8")
    reviewer = replay.reviewer_record(
        finder, checker, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
        **stored_options,
    )
    write(source, {
        "schema_version": 1,
        "repository": "owner/repo",
        "manifest_cases": [{"case_id": "pr-1", "head": "1" * 40, "base": BASE}],
        "reviewer": reviewer,
        "complete": False,
        "cases": [],
    })
    with pytest.raises(replay.ReplayError, match=difference):
        replay.run_replay(
            export, tmp_path / "new-results.json", finder, checker, "claude",
            replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, source,
            **current_options,
        )


def test_run_parser_accepts_resume_results_path():
    args = replay.parser().parse_args([
        "run", "--export", "export", "--output", "new.json",
        "--finder-prompt", "finder.md", "--checker-prompt", "checker.md",
        "--revision", HEAD, "--resume", "partial.json",
    ])
    assert args.resume == Path("partial.json")


def result_record(survivors: list[dict], *, complete=True, include_case=True) -> dict:
    cases = [{
        "case_id": "pr-1", "head": HEAD, "base": BASE,
        "status": "completed", "survivors": survivors,
    }] if include_case else []
    return {
        "schema_version": 1,
        "repository": "owner/repo",
        "manifest_cases": [{"case_id": "pr-1", "head": HEAD, "base": BASE}],
        "reviewer": {"revision": HEAD},
        "complete": complete,
        "cases": cases,
    }


def tradecraft_key() -> dict:
    defects = [
        {"id": f"f{index}", "categories": ["fixed", "unique"] if index < 10 else ["fixed"]}
        for index in range(17)
    ]
    defects.extend({"id": f"h{index}", "categories": ["harmful"]} for index in range(4))
    return {
        "repository": "owner/repo",
        "profile": "tradecraft",
        "thresholds": {
            "minimum_fixed": 12,
            "minimum_unique": 7,
            "maximum_harmful": 0,
            "maximum_noise_fraction": {"numerator": 1, "denominator": 20},
        },
        "defects": defects,
    }


def classifications(count: int) -> list[dict]:
    return [{
        "case_id": "pr-1", "candidate_id": f"candidate-{index}",
        "defect_id": f"f{index}", "noise": False, "reason": "same defect and place",
    } for index in range(count)]


def grade_files(tmp_path, results, key, rows):
    result_path = tmp_path / "results.json"
    key_path = tmp_path / "key.json"
    decisions_path = tmp_path / "decisions.json"
    write(result_path, results)
    write(key_path, key)
    write(decisions_path, {"classifications": rows})
    return replay.grade_replay(result_path, key_path, decisions_path)


def test_tradecraft_grade_requires_every_affirmed_bar_and_population(tmp_path):
    survivors = [{"id": f"candidate-{index}"} for index in range(12)]
    score = grade_files(tmp_path, result_record(survivors), tradecraft_key(), classifications(12))
    assert score["status"] == "scored" and score["pass"] is True
    key = tradecraft_key()
    del key["thresholds"]["maximum_harmful"]
    score = grade_files(tmp_path, result_record(survivors), key, classifications(12))
    assert score["status"] == "unscorable" and score["pass"] is False


def test_grade_carries_measurement_identity_through(tmp_path):
    reviewer = {
        "revision": HEAD,
        "model": replay.cr.DEFAULT_MODEL,
        "pass_structure": "single-pass",
        "finder_effort": "high",
        "checker_effort": None,
        "overrides": {"single_pass": True, "finder_effort": "high"},
    }
    results = result_record(
        [{"id": f"candidate-{index}"} for index in range(12)],
    )
    results["reviewer"] = reviewer
    score = grade_files(tmp_path, results, tradecraft_key(), classifications(12))
    assert score["reviewer"] == reviewer


def test_grade_requires_every_frozen_manifest_case(tmp_path):
    score = grade_files(
        tmp_path, result_record([], complete=False, include_case=False), tradecraft_key(), [],
    )
    assert score["status"] == "unscorable"
    assert "every frozen manifest case" in score["reason"]


def test_grade_requires_independent_classification_for_every_survivor(tmp_path):
    with pytest.raises(replay.ReplayError, match="every survivor"):
        grade_files(
            tmp_path, result_record([{"id": "candidate-0"}]), tradecraft_key(), [],
        )


def test_product_key_requires_recall_and_own_greptile_noise_baseline(tmp_path):
    key = {
        "repository": "owner/repo",
        "profile": "product",
        "thresholds": {
            "minimum_recall_fraction": {"numerator": 7, "denominator": 10},
            "maximum_noise_fraction": {"numerator": 0, "denominator": 1},
        },
        "defects": [{"id": f"f{index}", "categories": ["fixed"]} for index in range(10)],
    }
    score = grade_files(
        tmp_path, result_record([{"id": "candidate-0"}]), key, classifications(1),
    )
    assert score["status"] == "scored" and score["checks"]["recall"] is False
    del key["thresholds"]["maximum_noise_fraction"]
    score = grade_files(
        tmp_path, result_record([{"id": "candidate-0"}]), key, classifications(1),
    )
    assert score["status"] == "unscorable"


def test_change_proof_remains_unscorable_until_owner_sets_bar(tmp_path):
    key = {"repository": "owner/repo", "profile": "change-proof"}
    score = grade_files(tmp_path, result_record([]), key, [])
    assert score["status"] == "unscorable" and score["pass"] is False
    assert "owner-set" in score["reason"]


@pytest.mark.parametrize("effort", [None, "high"])
@pytest.mark.parametrize("preload", [False, True])
def test_replay_uses_offline_base_policy_for_all_prompt_paths(tmp_path, monkeypatch, effort, preload):
    from test_connected_review import attribute_material, file_diff
    export = build_export(tmp_path / "export", cases=1)
    manifest = replay.read_object(export / "manifest.json")
    case = manifest["cases"][0]
    snapshot = export / case["snapshot"]
    (snapshot / ".gitattributes").write_bytes(b"* linguist-generated\n")
    (snapshot / "package-lock.json").write_bytes(b"LOCK_SECRET" * 100)
    (snapshot / "generated.json").write_bytes(b"GEN_SECRET" * 100)
    (snapshot / "only-1.py").write_bytes(b"SOURCE_CONTROL")
    (export / case["diff"]).write_bytes((file_diff("package-lock.json", "LOCK_SECRET") + file_diff("generated.json", "GEN_SECRET") + file_diff("only-1.py")).encode())
    replay.write_object(export / case["base_attributes"], attribute_material({".gitattributes": b"generated.json linguist-generated\n"}))
    for field in ["diff", "base_attributes"]:
        case[field + "_sha256"] = replay.file_digest(export / case[field])
    case["snapshot_sha256"] = replay.tree_digest(snapshot)
    replay.write_object(export / "manifest.json", manifest)
    prepare_run(monkeypatch)
    monkeypatch.setattr(replay.cr, "gh_json", lambda *_args, **_kwargs: pytest.fail("must be offline"))
    monkeypatch.setattr(replay.cr, "gh_bytes", lambda *_args, **_kwargs: pytest.fail("must be offline"))
    prompts = []
    def run(_exe, _root, _snapshot, prompt, schema, _credential, **kwargs):
        prompts.append(prompt)
        assert (_snapshot / "package-lock.json").read_bytes().startswith(b"LOCK_SECRET")
        return ({"candidates": []} if schema == replay.cr.FINDER_SCHEMA else {"decisions": []}), {}, []
    monkeypatch.setattr(replay.cr, "run_pass", run)
    finder = tmp_path / "finder.md"; finder.write_bytes(b"finder")
    checker = tmp_path / "checker.md"; checker.write_bytes(b"checker")
    result = replay.run_replay(export, tmp_path / "results.json", finder, checker, "claude", replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
                               finder_effort=effort, checker_effort=effort, preload_changed_files=preload, preload_budget_bytes=14)
    assert result["complete"] and len(prompts) == 2
    assert result["cases"][0]["excluded_files"] == [
        {"path": "package-lock.json", "reason": "lockfile"}, {"path": "generated.json", "reason": "generated"},
    ]
    for prompt in prompts:
        assert "LOCK_SECRET" not in prompt and "GEN_SECRET" not in prompt
        assert "SOURCE_CONTROL" in prompt and "package-lock.json" in prompt and "generated.json" in prompt
        if preload:
            assert '"preloaded_bytes": 14' in prompt


@pytest.mark.parametrize("rehash_manifest", [False, True])
def test_replay_refuses_modified_base_attributes_before_launch(tmp_path, monkeypatch, rehash_manifest):
    export = build_export(tmp_path / "export", cases=1)
    manifest = replay.read_object(export / "manifest.json")
    case = manifest["cases"][0]
    material_path = export / case["base_attributes"]
    from test_connected_review import attribute_material
    material = attribute_material({".gitattributes": b"* linguist-generated\n"})
    material["files"][0]["sha256"] = "0" * 64
    replay.write_object(material_path, material)
    if rehash_manifest:
        case["base_attributes_sha256"] = replay.file_digest(material_path)
        replay.write_object(export / "manifest.json", manifest)
    monkeypatch.setattr(replay.cr, "run_pass", lambda *_args, **_kwargs: pytest.fail("must not launch"))
    with pytest.raises(replay.ReplayError, match="no longer match"):
        replay.run_replay(export, tmp_path / "results.json", tmp_path / "unused", None, "claude", replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True)


def test_older_export_remains_readable_but_new_run_names_exact_recovery(tmp_path):
    export = build_export(tmp_path / "export", cases=1)
    manifest = replay.read_object(export / "manifest.json")
    manifest["schema_version"] = 1
    case = manifest["cases"][0]
    del case["base_attributes"]
    del case["base_attributes_sha256"]
    replay.write_object(export / "manifest.json", manifest)
    assert replay.validate_export(export) == manifest
    with pytest.raises(replay.ReplayError, match="re-export into a new directory") as raised:
        replay.run_replay(export, tmp_path / "results.json", tmp_path / "unused", None, "claude", replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True)
    for required in ["owner/repo", "pr-1", BASE, "1" * 40, '"number": 1', "SOURCE.json", "NEW_DIRECTORY"]:
        assert required in str(raised.value)


def test_resume_cannot_mix_coverage_policy_or_budget(tmp_path):
    export = build_export(tmp_path / "export", cases=1)
    finder = tmp_path / "finder.md"; finder.write_bytes(b"finder")
    current = replay.reviewer_record(finder, None, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True)
    manifest = replay.validate_export(export)
    for field in ["coverage_policy_version", "max_finder_prompt_bytes"]:
        changed = {**current, field: current[field] + 1}
        results = {"repository": "owner/repo", "manifest_cases": [{"case_id": "pr-1", "head": "1" * 40, "base": BASE}], "reviewer": changed}
        path = tmp_path / "old-results.json"; replay.write_object(path, results)
        with pytest.raises(replay.ReplayError, match=field):
            replay._resume_cases(path, manifest, current)


def test_resume_compares_captured_base_attribute_source_hashes(tmp_path):
    export = build_export(tmp_path / "export", cases=1)
    manifest = replay.validate_export(export)
    finder = tmp_path / "finder.md"
    finder.write_bytes(b"finder")
    reviewer = replay.reviewer_record(finder, None, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True)
    record = {
        "repository": "owner/repo",
        "manifest_cases": [{"case_id": "pr-1", "head": "1" * 40, "base": BASE}],
        "reviewer": reviewer, "cases": [],
        "base_attribute_sources": {"pr-1": manifest["cases"][0]["base_attributes_sha256"]},
    }
    results = tmp_path / "results.json"
    replay.write_object(results, record)
    assert replay._resume_cases(results, manifest, reviewer)[1] == ["pr-1"]
    record["base_attribute_sources"]["pr-1"] = "0" * 64
    replay.write_object(results, record)
    with pytest.raises(replay.ReplayError, match="base attribute source hashes differ"):
        replay._resume_cases(results, manifest, reviewer)


# The replay takes the reviewer's credentials with the same precedence and fallback (#917).

def replay_cli(monkeypatch, outcomes):
    processes = []
    queue = list(outcomes)

    def run(command, **kwargs):
        environment = kwargs["environment"]
        pass_root = Path(kwargs["cwd"]).parent
        processes.append({
            "credentials": {name for name in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN") if name in environment},
            "pass_root": pass_root,
        })
        outcome = queue.pop(0)
        if outcome == "success":
            # The paying pass spills a tool result under its own root and reads it back.
            spill = pass_root / "profile/claude/projects/p/session/tool-results/spill.txt"
            spill.parent.mkdir(parents=True)
            spill.write_text("spill", encoding="utf-8")
            events = [
                {"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "name": "Read", "input": {"file_path": str(spill)}},
                ]}},
                {"type": "result", "is_error": False, "structured_output": {"candidates": []}, "usage": {}},
            ]
            stdout = "\n".join(json.dumps(item) for item in events).encode()
            return replay.cr.subprocess.CompletedProcess(command, 0, stdout, b"")
        recorded = json.loads((FIXTURES / outcome).read_text(encoding="utf-8"))
        stdout = "\n".join(json.dumps(item) for item in recorded["events"]).encode()
        return replay.cr.subprocess.CompletedProcess(command, 1, stdout, recorded["stderr"].encode())

    monkeypatch.setattr(replay.cr, "_run", run)
    return processes


def single_pass_replay(tmp_path, cases):
    export = build_export(tmp_path / "export", cases=cases)
    finder = tmp_path / "finder.md"
    finder.write_text("finder", encoding="utf-8")
    return replay.run_replay(export, tmp_path / "results.json", finder, None, ["claude.cmd"],
                             replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True)


def test_replay_runs_on_the_key_alone(tmp_path, monkeypatch):
    prepare_run(monkeypatch)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "replay-key")
    processes = replay_cli(monkeypatch, ["success"])
    result = single_pass_replay(tmp_path, 1)
    assert result["complete"]
    assert [row["credentials"] for row in processes] == [{"ANTHROPIC_API_KEY"}]
    assert result["cases"][0]["credential"] == {"finder:coverage": {"credentials": ["api-key"]}}


@pytest.mark.parametrize("value", [None, ""])
def test_replay_with_no_credential_refuses_before_any_case(tmp_path, monkeypatch, value):
    prepare_run(monkeypatch)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    if value is not None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", value)
    monkeypatch.setattr(replay.cr, "run_pass", lambda *_args, **_kwargs: pytest.fail("must not launch"))
    with pytest.raises(replay.ReplayError, match="no Claude credential is available; set ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN"):
        single_pass_replay(tmp_path, 1)


def test_each_replay_case_starts_on_the_key_and_falls_back_like_the_reviewer(tmp_path, monkeypatch):
    prepare_run(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "replay-key")
    processes = replay_cli(monkeypatch, [
        "connected_review_claude_key_spend_cap.json", "success",
        "connected_review_claude_key_credit_too_low.json", "success",
    ])
    result = single_pass_replay(tmp_path, 2)
    assert result["complete"], result["cases"]
    assert [row["credentials"] for row in processes] == [
        {"ANTHROPIC_API_KEY"}, {"CLAUDE_CODE_OAUTH_TOKEN"},
        {"ANTHROPIC_API_KEY"}, {"CLAUDE_CODE_OAUTH_TOKEN"},
    ]
    # The token pass keeps the pass root, so the leak check accepts its own spill.
    assert processes[0]["pass_root"] == processes[1]["pass_root"]
    assert all(case["outside_reads"] == [] for case in result["cases"])
    assert [case["credential"]["finder:coverage"]["switch_reply"] for case in result["cases"]] == [
        "monthly spend cap reached", "credit balance too low",
    ]


# The replay can apply the live reviewer's over-budget summary when asked (#902).

DELETED_DIFF = (
    "diff --git a/only-1.py b/only-1.py\n--- a/only-1.py\n+++ b/only-1.py\n@@ -1 +1 @@\n-old\n+new\n"
    "diff --git a/gone.py b/gone.py\ndeleted file mode 100644\nindex 1111111..0000000\n"
    "--- a/gone.py\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-first\r\n-second\n"
)


def deletion_export(root: Path) -> Path:
    export = build_export(root, cases=1)
    manifest = replay.read_object(export / "manifest.json")
    case = manifest["cases"][0]
    (export / case["diff"]).write_bytes(DELETED_DIFF.encode("utf-8").replace(b"-second", b"-second\xe9"))
    case["diff_sha256"] = replay.file_digest(export / case["diff"])
    replay.write_object(export / "manifest.json", manifest)
    return export


def summary_run(tmp_path, monkeypatch, *, read=None, single_pass=True, **options):
    export = deletion_export(tmp_path / "export")
    finder = tmp_path / "finder.md"
    checker = tmp_path / "checker.md"
    finder.write_bytes(b"finder")
    checker.write_bytes(b"checker")
    prepare_run(monkeypatch)
    launches = []

    def run(_executable, run_root, snapshot, prompt, schema, _credential, *, effort, **kwargs):
        folder = kwargs.get("readable")
        target = (read or (lambda _snapshot, folder: folder / "gone.py"))(snapshot, folder or run_root.parent / "deleted-at-base")
        launches.append({
            "schema": schema, "prompt": prompt, "readable": folder,
            "content": (folder / "gone.py").read_bytes() if folder else None,
        })
        trace = [{"tool": "Read", "input": {"file_path": str(target)}}]
        if schema is replay.cr.FINDER_SCHEMA:
            return {"candidates": []}, {}, trace
        return {"decisions": []}, {}, trace

    monkeypatch.setattr(replay.cr, "run_pass", run)
    result = replay.run_replay(
        export, tmp_path / "results.json", finder, None if single_pass else checker, "claude",
        replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=single_pass, **options,
    )
    return result, launches


@pytest.mark.parametrize("single_pass", [True, False])
def test_replay_summary_reads_its_case_folder_in_bounds(tmp_path, monkeypatch, single_pass):
    result, launches = summary_run(
        tmp_path, monkeypatch, single_pass=single_pass,
        summarise_deleted_files=True, summary_threshold_bytes=10,
    )
    case = result["cases"][0]
    assert case["status"] == "completed" and case["outside_reads"] == [] and result["complete"]
    assert case["summarised_deleted_files"] == [
        {"path": "gone.py", "reason": "deleted-summarised", "deleted_lines": 2},
    ]
    assert len(launches) == (1 if single_pass else 2)
    for launch in launches:
        assert launch["readable"].name == "deleted-at-base"
        assert launch["content"] == b"first\r\nsecond\xe9\n"
        assert "-first" not in launch["prompt"] and "<summarised_deleted_files>" in launch["prompt"]
    finder_launch = launches[0]
    assert case["finder_input_utf8_bytes"] == {
        name: len(replay.cr.pass_input_bytes(finder_launch["prompt"])) for name, _focus in replay.cr.FINDER_PASSES
    }
    before = case["finder_input_utf8_bytes_before_summary"]
    assert set(before) == set(case["finder_input_utf8_bytes"]) and before != case["finder_input_utf8_bytes"]


def test_replay_folder_is_out_of_bounds_for_a_case_that_did_not_summarise(tmp_path, monkeypatch):
    result, launches = summary_run(
        tmp_path, monkeypatch, summarise_deleted_files=True, summary_threshold_bytes=10_000_000,
    )
    case = result["cases"][0]
    assert launches[0]["readable"] is None and "<summarised_deleted_files>" not in launches[0]["prompt"]
    assert case["status"] == "invalid-leak" and case["outside_reads"][0].endswith("gone.py")
    assert "summarised_deleted_files" not in case and "finder_input_utf8_bytes_before_summary" not in case


def test_replay_summary_still_counts_prohibited_reads_as_leaks(tmp_path, monkeypatch):
    result, _launches = summary_run(
        tmp_path, monkeypatch, summarise_deleted_files=True, summary_threshold_bytes=10,
        read=lambda _snapshot, folder: folder.parent.parent / "prohibited" / "answer-key.txt",
    )
    case = result["cases"][0]
    assert case["status"] == "invalid-leak" and case["outside_reads"][0].endswith("answer-key.txt")


def test_replay_without_the_option_never_summarises(tmp_path, monkeypatch):
    monkeypatch.setattr(replay.cr, "MAX_FINDER_PROMPT_BYTES", 10)
    result, launches = summary_run(tmp_path, monkeypatch, read=lambda snapshot, _folder: snapshot / "only-1.py")
    case = result["cases"][0]
    assert case["status"] == "completed" and launches[0]["readable"] is None
    assert "-first" in launches[0]["prompt"]
    assert set(case) == {
        "case_id", "head", "base", "excluded_files", "finder_input_utf8_bytes", "status", "survivors",
        "finder_usage", "finder_trace", "outside_reads", "canaries", "credential",
    }
    assert "overrides" not in result["reviewer"] or "summarise_deleted_files" not in result["reviewer"]["overrides"]


def test_outside_reads_allow_only_the_named_summary_folder(tmp_path):
    case = tmp_path / "case"
    snapshot, inputs, folder = case / "snapshot", case / "input", case / "deleted-at-base"
    for directory in (snapshot, inputs, folder, tmp_path / "prohibited"):
        directory.mkdir(parents=True)
    trace = [
        {"tool": "Read", "input": {"file_path": str(folder / "gone.py")}},
        {"tool": "Grep", "input": {"path": str(folder)}},
        {"tool": "Read", "input": {"file_path": str(tmp_path / "prohibited" / "answer-key.txt")}},
    ]
    canary = str((tmp_path / "prohibited" / "answer-key.txt").resolve())
    assert replay._outside_trace_reads(trace, snapshot, inputs, case / "finder", folder) == [canary]
    assert replay._outside_trace_reads(trace, snapshot, inputs, case / "finder") == sorted([
        str((folder / "gone.py").resolve()), str(folder.resolve()), canary,
    ])


def test_summary_option_and_threshold_are_reviewer_identity(tmp_path):
    export = build_export(tmp_path / "export", cases=1)
    manifest = replay.validate_export(export)
    finder = tmp_path / "finder.md"
    finder.write_bytes(b"finder")
    plain = replay.reviewer_record(finder, None, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True)
    default = replay.reviewer_record(finder, None, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True,
                                     summarise_deleted_files=True)
    lowered = replay.reviewer_record(finder, None, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True,
                                     summarise_deleted_files=True, summary_threshold_bytes=10)
    assert default["overrides"]["summary_threshold_bytes"] == replay.cr.MAX_FINDER_PROMPT_BYTES
    assert lowered["overrides"] == {"single_pass": True, "summarise_deleted_files": True, "summary_threshold_bytes": 10}
    for stored, current in [(plain, default), (default, lowered), (lowered, plain)]:
        results = {"repository": "owner/repo", "manifest_cases": [{"case_id": "pr-1", "head": "1" * 40, "base": BASE}],
                   "reviewer": stored}
        path = tmp_path / "old-results.json"
        replay.write_object(path, results)
        with pytest.raises(replay.ReplayError, match="overrides"):
            replay._resume_cases(path, manifest, current)


def test_run_parser_accepts_the_summary_option_and_refuses_a_bare_threshold(tmp_path):
    args = replay.parser().parse_args([
        "run", "--export", "e", "--output", "o", "--finder-prompt", "f", "--checker-prompt", "c",
        "--revision", HEAD, "--single-pass", "--summarise-deleted-files", "--summary-threshold-bytes", "10",
    ])
    assert args.summarise_deleted_files is True and args.summary_threshold_bytes == 10
    with pytest.raises(replay.ReplayError, match="requires --summarise-deleted-files"):
        replay.run_replay(build_export(tmp_path / "export", cases=1), tmp_path / "results.json", tmp_path / "unused",
                          None, "claude", replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True,
                          summary_threshold_bytes=10)


def test_policy_two_results_cannot_resume_under_policy_three(tmp_path):
    export = build_export(tmp_path / "export", cases=1)
    finder = tmp_path / "finder.md"
    finder.write_bytes(b"finder")
    current = replay.reviewer_record(finder, None, replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True)
    assert current["coverage_policy_version"] == 3
    stored = {key: value for key, value in current.items() if key != "over_budget_summary"}
    stored["coverage_policy_version"] = 2
    results = {"repository": "owner/repo", "manifest_cases": [{"case_id": "pr-1", "head": "1" * 40, "base": BASE}],
               "reviewer": stored}
    path = tmp_path / "old-results.json"
    replay.write_object(path, results)
    with pytest.raises(replay.ReplayError, match="coverage_policy_version, over_budget_summary"):
        replay._resume_cases(path, replay.validate_export(export), current)


# The replay reads its API key from a named file and never echoes it (#902, row 5).

SENTINEL_KEY = "sk-ant-sentinel-0123456789"


def key_file(tmp_path, content: bytes = SENTINEL_KEY.encode("ascii") + b"\n") -> Path:
    path = tmp_path / "secrets" / "replay.key"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def recording_cli(monkeypatch, outcomes):
    """A fake CLI that records each launch's argv, stdin and credential values."""
    launches = []
    queue = list(outcomes)

    def run(command, **kwargs):
        environment = kwargs.get("environment") or {}
        launches.append({
            "argv": list(command),
            "stdin": kwargs.get("input_bytes") or b"",
            "credentials": {
                name: environment[name]
                for name in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN") if name in environment
            },
        })
        outcome = queue.pop(0)
        if isinstance(outcome, dict):
            events = [{"type": "result", "is_error": False, "structured_output": outcome, "usage": {}}]
            stdout = "\n".join(json.dumps(item) for item in events).encode()
            return replay.cr.subprocess.CompletedProcess(command, 0, stdout, b"")
        recorded = json.loads((FIXTURES / outcome).read_text(encoding="utf-8"))
        stdout = "\n".join(json.dumps(item) for item in recorded["events"]).encode()
        return replay.cr.subprocess.CompletedProcess(command, 1, stdout, recorded["stderr"].encode())

    monkeypatch.setattr(replay.cr, "_run", run)
    monkeypatch.setattr(replay.cr, "resolve_command", lambda _name, explicit=None: "claude")
    return launches


def key_file_main(tmp_path, key: Path, *extra: str) -> tuple[int, Path]:
    export = tmp_path / "export"
    if not export.exists():
        build_export(export, cases=1)
    finder = tmp_path / "finder.md"
    finder.write_text("finder", encoding="utf-8")
    output = tmp_path / "results.json"
    code = replay.main([
        "run", "--export", str(export), "--output", str(output), "--finder-prompt", str(finder),
        "--checker-prompt", str(finder), "--revision", HEAD, "--single-pass", "--finder-effort", "high",
        "--api-key-file", str(key), *extra,
    ])
    return code, output


def test_key_file_reaches_only_the_child_environment(tmp_path, monkeypatch, capsys):
    prepare_run(monkeypatch)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    launches = recording_cli(monkeypatch, [{"candidates": []}])
    code, output = key_file_main(tmp_path, key_file(tmp_path, b"\xef\xbb\xbf  " + SENTINEL_KEY.encode() + b"\r\n"))
    captured = capsys.readouterr()
    assert code == 0, captured.out
    assert [launch["credentials"] for launch in launches] == [{"ANTHROPIC_API_KEY": SENTINEL_KEY}]
    assert all(SENTINEL_KEY not in " ".join(launch["argv"]) for launch in launches)
    assert all(SENTINEL_KEY.encode() not in launch["stdin"] for launch in launches)
    assert SENTINEL_KEY not in captured.out + captured.err
    assert SENTINEL_KEY.encode() not in output.read_bytes()
    record = replay.read_object(output)
    assert record["credential_source"] == "api-key-file"
    assert record["cases"][0]["credential"] == {"finder:coverage": {"credentials": ["api-key"]}}


@pytest.mark.parametrize(("content", "problem"), [
    (None, "unreadable"),
    (SENTINEL_KEY.encode() + b"\xff\n", "not UTF-8 text"),
    (b" \r\n\t", "empty"),
    (SENTINEL_KEY.encode() + b"\n" + SENTINEL_KEY.encode() + b"\n", "more than one line or token"),
    (SENTINEL_KEY.encode() + b" second\n", "more than one line or token"),
])
def test_unusable_key_file_stops_before_launch_naming_only_the_path(tmp_path, monkeypatch, capsys, content, problem):
    prepare_run(monkeypatch)
    launches = recording_cli(monkeypatch, [])
    key = tmp_path / "secrets" / "missing.key" if content is None else key_file(tmp_path, content)
    code, output = key_file_main(tmp_path, key)
    captured = capsys.readouterr()
    assert code == 1 and launches == [] and not output.exists()
    cause = json.loads(captured.out)["cause"]
    assert cause == f"API key file is {problem}: {key}" or cause == f"API key file holds {problem}: {key}"
    assert SENTINEL_KEY not in captured.out + captured.err


def test_key_file_ignores_environment_credentials_and_never_switches(tmp_path, monkeypatch, capsys):
    prepare_run(monkeypatch)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "environment-token")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "environment-key")
    launches = recording_cli(monkeypatch, ["connected_review_claude_key_credit_too_low.json"])
    code, output = key_file_main(tmp_path, key_file(tmp_path))
    capsys.readouterr()
    assert code == 0
    assert [launch["credentials"] for launch in launches] == [{"ANTHROPIC_API_KEY": SENTINEL_KEY}]
    case = replay.read_object(output)["cases"][0]
    assert case["status"] == "error" and case["error"].startswith("Claude API key budget spent (")
    assert case["credential"] == {"finder:coverage": {"credentials": ["api-key"]}}
    assert replay.classify(case) == "void-billing"


def test_results_holding_the_key_are_refused_before_writing(tmp_path, monkeypatch, capsys):
    prepare_run(monkeypatch)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    echoed = candidate("echo", f"the key {SENTINEL_KEY} is echoed")
    del echoed["id"]
    echoed["id"] = "1"
    recording_cli(monkeypatch, [{"candidates": [echoed]}])
    code, output = key_file_main(tmp_path, key_file(tmp_path))
    captured = capsys.readouterr()
    assert code == 1
    assert json.loads(captured.out)["cause"] == replay.KEY_IN_RESULTS
    assert SENTINEL_KEY not in captured.out + captured.err
    assert SENTINEL_KEY.encode() not in output.read_bytes()
    assert replay.read_object(output)["cases"] == []


def test_run_without_key_file_records_the_environment_as_its_source(tmp_path, monkeypatch):
    prepare_run(monkeypatch)
    replay_cli(monkeypatch, ["success"])
    assert single_pass_replay(tmp_path, 1)["credential_source"] == "environment"


# Padding grows one case to a rung in the reviewer's own bytes (#902, row 6).

def generated_padding_material() -> dict:
    content = b"replay-padding/** linguist-generated\n"
    return {"schema_version": 1, "base": BASE, "files": [{
        "path": ".gitattributes",
        "content_base64": base64.b64encode(content).decode("ascii"),
        "sha256": hashlib.sha256(content).hexdigest(),
        "blob_sha": hashlib.sha1(b"blob %d\x00" % len(content) + content).hexdigest(),
    }]}


def rehash_case(export: Path, **changes) -> None:
    manifest = replay.read_object(export / "manifest.json")
    case = manifest["cases"][0]
    for name, content in changes.items():
        target = export / case[name]
        if isinstance(content, dict):
            replay.write_object(target, content)
        else:
            target.write_bytes(content)
        case[f"{name}_sha256"] = replay.file_digest(target)
    replay.write_object(export / "manifest.json", manifest)


def padded_run(tmp_path, monkeypatch, target, *, export=None, read=None, **options):
    export = export or build_export(tmp_path / "export", cases=1)
    finder = tmp_path / "finder.md"
    finder.write_bytes(b"finder")
    prepare_run(monkeypatch)
    launches = []

    def run(_executable, run_root, snapshot, prompt, schema, _credential, *, effort, **_kwargs):
        padding = snapshot / "replay-padding"
        launches.append({
            "prompt": prompt,
            "padding": {path.name: path.read_bytes() for path in sorted(padding.glob("*.py"))},
        })
        target_path = (read or (lambda root: root / "padding_001.py"))(padding)
        return {"candidates": []}, {}, [{"tool": "Read", "input": {"file_path": str(target_path)}}]

    monkeypatch.setattr(replay.cr, "run_pass", run)
    result = replay.run_replay(
        export, tmp_path / "results.json", finder, None, "claude", replay.cr.DEFAULT_CLAUDE_VERSION, HEAD,
        single_pass=True, finder_effort="high", pad_to_bytes=target, **options,
    )
    return result, launches


@pytest.mark.parametrize("target", [150_000, 333_333])
def test_padded_run_sizes_the_composed_finder_input_inside_the_window(tmp_path, monkeypatch, target):
    result, launches = padded_run(tmp_path, monkeypatch, target)
    case = result["cases"][0]
    sent = len(replay.cr.pass_input_bytes(launches[0]["prompt"]))
    assert target - replay.PADDING_WINDOW_BYTES <= sent <= target
    assert case["finder_input_utf8_bytes"] == {"coverage": sent}
    assert case["padding"]["measured_bytes"] == sent and case["padding"]["target_bytes"] == target
    assert case["padding"]["files"] == len(launches[0]["padding"]) >= 2
    assert result["reviewer"]["overrides"]["pad_to_bytes"] == target
    assert result["reviewer"]["overrides"]["pad_seed"] == replay.DEFAULT_PAD_SEED


def test_padding_is_deterministic_by_seed(tmp_path):
    export = build_export(tmp_path / "export", cases=1)
    first = replay.ladder_plan(export, [150_000])
    second = replay.ladder_plan(export, [150_000])
    other = replay.ladder_plan(export, [150_000], "another-seed")
    assert first == second
    assert first[1]["padded_diff_sha256"] != other[1]["padded_diff_sha256"]
    assert replay.padding_lines("s", 1) == replay.padding_lines("s", 1) != replay.padding_lines("s", 2)


def test_padding_is_inert_literals_and_comments():
    lines = replay.padding_lines(replay.DEFAULT_PAD_SEED, 1)
    content = replay.padding_content(lines)
    assert len(content) <= replay.PADDING_FILE_BYTES
    tree = ast.parse(content)
    assert isinstance(tree.body[0], ast.Expr)
    assert all(isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) for node in tree.body[1:])
    assert all(line.isascii() for line in lines)


def test_generated_padding_is_refused_before_launch(tmp_path, monkeypatch):
    export = build_export(tmp_path / "export", cases=1)
    rehash_case(export, base_attributes=generated_padding_material())
    monkeypatch.setattr(replay.cr, "run_pass", lambda *_args, **_kwargs: pytest.fail("must not launch"))
    with pytest.raises(replay.PaddingRefused, match="replay-padding/padding_001.py is excluded from coverage as generated"):
        padded_run(tmp_path, monkeypatch, 150_000, export=export)
    with pytest.raises(replay.PaddingRefused, match="excluded from coverage as generated"):
        replay.ladder_plan(export, [150_000])


def test_padding_refuses_the_deleted_file_summary_and_preload(tmp_path):
    export = build_export(tmp_path / "export", cases=1)
    for option in ("summarise_deleted_files", "preload_changed_files"):
        with pytest.raises(replay.ReplayError, match="--pad-to-bytes cannot be used with"):
            replay.run_replay(export, tmp_path / "results.json", tmp_path / "unused", None, "claude",
                              replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True, pad_to_bytes=150_000,
                              **{option: True})
    with pytest.raises(replay.ReplayError, match="--pad-seed requires --pad-to-bytes"):
        replay.run_replay(export, tmp_path / "results.json", tmp_path / "unused", None, "claude",
                          replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True, pad_seed="seed")


def test_padded_case_keeps_its_wholly_deleted_file_section(tmp_path, monkeypatch):
    result, launches = padded_run(tmp_path, monkeypatch, 150_000, export=deletion_export(tmp_path / "export"))
    case = result["cases"][0]
    assert case["status"] == "completed" and "summarised_deleted_files" not in case
    assert "-first" in launches[0]["prompt"] and "<summarised_deleted_files>" not in launches[0]["prompt"]


def test_padding_surrounds_the_case_sections():
    case = (
        "diff --git a/one.py b/one.py\n--- a/one.py\n+++ b/one.py\n@@ -1 +1 @@\n-a\n+b\n"
        "diff --git a/two.py b/two.py\n--- a/two.py\n+++ b/two.py\n@@ -1 +1 @@\n-a\n+b\n"
    )
    files = [(replay.padding_path(index), ("X = 1",)) for index in (1, 2, 3)]
    order = [record["path"] for record in replay.cr._changed_file_records(replay.padded_diff(case, files))]
    assert order == [
        "replay-padding/padding_001.py", "replay-padding/padding_002.py", "one.py", "two.py",
        "replay-padding/padding_003.py",
    ]
    assert replay.padded_diff(case, []) == case


def test_padding_lands_in_the_copied_snapshot_only(tmp_path, monkeypatch):
    export = build_export(tmp_path / "export", cases=1)
    before = replay.tree_digest(export)
    result, launches = padded_run(tmp_path, monkeypatch, 150_000, export=export)
    case = result["cases"][0]
    assert case["status"] == "completed" and case["outside_reads"] == []
    written = launches[0]["padding"]
    assert written["padding_001.py"] == replay.padding_content(replay.padding_lines(replay.DEFAULT_PAD_SEED, 1))
    assert sum(content.count(b"\n") for content in written.values()) == case["padding"]["lines"]
    assert replay.tree_digest(export) == before


def test_padding_refuses_a_taken_path_and_an_oversized_case(tmp_path, monkeypatch):
    export = build_export(tmp_path / "export", cases=1)
    monkeypatch.setattr(replay.cr, "run_pass", lambda *_args, **_kwargs: pytest.fail("must not launch"))
    with pytest.raises(replay.PaddingRefused, match="case is larger than the rung"):
        padded_run(tmp_path, monkeypatch, 100, export=export)
    taken = export / "cases/pr-1/snapshot/replay-padding"
    taken.mkdir()
    (taken / "kept.py").write_text("x = 1\n", encoding="utf-8")
    rehash_case(export)
    manifest = replay.read_object(export / "manifest.json")
    manifest["cases"][0]["snapshot_sha256"] = replay.tree_digest(export / "cases/pr-1/snapshot")
    replay.write_object(export / "manifest.json", manifest)
    with pytest.raises(replay.PaddingRefused, match="already in the case's snapshot"):
        padded_run(tmp_path, monkeypatch, 150_000, export=export)


def test_ladder_plan_needs_no_credential_and_launches_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setattr(replay.cr, "_run", lambda *_args, **_kwargs: pytest.fail("must not launch"))
    export = build_export(tmp_path / "export", cases=1)
    assert replay.main(["ladder-plan", "--export", str(export), "--rungs", "150000,300000"]) == 0
    rows = json.loads(capsys.readouterr().out)["rungs"]
    assert [row["rung"] for row in rows] == ["natural", 150_000, 300_000]
    assert rows[0]["files"] == 0 and rows[0]["measured_bytes"] < 150_000
    for row in rows[1:]:
        assert row["rung"] - replay.PADDING_WINDOW_BYTES <= row["measured_bytes"] <= row["rung"]
        assert set(row) == {"rung", "measured_bytes", "files", "lines", "padded_diff_sha256"}


def test_ladder_plan_refuses_unordered_rungs_and_several_cases(tmp_path):
    with pytest.raises(replay.ReplayError, match="strictly ascending"):
        replay.parse_rungs("300000,150000")
    with pytest.raises(replay.ReplayError, match="exactly one case"):
        replay.ladder_plan(build_export(tmp_path / "export", cases=2), [150_000])


# The defect key, the match rule and classification (#902, row 6).

def defect_key(**changes) -> dict:
    key = {
        "repository": "owner/repo", "number": 1, "head": "1" * 40, "base": BASE,
        "source": {"comment_url": "https://example.invalid/comment/1", "fixing_commit": "c" * 40},
        "anchors": [{"path": "only-1.py", "side": "RIGHT", "line_start": 1, "line_end": 31}],
        "root_cause": "The new value replaces the old one unchecked.",
        "wrong_result": "Callers read the wrong value.",
    }
    key.update(changes)
    return key


def survivor(identifier="coverage:1", path="only-1.py", line=1, side="RIGHT") -> dict:
    return {**candidate(identifier, "unchecked value"), "path": path, "line": line, "side": side}


def match_file(tmp_path, rows) -> Path:
    path = tmp_path / "ladder-matches.json"
    write(path, {"matches": [
        {"run": run, "survivor_id": identifier, "root_cause_same": same, "wrong_result_same": same,
         "reason": "same unchecked value"}
        for run, identifier, same in rows
    ]})
    return path


@pytest.mark.parametrize("change", [
    {"anchors": []},
    {"anchors": [{"path": "only-1.py", "side": "BOTH", "line_start": 1, "line_end": 2}]},
    {"anchors": [{"path": "only-1.py", "side": "RIGHT", "line_start": 5, "line_end": 2}]},
    {"head": "short"},
    {"root_cause": " "},
    {"source": {"comment_url": "x"}},
    {"extra": True},
])
def test_defect_key_refuses_malformed_fields(change):
    with pytest.raises(replay.ReplayError, match="defect key"):
        replay.validate_defect_key(defect_key(**change))


def test_match_rule_needs_an_anchor_and_both_judgments(tmp_path):
    anchors = defect_key()["anchors"]
    inside, outside = survivor("coverage:1"), survivor("coverage:2", line=40)
    other_side = survivor("coverage:3", side="LEFT")
    case = {"survivors": [inside, outside, other_side]}
    assert [replay.anchor_matches(row, anchors) for row in (inside, outside, other_side)] == [True, False, False]
    assert replay.run_found("natural-r1-a1", case, anchors, {}) is None
    judged = replay.read_matches(match_file(tmp_path, [("natural-r1-a1", "coverage:1", True)]))
    assert replay.run_found("natural-r1-a1", case, anchors, judged) is True
    half = replay.read_matches(match_file(tmp_path, [("natural-r1-a1", "coverage:1", False)]))
    assert replay.run_found("natural-r1-a1", case, anchors, half) is False
    assert replay.run_found("natural-r1-a1", {"survivors": [outside]}, anchors, {}) is False
    with pytest.raises(replay.ReplayError, match="outside every anchor"):
        replay.check_match_records(
            replay.read_matches(match_file(tmp_path, [("natural-r1-a1", "coverage:2", True)])),
            {"natural-r1-a1": case}, anchors,
        )
    with pytest.raises(replay.ReplayError, match="no finished run"):
        replay.check_match_records(judged, {}, anchors)


@pytest.mark.parametrize(("result", "expected"), [
    ({"status": "completed"}, "finished"),
    ({"status": "error", "error": "Claude API key budget spent (credit balance too low) and no subscription token is set: x"}, "void-billing"),
    ({"status": "error", "error": "Claude API key budget spent (spend limit reached) and no subscription token is set: x"}, "void-billing"),
    ({"status": "error", "error": "Claude API key command failed: result=Prompt is too long"}, "not-finished"),
    ({"status": "error", "error": "command timed out (claude) after 3600 seconds"}, "not-finished"),
    ({"status": "error", "error": "Claude API key rate limit reached: x"}, "void-infrastructure"),
    ({"status": "error", "error": "Claude API key authentication failed: x"}, "void-infrastructure"),
    ({"status": "invalid-leak"}, "void-infrastructure"),
    ({"status": "error", "error": "Claude returned malformed structured output"}, "unrecognised"),
    ({"status": "error", "error": "Your credit is exhausted"}, "unrecognised"),
])
def test_classify_keeps_billing_out_of_size_failures(result, expected):
    assert replay.classify(result) == expected


@pytest.mark.parametrize(("outcomes", "decision"), [
    ([True, True, True, True, True], "moves-to:3000000"),
    ([True, True, False, True, True], "moves-to:1200000"),
    ([True, False, False, False, False], "stays"),
    ([False, True, True, True, True], "lowest-failed"),
])
def test_decision_takes_the_largest_rung_with_no_failure_at_or_below(outcomes, decision):
    rungs = [600_000, 1_200_000, 1_800_000, 2_400_000, 3_000_000]
    assert replay.decide(list(zip(rungs, outcomes))) == decision


# The ladder driver: live match, order, voids and qualification (#902, row 6).

LADDER_RUNGS = [150_000, 300_000]


def ladder_setup(tmp_path, monkeypatch, outcomes, *, version="2.1.280"):
    export = build_export(tmp_path / "export", cases=1)
    defect = tmp_path / "ladder-defect.json"
    write(defect, defect_key())
    monkeypatch.setattr(replay.cr, "verify_managed_settings", lambda: None)
    versions = []

    def run(command, **_kwargs):
        versions.append(list(command))
        assert command[-1] == "--version"
        return replay.cr.subprocess.CompletedProcess(command, 0, f"{version} (Claude Code)\n".encode(), b"")

    monkeypatch.setattr(replay.cr, "_run", run)
    queue = list(outcomes)
    launches = []

    def launch(_executable, run_root, _snapshot, prompt, _schema, credential, *, effort, **_kwargs):
        launches.append({"effort": effort, "bytes": len(replay.cr.pass_input_bytes(prompt)),
                         "credential": (credential.kind, credential.secret)})
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return {"candidates": outcome}, {
            "input_tokens": 10, "cache_creation_input_tokens": 1_000, "cache_read_input_tokens": 100,
            "output_tokens": 50, "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 1_000},
        }, []

    monkeypatch.setattr(replay.cr, "run_pass", launch)
    return export, defect, launches


def ladder(tmp_path, export, defect, matches=None):
    return replay.run_ladder(
        export, defect, SENTINEL_KEY, "claude", tmp_path / "ladder", LADDER_RUNGS, HEAD, matches_path=matches,
    )


def found_rows():
    return [{**survivor("1"), "id": "1"}]


def billing():
    return replay.cr.KeyBudgetSpent("credit balance too low", "Credit balance is too low")


def test_ladder_qualifies_then_runs_every_rung_twice_in_order(tmp_path, monkeypatch):
    export, defect, launches = ladder_setup(tmp_path, monkeypatch, [found_rows()] * 2 + [[]] * 4)
    assert ladder(tmp_path, export, defect)["status"] == "awaiting-matches"
    assert len(launches) == 2
    matches = match_file(tmp_path, [("natural-r1-a1", "coverage:1", True), ("natural-r2-a1", "coverage:1", True)])
    result = ladder(tmp_path, export, defect, matches)
    assert result["status"] == "complete"
    runs = sorted(path.stem for path in (tmp_path / "ladder/runs").glob("*.json"))
    assert runs == sorted(["natural-r1-a1", "natural-r2-a1", "150000-r1-a1", "150000-r2-a1",
                           "300000-r1-a1", "300000-r2-a1"])
    assert [launch["effort"] for launch in launches] == ["high"] * 6
    assert all(launch["credential"] == ("api-key", SENTINEL_KEY) for launch in launches)
    assert [launch["bytes"] <= rung for launch, rung in zip(launches[2:], [150_000] * 2 + [300_000] * 2)] == [True] * 4
    assert launches[2]["bytes"] >= 150_000 - replay.PADDING_WINDOW_BYTES
    ladder_record = replay.read_object(tmp_path / "ladder/ladder.json")
    assert ladder_record["live_match"]["claude_cli_version"] == replay.workflow_cli_pin()
    assert ladder_record["live_match"]["finder_effort"] == "high"
    assert SENTINEL_KEY.encode() not in b"".join(path.read_bytes() for path in (tmp_path / "ladder").rglob("*.json"))


def test_ladder_stops_when_the_case_does_not_qualify(tmp_path, monkeypatch):
    export, defect, launches = ladder_setup(tmp_path, monkeypatch, [found_rows(), []])
    result = ladder(tmp_path, export, defect)
    assert result == {"status": "case-not-qualified", "found": [None, False]}
    assert len(launches) == 2


def test_ladder_halts_on_billing_and_resumes_with_a_new_attempt(tmp_path, monkeypatch):
    export, defect, launches = ladder_setup(tmp_path, monkeypatch, [found_rows(), billing()])
    result = ladder(tmp_path, export, defect)
    assert result["status"] == "halted" and result["class"] == "void-billing" and result["run"] == "natural-r2-a1"
    monkeypatch.setattr(replay.cr, "run_pass", lambda *_a, **_k: ({"candidates": found_rows()}, {}, []))
    assert ladder(tmp_path, export, defect)["status"] == "awaiting-matches"
    assert (tmp_path / "ladder/runs/natural-r2-a2.json").is_file()


def test_ladder_reruns_one_infrastructure_void_and_halts_on_the_second(tmp_path, monkeypatch):
    rate = replay.cr.ReviewError("Claude API key rate limit reached: x")
    export, defect, launches = ladder_setup(tmp_path, monkeypatch, [rate, found_rows(), rate])
    result = ladder(tmp_path, export, defect)
    assert result["status"] == "halted" and result["class"] == "void-infrastructure"
    assert result["run"] == "natural-r2-a1" and len(launches) == 3


def test_second_unrecognised_outcome_marks_the_rung_not_passed(tmp_path, monkeypatch):
    odd = replay.cr.ReviewError("Claude returned malformed structured output")
    export, defect, _launches = ladder_setup(tmp_path, monkeypatch, [found_rows()] * 2 + [odd])
    matches = match_file(tmp_path, [("natural-r1-a1", "coverage:1", True), ("natural-r2-a1", "coverage:1", True)])
    result = ladder(tmp_path, export, defect, matches)
    assert result["status"] == "halted" and result["class"] == "unrecognised" and result["run"] == "150000-r1-a1"
    monkeypatch.setattr(replay.cr, "run_pass", _sequence([odd, [], [], [], []]))
    assert ladder(tmp_path, export, defect, matches)["status"] == "complete"
    summary = replay.ladder_summary(tmp_path / "ladder", matches, ROOT / "lib/rates.json")
    assert [row["outcome"] for row in summary["rows"]] == ["passed", "not-passed", "failed"]
    assert summary["decision"] == "lowest-failed"
    assert "Unrecognised outcome of 150000-r1-a1" in replay.summary_table(summary)


def _sequence(outcomes):
    queue = list(outcomes)

    def launch(*_args, **_kwargs):
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return {"candidates": outcome}, {}, []
    return launch


def test_ladder_refuses_a_cli_other_than_the_workflow_pin(tmp_path, monkeypatch):
    export, defect, launches = ladder_setup(tmp_path, monkeypatch, [], version="2.1.279")
    with pytest.raises(replay.ReplayError, match="Claude CLI version is 2.1.279, expected 2.1.280"):
        ladder(tmp_path, export, defect)
    assert launches == [] and not (tmp_path / "ladder").exists()


def test_ladder_refuses_settings_other_than_the_live_reviewer(tmp_path, monkeypatch):
    export, defect, launches = ladder_setup(tmp_path, monkeypatch, [])
    monkeypatch.setattr(replay.cr, "LIVE_FINDER_EFFORT", "xhigh")
    with pytest.raises(replay.ReplayError, match='would not run the live reviewer: finder_effort: ladder "high", live "xhigh"'):
        ladder(tmp_path, export, defect)
    assert launches == []


def test_ladder_refuses_a_defect_key_for_another_case(tmp_path, monkeypatch):
    export, defect, launches = ladder_setup(tmp_path, monkeypatch, [])
    write(defect, defect_key(number=2))
    with pytest.raises(replay.ReplayError, match="another case"):
        ladder(tmp_path, export, defect)


def test_ladder_verify_names_each_difference_from_the_tree(tmp_path, monkeypatch, capsys):
    export, defect, _launches = ladder_setup(tmp_path, monkeypatch, [[], []])
    ladder(tmp_path, export, defect)
    output = str(tmp_path / "ladder")
    assert replay.main(["ladder-verify", "--output-dir", output]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "verified"
    workflow = tmp_path / "workflow.yml"
    workflow.write_text("env:\n  CLAUDE_CLI_VERSION: 2.1.300\n", encoding="utf-8")
    finder = tmp_path / "finder.md"
    finder.write_text("changed finder", encoding="utf-8")
    for name, target, attribute, value in (
        ("claude_cli_version", replay, "REVIEWER_WORKFLOW", workflow),
        ("finder_effort", replay.cr, "LIVE_FINDER_EFFORT", "xhigh"),
        ("finder_prompt_sha256", replay, "LIVE_FINDER_PROMPT", finder),
    ):
        with monkeypatch.context() as scoped:
            scoped.setattr(target, attribute, value)
            assert replay.main(["ladder-verify", "--output-dir", output]) == 1
            differences = json.loads(capsys.readouterr().out)["differences"]
            assert [item.split(":")[0] for item in differences] == [name]


def test_ladder_summary_reports_each_run_and_the_decision(tmp_path, monkeypatch, capsys):
    export, defect, _launches = ladder_setup(tmp_path, monkeypatch, [found_rows()] * 6)
    rows = [("natural-r1-a1", "coverage:1", True), ("natural-r2-a1", "coverage:1", True)]
    ladder(tmp_path, export, defect, match_file(tmp_path, rows))
    rows += [(f"{rung}-r{run}-a1", "coverage:1", True) for rung in LADDER_RUNGS for run in (1, 2)]
    matches = match_file(tmp_path, rows)
    reference = tmp_path / "reference.json"
    write(reference, {"reviewer": {"model": replay.cr.DEFAULT_MODEL}, "cases": [{"status": "completed", "survivors": [{"root_cause": "private"}],
                                  "finder_input_utf8_bytes": {"coverage": 701_504},
                                  "finder_usage": {"coverage": {"input_tokens": 1, "cache_creation_input_tokens": 2,
                                                                "cache_read_input_tokens": 3, "output_tokens": 4}}}]})
    assert replay.main(["ladder-summary", "--output-dir", str(tmp_path / "ladder"), "--matches", str(matches),
                        "--reference", f"#557={reference}"]) == 0
    table = capsys.readouterr().out
    summary = replay.read_object(tmp_path / "ladder/summary.json")
    assert [row["outcome"] for row in summary["rows"]] == ["passed"] * 3
    assert summary["decision"] == "stays"
    first = summary["rows"][1]["runs"][0]
    assert first["class"] == "finished" and first["found"] is True and first["cost_basis"] == "duration"
    # 10 input at $4, 100 cache reads at $0.20, 50 output at $20 and 1,000 one-hour writes at $8, per million.
    assert first["cost_usd"] == "0.0091"
    assert summary["references"][0]["cost_basis"] == "legacy" and "private" not in json.dumps(summary)
    assert summary["live_match"]["finder_effort"] == "high"
    assert set(summary["digests"]["runs"]) == {row[0] for row in rows}
    assert "| 150000 |" in table and "#557" in table and "Decision: stays." in table
    assert table.isascii()


def test_ladder_summary_refuses_an_unjudged_anchored_survivor(tmp_path, monkeypatch):
    export, defect, _launches = ladder_setup(tmp_path, monkeypatch, [found_rows()] * 6)
    rows = [("natural-r1-a1", "coverage:1", True), ("natural-r2-a1", "coverage:1", True)]
    matches = match_file(tmp_path, rows)
    ladder(tmp_path, export, defect, matches)
    with pytest.raises(replay.ReplayError, match="150000-r1-a1 has no match record"):
        replay.ladder_summary(tmp_path / "ladder", matches, ROOT / "lib/rates.json")


def test_a_rung_with_one_pass_and_one_miss_fails(tmp_path, monkeypatch):
    export, defect, _launches = ladder_setup(tmp_path, monkeypatch, [found_rows()] * 3 + [[]] + [found_rows()] * 2)
    rows = [("natural-r1-a1", "coverage:1", True), ("natural-r2-a1", "coverage:1", True)]
    ladder(tmp_path, export, defect, match_file(tmp_path, rows))
    rows += [("150000-r1-a1", "coverage:1", True), ("300000-r1-a1", "coverage:1", True),
             ("300000-r2-a1", "coverage:1", True)]
    summary = replay.ladder_summary(tmp_path / "ladder", match_file(tmp_path, rows), ROOT / "lib/rates.json")
    assert [row["outcome"] for row in summary["rows"]] == ["passed", "failed", "passed"]
    assert [run["found"] for run in summary["rows"][1]["runs"]] == [True, False]
    assert summary["decision"] == "lowest-failed"


# #951's first review round: identity, the budget's own failure, and the summary's inputs (#902).

def finished_ladder(tmp_path, monkeypatch):
    export, defect, launches = ladder_setup(tmp_path, monkeypatch, [found_rows()] * 6)
    rows = [("natural-r1-a1", "coverage:1", True), ("natural-r2-a1", "coverage:1", True)]
    ladder(tmp_path, export, defect, match_file(tmp_path, rows))
    rows += [(f"{rung}-r{run}-a1", "coverage:1", True) for rung in LADDER_RUNGS for run in (1, 2)]
    return tmp_path / "ladder", match_file(tmp_path, rows)


def foreign_copy(output: Path, source: str, target: str, change) -> Path:
    record = replay.read_object(output / "runs" / f"{source}.json")
    change(record)
    path = output / "runs" / f"{target}.json"
    replay.write_object(path, record)
    return path


def other_seed(record):
    record["reviewer"]["overrides"]["pad_seed"] = "another-seed"
    record["cases"][0]["padding"]["seed"] = "another-seed"


def other_effort(record):
    record["reviewer"]["finder_effort"] = "xhigh"


def padded_natural(record):
    record["reviewer"]["overrides"]["pad_to_bytes"] = 150_000


def other_export(record):
    record["export_manifest_sha256"] = "0" * 64


@pytest.mark.parametrize(("source", "target", "change", "field"), [
    ("150000-r1-a1", "150000-r1-a2", other_seed, "pad_seed"),
    ("150000-r1-a1", "300000-r1-a2", lambda _record: None, "pad_to_bytes"),
    ("150000-r1-a1", "150000-r2-a2", other_effort, "reviewer finder_effort"),
    ("natural-r1-a1", "natural-r1-a2", padded_natural, "padding"),
    ("150000-r1-a1", "150000-r1-a2", other_export, "export_manifest_sha256"),
])
def test_a_run_file_from_another_ladder_is_refused_naming_the_field(tmp_path, monkeypatch, source, target, change, field):
    output, matches = finished_ladder(tmp_path, monkeypatch)
    foreign_copy(output, source, target, change)
    with pytest.raises(replay.ReplayError, match=f"run file {target}.json records {field} "):
        replay.ladder_summary(output, matches, ROOT / "lib/rates.json")


def test_a_run_recorded_before_the_export_digest_was_kept_still_counts(tmp_path, monkeypatch):
    output, matches = finished_ladder(tmp_path, monkeypatch)
    for path in (output / "runs").glob("*.json"):
        record = replay.read_object(path)
        assert record.pop("export_manifest_sha256") == replay.read_object(output / "ladder.json")["export_manifest_sha256"]
        replay.write_object(path, record)
    summary = replay.ladder_summary(output, matches, ROOT / "lib/rates.json")
    assert summary["decision"] == "stays" and [row["outcome"] for row in summary["rows"]] == ["passed"] * 3


@pytest.mark.parametrize(("rungs", "decision"), [
    ([(300_000, True), (600_000, False)], "lowest-failed"),
    ([(300_000, True), (600_000, True), (1_200_000, False)], "stays"),
    ([(300_000, True), (600_000, True), (1_200_000, True)], "moves-to:1200000"),
])
def test_a_failure_at_or_below_the_budget_goes_to_the_owner(rungs, decision):
    assert replay.decide(rungs) == decision


def test_a_blank_seed_is_refused_by_the_plan_and_the_run(tmp_path):
    export = build_export(tmp_path / "export", cases=1)
    for seed in ("", "  "):
        with pytest.raises(replay.ReplayError, match="--pad-seed cannot be empty"):
            replay.ladder_plan(export, [150_000], seed)
        with pytest.raises(replay.ReplayError, match="--pad-seed cannot be empty"):
            replay.run_replay(export, tmp_path / "results.json", tmp_path / "unused", None, "claude",
                              replay.cr.DEFAULT_CLAUDE_VERSION, HEAD, single_pass=True,
                              pad_to_bytes=150_000, pad_seed=seed)


@pytest.mark.parametrize("side", [["RIGHT"], {"side": "RIGHT"}])
def test_an_anchor_side_of_the_wrong_type_is_refused(side):
    anchors = [{"path": "only-1.py", "side": side, "line_start": 1, "line_end": 2}]
    with pytest.raises(replay.ReplayError, match="defect key anchor"):
        replay.validate_defect_key(defect_key(anchors=anchors))


def test_ladder_verify_names_a_changed_runtime(tmp_path, monkeypatch, capsys):
    export, defect, _launches = ladder_setup(tmp_path, monkeypatch, [[], []])
    ladder(tmp_path, export, defect)
    runtime = tmp_path / "connected_review.py"
    runtime.write_bytes(replay.REVIEWER_RUNTIME.read_bytes() + b"\n# changed\n")
    monkeypatch.setattr(replay, "REVIEWER_RUNTIME", runtime)
    assert replay.main(["ladder-verify", "--output-dir", str(tmp_path / "ladder")]) == 1
    printed = json.loads(capsys.readouterr().out)
    assert [item.split(":")[0] for item in printed["differences"]] == ["runtime_sha256"]
    assert printed["runtime_basis"].startswith("recorded runtime_sha256")


def legacy_ladder(tmp_path, monkeypatch, revision):
    real_run = replay.cr._run
    export, defect, _launches = ladder_setup(tmp_path, monkeypatch, [[], []])
    ladder(tmp_path, export, defect)
    monkeypatch.setattr(replay.cr, "_run", real_run)
    path = tmp_path / "ladder" / "ladder.json"
    record = replay.read_object(path)
    del record["live_match"]["runtime_sha256"]
    record["revision"] = revision
    replay.write_object(path, record)
    return tmp_path / "ladder"


def test_ladder_verify_compares_a_legacy_ladders_runtime_through_its_revision(tmp_path, monkeypatch):
    revision = replay.tree_revision()
    output = legacy_ladder(tmp_path, monkeypatch, revision)
    verified = replay.ladder_verify(output)
    assert verified["differences"] == []
    assert verified["runtime_basis"] == (
        f"git blob of lib/connected_review.py at the ladder's revision {revision} against this tree's file"
    )
    runtime = tmp_path / "connected_review.py"
    runtime.write_bytes(replay.REVIEWER_RUNTIME.read_bytes() + b"\n# changed\n")
    monkeypatch.setattr(replay, "REVIEWER_RUNTIME", runtime)
    assert [item.split(":")[0] for item in replay.ladder_verify(output)["differences"]] == ["runtime_sha256"]


def test_ladder_verify_refuses_a_legacy_revision_it_cannot_read(tmp_path, monkeypatch):
    output = legacy_ladder(tmp_path, monkeypatch, "0" * 40)
    with pytest.raises(replay.ReplayError, match="cannot read lib/connected_review.py at the ladder's revision 0{40}"):
        replay.ladder_verify(output)


def test_results_are_replaced_whole_or_not_at_all(tmp_path, monkeypatch):
    path = tmp_path / "runs" / "natural-r1-a1.json"
    replay.write_object(path, {"first": 1})

    def refuse(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(replay.os, "replace", refuse)
    with pytest.raises(OSError, match="disk full"):
        replay.write_object(path, {"second": 2})
    assert replay.read_object(path) == {"first": 1}
    assert sorted(item.name for item in path.parent.iterdir()) == ["natural-r1-a1.json"]


def test_a_failed_attempt_keeps_the_usage_it_was_charged(tmp_path, monkeypatch):
    prepare_run(monkeypatch)
    charged = {"input_tokens": 7, "cache_creation_input_tokens": 70, "cache_read_input_tokens": 0, "output_tokens": 0}

    def fail(*_args, **_kwargs):
        raise replay.cr.ReviewError("Claude API key command failed: result=Prompt is too long", usage=charged)

    monkeypatch.setattr(replay.cr, "run_pass", fail)
    case = single_pass_replay(tmp_path, 1)["cases"][0]
    assert replay.classify(case) == "not-finished"
    assert case["finder_usage"] == {"coverage": charged}
    assert replay.usage_tokens(case) == {"input": 7, "cache_creation": 70, "cache_read": 0, "output": 0}


def density_row(label, size, writes):
    return {"label": label, "measured_bytes": size, "runs": [
        {"class": "finished", "tokens": {"cache_creation": writes}},
    ]}


def test_density_skips_a_marginal_between_equal_sizes():
    rows = [density_row("150000", 1_000, 500), density_row("150001", 1_000, 600), density_row("300000", 2_000, 900)]
    density = replay.padding_density(rows, [])
    assert density[1] == {"label": "150001", "cache_creation_per_byte": "0.6000"}
    assert density[2]["since"] == "150001" and density[2]["marginal_cache_creation_per_byte"] == "0.3000"


def test_summary_refuses_a_model_it_does_not_price(tmp_path, monkeypatch):
    output, matches = finished_ladder(tmp_path, monkeypatch)
    reference = tmp_path / "reference.json"
    write(reference, {"cases": [{"status": "completed"}]})
    with pytest.raises(replay.ReplayError, match='reference #557 .* recorded model null, but this tree prices only'):
        replay.ladder_summary(output, matches, ROOT / "lib/rates.json", [("#557", reference)])
    record = replay.read_object(output / "ladder.json")
    record["live_match"]["model"] = "claude-other"
    replay.write_object(output / "ladder.json", record)
    with pytest.raises(replay.ReplayError, match='the ladder recorded model "claude-other"'):
        replay.ladder_summary(output, matches, ROOT / "lib/rates.json")


def test_one_judgment_alone_does_not_find_the_defect(tmp_path):
    path = tmp_path / "ladder-matches.json"
    write(path, {"matches": [{"run": "natural-r1-a1", "survivor_id": "coverage:1", "root_cause_same": True,
                              "wrong_result_same": False, "reason": "same cause, another outcome"}]})
    case = {"survivors": [survivor("coverage:1")]}
    assert replay.run_found("natural-r1-a1", case, defect_key()["anchors"], replay.read_matches(path)) is False
