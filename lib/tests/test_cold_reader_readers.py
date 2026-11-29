"""A first reading has two readers from one ordered list, a reread has one, and every reader is told what each kind means.

Design: lib/DESIGN.md#the-cold-reader
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cold_reader  # noqa: E402
from test_cold_reader import repository, build  # noqa: E402,F401

LIB = Path(__file__).resolve().parents[1]
STANDARD = LIB.parent / "skills" / "authoring" / "references" / "code-reasons.md"
FROZEN = LIB / "tests" / "fixtures" / "cold_reader_prompts_v1_v2.json"
# The seven meanings as the affirmed brief states them, so a line that drifts from them fails here.
AFFIRMED_MEANINGS = {
    "cannot-tell": "nothing in the reader's root says what a changed section as a whole is for or why it is that "
                   "way, or a design document says the code does what it no longer does",
    "missing-reason": "a line where a newcomer would ask why, and the code can't answer by itself, has no one-line "
                      "reason; or code a design document covers, or code the change adds, doesn't open with a "
                      "pointer to its section",
    "what-comment": "a comment says what the code does, answers what no newcomer would ask, stands where a name or a "
                    "structure could answer instead, repeats the pointer its file opens with, or needs more than one "
                    "line",
    "changeable-number": "a reason states a number that can change",
    "history": "a reason, a heading or a design document carries history, such as an issue, a pull request, a date, "
               "where something came from or how it used to work; or code points at a decision record or an issue "
               "rather than at its section",
    "dead-end-pointer": "a pointer's path or anchor names no section, or the section it names doesn't cover the code "
                        "that points to it",
    "in-force-missing": "the section a pointer names doesn't link a decision in force behind the code, such as one "
                        "the change adds or supersedes",
}


def kind_lines(prompt: str) -> dict[str, str]:
    found = {}
    for line in prompt.splitlines():
        for kind in cold_reader.FLAG_KINDS:
            if line.startswith(f"- `{kind}`: "):
                assert kind not in found, f"two lines for {kind}"
                found[kind] = line[len(f"- `{kind}`: "):].removesuffix(".")
    return found


def sealed(mode: str) -> dict:
    flags = [{"id": "F1", "reading": "d" * 64, "position": 0, "path": "a.py", "lines": "2",
              "kind": "what-comment", "text": "the line restates the code"}]
    return {"schema_version": cold_reader.SCHEMA_VERSION, "mode": mode, "coverage": {}, "whole": mode != "fix-check",
            "earlier_flags": [] if mode == "first" else flags}


@pytest.mark.parametrize("mode", cold_reader.MODES)
def test_every_mode_tells_its_reader_what_each_of_the_seven_kinds_stands_for(mode):
    assert cold_reader.FLAG_KINDS == ("cannot-tell", "missing-reason", "what-comment", "changeable-number",
                                      "history", "dead-end-pointer", "in-force-missing")
    prompt = cold_reader.compose_prompt(sealed(mode), "STANDARD", "diff", "excerpts").decode("utf-8")
    assert kind_lines(prompt) == AFFIRMED_MEANINGS
    assert cold_reader.KIND_MEANINGS == AFFIRMED_MEANINGS


def test_the_standard_the_reader_is_given_is_the_one_the_first_instalment_left():
    base = subprocess.run(["git", "-C", str(LIB.parent), "cat-file", "-e", "01011b2"], capture_output=True,
                          stdin=subprocess.DEVNULL)
    if base.returncode != 0:
        pytest.skip("this checkout does not hold the commit the standard is compared with")
    before = subprocess.run(["git", "-C", str(LIB.parent), "show", "01011b2:skills/authoring/references/code-reasons.md"],
                            capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
    assert STANDARD.read_bytes().replace(b"\r\n", b"\n") == before.replace(b"\r\n", b"\n")


def test_readings_recorded_before_this_version_recompose_to_the_prompts_they_were_launched_with():
    frozen = json.loads(FROZEN.read_text("utf-8"))
    standard = STANDARD.read_text("utf-8")
    # The prompts were composed with the standard as it stood, so a changed standard would explain a difference.
    assert hashlib.sha256(standard.encode("utf-8")).hexdigest() == frozen["standard_sha256"]
    names = set()
    for case in frozen["cases"]:
        names.add((case["metadata"]["schema_version"], cold_reader.mode_of(case["metadata"])))
        composed = cold_reader.compose_prompt(case["metadata"], standard, case["diff"], case["excerpts"])
        assert composed.decode("utf-8") == case["prompt"], case["name"]
        assert not kind_lines(case["prompt"])
    assert names == {(1, "first"), (2, "first"), (2, "fix-check"), (2, "why-check")}


def test_a_record_seals_its_reader_round_and_seat(repository):
    reader = {"vendor": "claude", "model": "claude-opus-5-5", "effort": "xhigh", "source": "shipped list",
              "place": 1, "passed_over": []}
    record = cold_reader.load_metadata(cold_reader.build_tree(
        source=repository.root, output=repository.readings / "seat-1", work="o/r#1", producer_version="0.228.0",
        base_tip=repository.base, head=repository.head, covered=None, branch="feature/fixture-branch",
        numbers=[], records_home=repository.home, reader=reader, round_id="r" * 32, seat=2))
    assert (record["schema_version"], record["reader"], record["round"], record["seat"]) == (3, reader, "r" * 32, 2)
    alone = cold_reader.load_metadata(build(repository, name="alone"))
    assert alone["round"] != record["round"] and alone["seat"] == 1
