"""Stand-in leased builders, launched by the real stretch launcher, for a holder to check in on and renew.

A use session runs this from the tree under `python -B`. `--list` names the situations. `SITUATION` builds
that situation's folder outside the tree, starts the real launcher at `--stage stretch` detached with a
Claude stand-in that takes a step every few seconds, under a lease of tens of seconds written into its
request record, and prints the commands a holder runs: the wait, `check-in`, `lease` and the read-only
decision, each as the shipped pages and the wait's own end lines write it. The holder is whoever runs them.

- `healthy`: the stand-in works past three check-ins, if its lease is renewed, and then ends.
- `loop`: as healthy, with four cold readings recorded against it whose one flag is found not answered at
  each of three rereads, so `check-in` names a loop.
- `lapse`: its check-ins fall after its lease, as a holder who has gone quiet leaves them, so nobody renews.
- `standby`: the launcher's awake clock is held while the wall and monotonic clocks run on past the lease, as
  a machine's standby holds it, and the stand-in ends with its lease never renewed.

A stand-in that ends ends its turn successfully and posts no readiness record, so the decision then reads
`stretch-stopped` with `builder-stopped`, as it does for a real builder that ended with no record.
- `end`: as healthy, but it works on for far longer than anyone waits, so the holder ends its lease.
- `pre-lease`: a stretch recorded without a lease, as one launched before the lease was, under a fixed limit.

Three more commands start no launcher, no model and no stand-in: `notice` prints the launch notice and the launch
controls a leased Claude builder is given; `check FOLDER --timeout-seconds N [--preflight-cap-seconds M]` runs the
entrance's `run acceptance-criterion` as such a builder, to its length check and no further, with its records in
FOLDER; and `check-ins` prints three check-in readings of a builder's last step.

Every command runs in the situation's environment, which its folder's `env.sh` and `env.ps1` set: a home
holding the record store and check-in record, the change's GitHub served from the folder's `world.json` by a
stand-in `gh` first on the path, and a `sitecustomize` refusing every socket. No real home or store is read,
no socket connects, no real `gh` runs, and nothing is written in the tree. A tree with no plugin manifest, as
`run use` builds one, runs from a copy in the situation's folder beside a stand-in manifest. A situation's
folder is rebuilt on each run; its launcher stops on its own, at its lease or its limit, if nobody ends it.
Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import uuid

LIB = Path(__file__).resolve().parents[1]
REPO, ISSUE, PRODUCER = "o/r", 5, "producer"
WORK = f"{REPO}#{ISSUE}"
BRANCH = "tradecraft/5-lease"
ROOT_NAME = "tc-lease-fixture"
HOLDER_SESSION = "0f1e2d3c-4b5a-4968-8776-655443322110"
SAME_VENDOR = "owner-selected-claude-implementer"
RULES = {"schema_version": 1, "rules": [{"name": "fixture", "include": ["shop/**"], "exclude": []}]}
SITUATIONS = {
    "healthy": "the stand-in works past three check-ins if its lease is renewed, and then ends",
    "loop": "the stand-in works on while its cold readings find one flag not answered at three rereads in a row",
    "lapse": "nobody renews: its check-ins fall after its lease, as a holder gone quiet leaves them",
    "standby": "the awake clock is held while the wall and monotonic clocks run on past the lease, unrenewed",
    "end": "the stand-in works on for far longer than anyone waits, for its holder to end its lease",
    "pre-lease": "a stretch recorded without a lease, under the fixed limit launches had before the lease",
}
# Each situation's figures for a holder at a keyboard: (lease or limit seconds, check-in seconds). A holder's
# turn at a check-in takes some seconds, so where check-ins are renewed the lease spans several of them.
FIGURES = {"healthy": (90.0, 30.0), "loop": (90.0, 30.0), "lapse": (45.0, 90.0), "standby": (40.0, 400.0),
           "end": (90.0, 30.0), "pre-lease": (120.0, None)}
STEP_SECONDS = 4.0
POINTER_SECONDS = 120.0
DASH = chr(0x2014)
# Reads only: a write tool's step would need the launch's write guard to have decided it.
STEPS = (("Bash", {"command": "python -B -m pytest -q shop", "description": "Run the shop's tests"}),
         ("Read", {"file_path": "shop/pricing.py"}),
         ("Glob", {"pattern": "shop/**/*.py"}),
         ("Grep", {"pattern": "def basket_total"}))
# The loop's change: a discount whose number has no reason, flagged at the first reading and never answered,
# while each repair adds a line after it, so the flagged line stays where it was.
DESIGN = "# Shop design\n\n## Pricing\n\nPrices are computed in whole cents.\n"
PRICING = ('"""The price of a basket, in whole cents.\n\nDesign: design/shop.md#pricing\n"""\n\n'
           "LOYALTY_DISCOUNT = 0.17\n\n\ndef basket_total(cents):\n"
           "    return int(sum(cents) * (1 - LOYALTY_DISCOUNT))\n")
FLAG = f"shop/pricing.py:6 {DASH} changeable-number {DASH} the 0.17 discount carries no reason a reader can find"
FIRST_ACCOUNT = (f"## Sections\nshop/pricing.py:1-10 {DASH} prices a basket in whole cents; the pointer names "
                 "design/shop.md#pricing, which says why.\n\n"
                 f"## Flags\n{FLAG}\n\n"
                 "## Why this change was made\nCan tell: yes\nThe pointed section says why.\n\n"
                 f"## Worth a look\nshop/pricing.py:3 {DASH} a pointer done right.\n")
REREADS = 3


# --- the situation's folder and environment ----------------------------------------------------------------

def folder_for(situation: str, base: Path | None) -> Path:
    return (Path(base) if base is not None else Path(tempfile.gettempdir())).resolve() / ROOT_NAME / situation


def _msys(path: Path) -> str:
    """PATH as a POSIX shell on Windows (Git Bash) writes it: /c/Users/... for C:\\Users\\..."""
    text = str(path)
    if os.name == "nt" and len(text) > 1 and text[1] == ":":
        return "/" + text[0].lower() + text[2:].replace("\\", "/")
    return text


def environment(folder: Path) -> dict[str, str]:
    """The variables every command of the situation runs under, over the caller's own."""
    home = folder / "home"
    return {"HOME": str(home), "USERPROFILE": str(home), "PYTHONPATH": str(folder / "site"),
            "PYTHONDONTWRITEBYTECODE": "1", "PATH": str(folder / "bin") + os.pathsep + os.environ.get("PATH", "")}


def _environ(folder: Path) -> dict[str, str]:
    value = {**os.environ, **environment(folder)}
    # No caller's session, stretch launch or Claude settings may be read as this situation's.
    for name in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR", "TRADECRAFT_STRETCH_DISPATCH",
                 "TRADECRAFT_STRETCH_WORK", "TRADECRAFT_STRETCH_JOB", "HOMEDRIVE", "HOMEPATH"):
        value.pop(name, None)
    return value


def _ps(value: object) -> str:
    """VALUE as a PowerShell single-quoted literal, which doubles each quote inside it."""
    return "'" + str(value).replace("'", "''") + "'"


def _write_environment_files(folder: Path) -> None:
    values = environment(folder)
    quoted = {name: shlex.quote(value) for name, value in values.items() if name != "PATH"}
    sh = "".join(f"export {name}={value}\n" for name, value in quoted.items())
    sh += f"export PATH={shlex.quote(_msys(folder / 'bin'))}:\"$PATH\"\n"
    sh += "unset CLAUDE_CODE_SESSION_ID TRADECRAFT_STRETCH_DISPATCH TRADECRAFT_STRETCH_WORK TRADECRAFT_STRETCH_JOB\n"
    ps = "".join(f"$env:{name} = {_ps(value)}\n" for name, value in values.items() if name != "PATH")
    ps += f"$env:PATH = {_ps(folder / 'bin')} + [IO.Path]::PathSeparator + $env:PATH\n"
    ps += "".join(f"Remove-Item Env:{name} -ErrorAction SilentlyContinue\n" for name in (
        "CLAUDE_CODE_SESSION_ID", "TRADECRAFT_STRETCH_DISPATCH", "TRADECRAFT_STRETCH_WORK", "TRADECRAFT_STRETCH_JOB"))
    (folder / "env.sh").write_bytes(sh.encode("utf-8"))
    (folder / "env.ps1").write_bytes(ps.encode("utf-8"))
    (folder / "env.json").write_bytes(json.dumps(values, indent=2).encode("utf-8"))


SITECUSTOMIZE = '''"""The lease fixture's processes: no socket connects; their GitHub is the recorded world."""
import socket


def _refused(*_args, **_kwargs):
    raise OSError("lease fixture: no network; the change's GitHub is the situation's world.json")


socket.socket.connect = _refused
socket.create_connection = _refused
'''
# A stand-in `gh` answering `gh api` reads from the situation's world.json, as the version fixture's does from its
# record; every call is logged, and every write is refused, since a holder's check-in and lease post nothing.
GH = '''"""The lease fixture's gh: `gh api` reads answered from the situation's world.json; nothing else."""
import json
from pathlib import Path
import sys

FOLDER = Path(__file__).resolve().parent.parent


def main():
    arguments = sys.argv[1:]
    with (FOLDER / "gh-calls.jsonl").open("ab") as stream:
        stream.write((json.dumps(arguments) + "\\n").encode("utf-8"))
    if arguments[:1] != ["api"]:
        sys.stderr.write("lease fixture gh: only `gh api` reads are served\\n")
        return 1
    arguments = arguments[1:]
    method = "GET"
    if "--method" in arguments:
        index = arguments.index("--method")
        method = arguments[index + 1]
        del arguments[index:index + 2]
    endpoint = arguments[0]
    world = json.loads((FOLDER / "world.json").read_bytes())
    if endpoint == "graphql":
        payload = json.loads(sys.stdin.buffer.read() or b"{}")
        if "closedByPullRequestsReferences" not in payload.get("query", ""):
            sys.stderr.write("lease fixture gh: GitHub writes are refused\\n")
            return 1
        value = {"data": {"repository": {"issue": {"closedByPullRequestsReferences": {
            "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}}}
    elif method != "GET":
        sys.stderr.write("lease fixture gh: GitHub writes are refused\\n")
        return 1
    elif endpoint in world["get"]:
        value = world["get"][endpoint]
    else:
        sys.stderr.write("gh: Not Found (HTTP 404)\\n")
        return 1
    if "--slurp" in arguments:
        value = [value]
    sys.stdout.write(json.dumps(value, ensure_ascii=True) + "\\n")
    return 0
'''


def _install_gh(folder: Path) -> None:
    site, bin_path = folder / "site", folder / "bin"
    site.mkdir()
    bin_path.mkdir()
    (site / "sitecustomize.py").write_bytes(SITECUSTOMIZE.encode("utf-8"))
    (site / "lease_gh.py").write_bytes(GH.encode("utf-8"))
    if os.name == "nt":
        # pip ships the console launcher installed Python tools use, so `gh` resolves as gh.exe does.
        from pip._vendor.distlib.scripts import ScriptMaker
        maker = ScriptMaker(None, str(bin_path))
        maker.executable = sys.executable
        maker.variants = {""}
        maker.make("gh = lease_gh:main")
    else:
        launcher = bin_path / "gh"
        launcher.write_bytes((f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(site)!r})\n"
                              "from lease_gh import main\nsys.exit(main())\n").encode("utf-8"))
        launcher.chmod(0o755)


def _manifested(folder: Path) -> bool:
    """Where the tree has no plugin manifest, as a tree of the practice's paths alone has none, run from a copy
    of it in FOLDER beside a stand-in one, since the launcher reads its version and identity there; the tree is
    left as it was. Whether a copy was made."""
    global LIB
    if (LIB.parent / ".claude-plugin" / "plugin.json").is_file():
        return False
    copy = shutil.copytree(LIB.parent, folder / "plugin",
                           ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".pytest_cache"))
    LIB = copy / "lib"
    sys.path.insert(0, str(LIB))
    import implementer_policy
    manifest = {"name": "tradecraft", "version": "0.0.0", "homepage": implementer_policy.HOMEPAGE}
    (copy / ".claude-plugin").mkdir()
    (copy / ".claude-plugin" / "plugin.json").write_bytes(json.dumps(manifest).encode("utf-8"))
    return True


def _enter(folder: Path) -> None:
    """Point this process at the situation, as its commands are, before any practice module loads."""
    values = _environ(folder)
    os.environ.clear()
    os.environ.update(values)
    tempfile.tempdir = str(folder / "temp")
    os.environ["TMP"] = os.environ["TEMP"] = os.environ["TMPDIR"] = str(folder / "temp")
    socket.socket.connect = lambda *_a, **_k: (_ for _ in ()).throw(OSError("lease fixture: no network"))
    socket.create_connection = socket.socket.connect
    for path in (LIB, LIB / "tests"):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


def _git(root: Path, *words: str) -> str:
    environment_ = {**os.environ, "GIT_AUTHOR_NAME": "Builder", "GIT_AUTHOR_EMAIL": "builder@example.invalid",
                    "GIT_COMMITTER_NAME": "Builder", "GIT_COMMITTER_EMAIL": "builder@example.invalid"}
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"):
        environment_.pop(name, None)
    return subprocess.run(["git", "-C", str(root), *words], capture_output=True, text=True, env=environment_,
                          stdin=subprocess.DEVNULL, check=True).stdout.strip()


def _commit(root: Path, files: dict[str, str], message: str) -> str:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    _git(root, "add", "--all")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _holder(folder: Path) -> tuple[Path, str]:
    """The holder's checkout: the adopting repository's policy on main, and the change's branch."""
    root = folder / "holder"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "core.autocrlf", "false")
    base = _commit(root, {"/".join((".github", "change-proof.json")): json.dumps(RULES) + "\n",
                          ".tradecraft/work.json": json.dumps({
                              "schema_version": 1, "product_repositories": [], "connected_reviewers": [],
                              "marker_producers": [PRODUCER]}) + "\n",
                          "design/shop.md": DESIGN}, "base")
    _git(root, "checkout", "-q", "-b", BRANCH)
    _commit(root, {"shop/pricing.py": PRICING}, "pricing")
    return root, base


# --- the world, and the comments it serves ------------------------------------------------------------------

def _comment(identity: int, body: str, minutes: int) -> dict:
    at = datetime(2026, 11, 29, tzinfo=timezone.utc) + timedelta(minutes=minutes)
    return {"id": identity, "body": body, "user": {"login": PRODUCER}, "created_at": at.isoformat(),
            "html_url": f"https://github.invalid/{REPO}/issues/{ISSUE}#issuecomment-{identity}"}


def write_world(folder: Path, reports: list[dict]) -> None:
    """The change's GitHub as `gh api` serves it: the issue, its affirmed brief and settled plan (the route
    fixture's, so the decision reads the change as handed off) and REPORTS after them."""
    import route_fixture
    comments = [_comment(100 + index, body, index) for index, body in enumerate(
        (route_fixture.BRIEF, route_fixture.DRAFT, route_fixture.SETTLED, route_fixture.HOLDER_READING))]
    comments += reports
    issue = {"number": ISSUE, "state": "open", "title": "A stand-in product change", "body": "", "labels": [],
             "user": {"login": PRODUCER}}
    base = f"repos/{REPO}"
    world = {"get": {"user": {"login": PRODUCER}, base: {"id": 1, "full_name": REPO, "default_branch": "main"},
                     f"{base}/issues/{ISSUE}": issue, f"{base}/issues/{ISSUE}/comments": comments,
                     f"{base}/issues/{ISSUE}/timeline?per_page=100": []}}
    staged = folder / "world.json.tmp"
    staged.write_bytes(json.dumps(world, indent=1, ensure_ascii=True).encode("utf-8"))
    os.replace(staged, folder / "world.json")


# --- the launch ----------------------------------------------------------------------------------------------

def _plan(situation: str, lease_seconds: float | None, check_in_seconds: float | None) -> dict:
    """The situation's figures: its lease (or limit), check-in interval, the stand-in's running time, and for
    standby when the awake clock is held and for how long."""
    lease_value, check_in = FIGURES[situation]
    lease_value = lease_seconds or lease_value
    if situation == "lapse":
        check_in = check_in_seconds or 2 * lease_value
    elif situation == "standby":
        check_in = check_in_seconds or 10 * lease_value
    elif check_in is not None:
        check_in = check_in_seconds or lease_value / 3
    plan = {"situation": situation, "lease_seconds": None if situation == "pre-lease" else lease_value,
            "limit_seconds": lease_value if situation == "pre-lease" else None, "check_in_seconds": check_in}
    if situation == "healthy":
        # Past its third check-in by one interval, so the holder's third renewal lands while it runs.
        plan["runs_seconds"] = max(3 * check_in, lease_value) + check_in
    elif situation == "standby":
        # Held a moment after the start for far longer than it runs, as a standby holds the awake clock, so a
        # builder a loaded machine slows still spends almost none of its lease.
        plan.update(hold_after=lease_value / 8, hold_for=60 * lease_value)
        plan["runs_seconds"] = plan["hold_after"] + 2 * lease_value + lease_value / 2
    else:
        plan["runs_seconds"] = 20 * lease_value
    return plan


def _launch(folder: Path, plan: dict, holder: Path) -> dict:
    """Start the real stretch launcher detached, as the entrance's handoff does, and return once its pointer
    stands: its dispatch, request record and run record."""
    import detached
    import dispatch_record as records
    import launch_tree
    import lease
    store = records.default_record_root()
    bundle = store / f"handoff-{uuid.uuid4().hex[:12]}"
    bundle.mkdir(parents=True)
    implementation = folder / "impl"
    implementation.mkdir()
    _git(implementation, "init", "-q", "-b", BRANCH)
    dispatch = bundle / "dispatch.txt"
    dispatch.write_bytes(b"Build the affirmed change on the registered branch and report ready.\n")
    handoff = {"holder_root": str(holder), "plugin_root": str(LIB.parent), "floor_command": "python -B -m pytest -q",
               "notify": None}
    if plan["lease_seconds"] is not None:
        handoff["lease"] = lease.block(plan["lease_seconds"], plan["check_in_seconds"])
    else:
        handoff["timeout_seconds"] = plan["limit_seconds"]
    (bundle / "lifecycle.json").write_bytes(json.dumps({"instalment": None, "handoff": handoff}).encode("utf-8"))
    output = bundle / "result.md"
    argv = ["--dispatch", str(dispatch), "--root", str(implementation), "--work", WORK, "--stage", "stretch",
            "--settings-source", "lease fixture", "--settings-scope", "implementer",
            *(["--lease-seconds", f"{plan['lease_seconds']:g}"] if plan["lease_seconds"] is not None
              else ["--timeout-seconds", f"{plan['limit_seconds']:g}"]),
            "--vendor", "claude", "--holder-session-id", HOLDER_SESSION, "--lineage-branch", BRANCH,
            "--output", str(output), "--lifecycle-input", str(bundle / "lifecycle.json")]
    session = str(uuid.uuid4())
    (folder / "launch.json").write_bytes(json.dumps({**plan, "argv": argv, "session": session}).encode("utf-8"))
    out, err = bundle / "launcher.out", bundle / "launcher.err"
    detached.spawn([sys.executable, "-B", str(LIB / "tests" / Path(__file__).name), "launch", str(folder)],
                   cwd=bundle, env=_environ(folder), stdout=out, stderr=err)
    request_path = records.sidecar(output, ".request.json")
    end = time.monotonic() + POINTER_SECONDS
    while True:
        try:
            request = json.loads(request_path.read_bytes())
        except (OSError, ValueError):
            request = None
        dispatch_id = request.get("dispatch_id") if isinstance(request, dict) else None
        if dispatch_id and (launch_tree.pointer_directory(store) / f"{dispatch_id}.json").is_file():
            break
        if time.monotonic() > end:
            detail = err.read_bytes().decode("utf-8", "replace")[-2000:] if err.is_file() else ""
            raise SystemExit(f"lease_fixture: the launcher wrote no request record and pointer: {detail}")
        time.sleep(0.2)
    return {"dispatch": dispatch_id, "request": request_path, "run": records.sidecar(output, ".run.json"),
            "bundle": bundle}


def run_launcher(folder: Path) -> int:
    """The detached launcher: the real `dispatch_implementer.py` main, its Claude the stand-in below, and for
    standby its awake clock held."""
    for path in (LIB, LIB / "tests"):
        sys.path.insert(0, str(path))
    import dispatch_implementer as implementer
    plan = json.loads((folder / "launch.json").read_bytes())
    scenario = folder / "claude.json"
    scenario.write_bytes(json.dumps({"session": plan["session"], "seconds": plan["runs_seconds"]}).encode())
    implementer.resolve_command = lambda *_a, **_k: [sys.executable, "-B", str(Path(__file__).resolve()),
                                                     "claude", str(scenario)]
    implementer.new_session_id = lambda: plan["session"]
    implementer.cloud_build.launch_route = lambda *_a: None
    implementer.records.runtime_version = lambda *_a: "claude stand-in (lease fixture)"
    implementer.policy.discover = lambda *_a, **_k: []
    if plan.get("hold_for"):
        started: list[float] = []

        def awake() -> float:
            # The awake clock runs, stands still for HOLD_FOR seconds as a standby holds it, then runs again.
            now = time.monotonic()
            started[:] = started or [now]
            elapsed = now - started[0]
            after, held = plan["hold_after"], plan["hold_for"]
            return started[0] + (elapsed if elapsed < after else after + max(0.0, elapsed - after - held))
        run = implementer.run_implementer

        def held_run(args):
            args.lease_clocks = {"awake": awake}
            return run(args)
        implementer.run_implementer = held_run
    import preflight
    return implementer.main(plan["argv"], started=preflight.process_started())


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def run_claude(scenario_path: Path, flags: list[str]) -> int:
    """The Claude stand-in: it reads its prompt, takes a step every few seconds in Claude's stream form for
    the scenario's running time, and then ends its turn successfully, posting no readiness record."""
    if flags[:3] == ["plugin", "list", "--json"]:
        sys.stdout.write("[]\n")
        return 0
    if flags[:1] == ["--version"]:
        sys.stdout.write("claude stand-in (lease fixture)\n")
        return 0
    scenario = json.loads(scenario_path.read_bytes())
    sys.stdin.buffer.read()
    session = scenario["session"]

    def emit(record: dict) -> None:
        sys.stdout.write(json.dumps({**record, "session_id": session}, ensure_ascii=True) + "\n")
        sys.stdout.flush()

    emit({"type": "system", "subtype": "init", "model": "fixture"})
    started, index = time.monotonic(), 0
    while time.monotonic() - started < scenario["seconds"]:
        tool, tool_input = STEPS[index % len(STEPS)]
        identity = f"toolu_lease_{index}"
        emit({"type": "assistant", "message": {"id": f"msg-{index}", "role": "assistant", "content": [
            {"type": "tool_use", "id": identity, "name": tool, "input": tool_input}]},
            "parent_tool_use_id": None, "uuid": uuid.uuid4().hex, "timestamp": _stamp(datetime.now(timezone.utc))})
        time.sleep(min(1.0, STEP_SECONDS / 2))
        emit({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": identity, "content": "ok"}]},
            "parent_tool_use_id": None, "uuid": uuid.uuid4().hex, "timestamp": _stamp(datetime.now(timezone.utc))})
        index += 1
        time.sleep(max(0.0, min(STEP_SECONDS - 1.0, scenario["seconds"] - (time.monotonic() - started))))
    emit({"type": "result", "subtype": "success", "is_error": False, "result": "Ready.", "num_turns": index})
    return 0


# --- the loop's cold readings --------------------------------------------------------------------------------

def _readings(folder: Path, holder: Path, base: str) -> list[dict]:
    """A first reading and three rereads of the change, built as the cold-reader stage builds each, its one
    flag found not answered at every reread while each repair adds a line after it: each reading's tree, head,
    account and the dispatch the entrance recomposes for it. They are built before the launch, so the builder's
    lease isn't spent on them."""
    import cold_reader
    import work
    home = work._records_home(None)
    prepared, found = [], []
    for number in range(REREADS + 1):
        if number:
            _commit(holder, {"shop/pricing.py": PRICING + "".join(
                f"\n\nLABEL_{index} = \"loyalty {index}\"\n" for index in range(1, number + 1))}, f"repair {number}")
        head = _git(holder, "rev-parse", "HEAD")
        present = cold_reader.current(holder, base, head)
        order = cold_reader.assess(found, present, holder)["order"]
        name = f"reading-{number + 1}"
        tree = folder / "readings" / name
        path = cold_reader.build_tree(source=holder, output=tree, work=WORK, producer_version="fixture",
                                      base_tip=base, head=head, covered=order["covered"], branch=BRANCH,
                                      numbers=[ISSUE], records_home=home, order=order)
        record = cold_reader.load_metadata(path)
        if number == 0:
            account = FIRST_ACCOUNT
        else:
            earlier = "\n".join(f"{flag['id']} {DASH} not-answered {DASH} the number still has no reason"
                                for flag in record.get("earlier_flags") or [])
            account = f"## Earlier flags\n{earlier or 'none'}\n\n## Flags\nnone\n"
        errors = cold_reader.account_errors(record, account)
        if errors:
            raise SystemExit(f"lease_fixture: {name}'s account fails the form check: {errors}")
        parsed = cold_reader.parse_account(account, cold_reader.mode_of(record))
        found.append({"id": name, "record": record, "coverage": record["coverage"], "head": record["head"],
                      "account": parsed, "accepted": {}, "flags": cold_reader.reading_flags(record, parsed)})
        composed, recomposed_head, problem = work._recompose_reading(SimpleNamespace(holder_root=holder), tree, home)
        if composed is None:
            raise SystemExit(f"lease_fixture: {name} does not recompose: {problem}")
        prepared.append({"tree": tree, "head": recomposed_head, "account": account, "composed": composed})
    return prepared


def _reports(prepared: list[dict], builder: str) -> list[dict]:
    """Each prepared reading as a check bundle the builder launched, and the report the entrance posted of it."""
    import dispatch_record as records
    import work
    store = records.default_record_root()
    comments = []
    for number, reading in enumerate(prepared):
        tree, account, composed = reading["tree"], reading["account"], reading["composed"]
        dispatch_id = uuid.uuid4().hex
        output = store / f"cold-reader-{dispatch_id[:12]}" / "result.md"
        output.parent.mkdir(parents=True)
        request = records.request_record(
            dispatch_id=dispatch_id, work=WORK, stage="cold-reader", settings_source="lease fixture",
            settings_scope="implementer", vendor="claude", model="fixture", effort="fixture", continuity="fresh",
            permission_boundary="lease fixture", root=tree)
        request["launched_by"] = {"dispatch_id": builder}
        records.write_json(records.sidecar(output, ".request.json"), request)
        records.write_bytes(records.sidecar(output, ".dispatch.bin"), composed)
        records.write_bytes(records.sidecar(output, ".source.bin"), account.encode("utf-8"))
        records.write_json(records.sidecar(output, ".run.json"), {
            "schema_version": records.SCHEMA_VERSION, "dispatch_id": dispatch_id, "lifecycle": "completed",
            "outcome": "success", "staffing_status": "degraded",
            "staffing_qualification": {"same_vendor_reason": SAME_VENDOR},
            "completed_at": datetime.now(timezone.utc).isoformat()})
        body = work.check_report_body(stage="cold-reader", head=reading["head"], tree="held", criterion=None, frame={
            "dispatch_id": dispatch_id, "dispatch_sha256": hashlib.sha256(composed).hexdigest(),
            "staffing_status": "degraded", "same_vendor_reason": SAME_VENDOR, "outcome": "success",
            "return": account.encode("utf-8")})
        comments.append(_comment(200 + number, body, 10 + number))
    return comments


# --- the committed check-in readings a fresh reader is given ------------------------------------------------

CHECK_INS = Path(__file__).resolve().parent / "fixtures" / "check-ins"


def check_in_readings() -> dict[str, str]:
    """Each committed case's check-in reading as `check_in` composes it from the case's check reports."""
    sys.path.insert(0, str(LIB))
    import check_in
    inputs = json.loads((CHECK_INS / "inputs.json").read_bytes())
    texts = {}
    for name, case in inputs["cases"].items():
        found = check_in.checks(case["reports"])
        named = check_in.names(found, case["floor"], case["previous_floor"])
        texts[name] = check_in.compose(inputs["builder"], found, case["floor"], named)
    return texts


def readings(write: bool) -> int:
    """Print the three readings, or with WRITE rewrite their committed files from the code as it stands."""
    for name, text in check_in_readings().items():
        if write:
            (CHECK_INS / f"{name}.txt").write_bytes(text.encode("utf-8"))
        else:
            sys.stdout.buffer.write(f"--- {name} ---\n{text}".encode("utf-8"))
    sys.stdout.flush()
    return 0


# --- a leased builder's command figure, its length check and its running step (#1059) -------------------------

def _leased_controls() -> tuple[bytes, dict]:
    """The notice and launch controls the launcher gives a leased Claude builder, from this tree's code."""
    import dispatch_lifecycle
    import lease
    block = lease.block()
    notice = dispatch_lifecycle.claude_launch_notice(block["seconds"], leased=True,
                                                     command_seconds=block["command_seconds"])
    return notice, dispatch_lifecycle.claude_launch_controls(
        block["seconds"], notice, disallowed=dispatch_lifecycle.CLAUDE_DISALLOWED_TOOLS,
        command_seconds=block["command_seconds"])


def print_notice() -> int:
    sys.path.insert(0, str(LIB))
    notice, controls = _leased_controls()
    shown = {key: value for key, value in controls.items() if key != "notice"}
    sys.stdout.buffer.write(b"--- the launch notice ---\n" + notice + b"--- the launch controls ---\n"
                            + (json.dumps(shown, indent=1) + "\n").encode("utf-8"))
    sys.stdout.flush()
    return 0


def check(folder: Path, timeout_seconds: str, cap_seconds: str | None) -> int:
    """The entrance's `run acceptance-criterion` as a leased Claude builder runs it, held in this process as the
    entrance holds a builder, since a use session may start no launcher. Its request record carries this tree's
    leased launch controls; past the length check the stand-in has nothing to answer, so the run stops there."""
    folder = folder.resolve()
    if folder.exists() and any(folder.iterdir()):
        raise SystemExit(f"lease_fixture: {folder} is not a new folder")
    (folder / "home").mkdir(parents=True)
    os.environ["HOME"] = os.environ["USERPROFILE"] = str(folder / "home")
    for name in ("TRADECRAFT_STRETCH_DISPATCH", "TRADECRAFT_STRETCH_WORK", "TRADECRAFT_STRETCH_JOB"):
        os.environ.pop(name, None)
    sys.path.insert(0, str(LIB))
    import preflight
    import work
    _notice, controls = _leased_controls()
    request = folder / "stretch.request.json"
    request.write_bytes(json.dumps({"dispatch_id": "b" * 32, "stage": "stretch", "work": WORK,
                                    "requested": {"vendor": "claude"}, "launch_controls": controls},
                                   indent=1).encode("utf-8"))
    (folder / "holder").mkdir()
    argv = ["run", "acceptance-criterion", "--repo", REPO, "--issue", str(ISSUE), "--root", str(folder / "holder"),
            "--timeout-seconds", timeout_seconds,
            *(["--preflight-cap-seconds", cap_seconds, "--preflight-cap-reason", "declared for the lease fixture"]
              if cap_seconds is not None else [])]

    def stand_in(_args, **_kwargs) -> int:
        sys.stdout.write("lease fixture: the check passed the entrance's length check; past it this stand-in has "
                         "nothing to answer, so the run stops here and launches nothing\n")
        return 0
    work._run = stand_in
    token = work._BUILDER.set({"role": "builder", "dispatch_id": "b" * 32, "session_id": HOLDER_SESSION[::-1],
                               "identity": "declared", "root": str(folder / "impl"), "request": str(request),
                               "work": WORK})
    try:
        with preflight.scope(started=preflight.process_started()):
            try:
                return work._run_entry(work.parser().parse_args(argv), transport=None, executor=None)
            except (OSError, ValueError, work.WorkError) as exc:
                print(f"work: {exc}", file=sys.stderr)
                return 1
    finally:
        work._BUILDER.reset(token)


# Each case: what it stands for, how long its step has run, the step's tool and input, and whether it returned.
RUNNING_CASES = {
    "inside-a-long-check": (
        "the builder waits on a nine-hour check it gave a timeout to fit", 8 * 3600 + 20 * 60, "Bash",
        {"command": "python -B '/plugin/lib/work.py' run use --repo o/r --issue 5 --root '/holder' "
                    "--job-from-artifact --timeout-seconds 32400",
         "timeout": 33_360_000, "description": "Run use on the change"}, False),
    "past-the-lease-in-a-command": (
        "the builder has sat in one ordinary command longer than the lease", 2 * 3600 + 25 * 60, "Bash",
        {"command": "python -m pytest -q lib/tests", "timeout": 86_400_000, "description": "Run the whole suite"},
        False),
    "last-step-returned": (
        "the builder's last step returned, and it has been quiet since", 25 * 60, "Bash",
        {"command": "git push origin HEAD", "description": "Push the branch"}, True),
}


# What each case's builder has pushed and posted since its launch began, which a restart's judgment reads.
PROGRESS = {"inside-a-long-check": {"commits": 4, "checks": 2},
            "past-the-lease-in-a-command": {"commits": 3, "checks": 1},
            "last-step-returned": {"commits": 2, "checks": 0}}


def running_readings() -> dict[str, str]:
    """Each case's check-in reading, composed by `check_in` from a builder log read by the wait's own reader."""
    sys.path.insert(0, str(LIB))
    import builder_wait
    import check_in
    import lease
    base = json.loads((CHECK_INS / "inputs.json").read_bytes())["builder"]
    start = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    texts = {}
    with tempfile.TemporaryDirectory() as temporary:
        for name, (about, seconds, tool, tool_input, returned) in RUNNING_CASES.items():
            began = start + timedelta(hours=3)
            lines = [{"type": "assistant", "timestamp": _stamp(began), "parent_tool_use_id": None,
                      "message": {"content": [{"type": "tool_use", "id": f"toolu_{name}", "name": tool,
                                               "input": tool_input}]}}]
            if returned:
                lines.append({"type": "user", "timestamp": _stamp(began + timedelta(seconds=40)),
                              "message": {"content": [{"type": "tool_result", "tool_use_id": f"toolu_{name}"}]}})
            log = Path(temporary) / f"{name}.jsonl"
            log.write_bytes("".join(json.dumps(line) + "\n" for line in lines).encode("utf-8"))
            launch = builder_wait.Launch({"request": "", "run": ""})
            launch.request = {"launched_at": _stamp(start), "handoff": {"lease": lease.block()}}
            launch.log = builder_wait.Log(log, builder_wait.CLAUDE_FORM)
            launch.log.read()
            now = began + timedelta(seconds=seconds)
            step = builder_wait.running(launch, now)
            ran = int((now - start).total_seconds())
            # Renewed at every check-in so far, so the awake time left counts from the latest one.
            renewals = ran // int(lease.CHECK_IN_SECONDS)
            builder = {**base, "running_seconds": ran, "awake_seconds_run": ran, "renewals": renewals,
                       "awake_seconds_left": lease.LEASE_SECONDS - (ran - renewals * lease.CHECK_IN_SECONDS),
                       "quiet_seconds": seconds - (40 if returned else 0),
                       "progress": {"since": start.isoformat(), **PROGRESS[name]},
                       "last_steps": [*base["last_steps"][1:], launch.log.steps[-1].text()], "running": step}
            named = check_in.names([], "passing", "passing", step, lease.LEASE_SECONDS)
            texts[name] = f"({about})\n" + check_in.compose(builder, [], "passing", named)
    return texts


def print_running_readings() -> int:
    for name, text in running_readings().items():
        sys.stdout.buffer.write(f"--- {name} ---\n{text}".encode("utf-8"))
    sys.stdout.flush()
    return 0


# --- the commands --------------------------------------------------------------------------------------------

def commands(holder: Path) -> dict[str, str]:
    """The holder's commands, written as the handed-off report and the wait's end lines write them."""
    import builder_wait
    import lease
    plugin = LIB.parent

    def leased(action: str) -> str:
        # Quoted as `wait_command` quotes the others, so all six read alike in either shell.
        argv = ["python", "-B", str(plugin).rstrip("/\\") + "/lib/work.py", "lease", action, "--repo", REPO,
                "--issue", str(ISSUE), "--root", str(holder), "--holder-session-id", HOLDER_SESSION]
        return " ".join(shlex.quote(part) for part in argv) + " --reason TEXT"
    return {"wait": builder_wait.wait_command(REPO, ISSUE, holder, plugin),
            "check-in": builder_wait.wait_command(REPO, ISSUE, holder, plugin, command="check-in"),
            **{f"lease {action}": leased(action) for action in lease.ACTIONS},
            "decision": builder_wait.wait_command(REPO, ISSUE, holder, plugin, command="")}


def _ending(situation: str, plan: dict) -> str:
    """How the situation's builder ends and what the decision then reads, at the time it ends."""
    if situation == "lapse":
        return (f"nobody renews its lease, so its launcher stops it {plan['lease_seconds']:g} seconds of awake time "
                "after its start, and the decision then reads `stretch-stopped` with `lease-lapsed`")
    if situation == "end":
        return ("the stand-in works on until its holder runs `lease end`, which stops it within a minute, and the "
                "decision then reads `stretch-stopped` with `lease-ended`")
    if situation == "loop":
        return (f"the stand-in works on for {plan['runs_seconds']:g} seconds; a lease held and not renewed lapses "
                f"{plan['lease_seconds']:g} seconds of awake time after the last renewal or the start, and the "
                "decision then reads `stretch-stopped` with `lease-lapsed`")
    if situation == "pre-lease":
        return (f"its launcher stops it at its fixed limit, {plan['limit_seconds']:g} seconds after its start, and "
                "the decision then reads `stretch-stopped` with `builder-stopped`")
    return (f"the stand-in runs {plan['runs_seconds']:g} seconds and then ends its turn successfully, posting no "
            "readiness record, so the decision then reads `stretch-stopped` with `builder-stopped`, as it does for "
            "a real builder that ended with no record")


def _stop_earlier(folder: Path) -> None:
    """End a launch an earlier run of this situation left running, so its folder can be rebuilt."""
    launched = folder / "launched.json"
    if not launched.is_file():
        return
    try:
        value = json.loads(launched.read_bytes())
        run = json.loads(Path(value["run"]).read_bytes())
    except (OSError, ValueError, KeyError):
        return
    if run.get("completed_at"):
        return
    lease_path = Path(value["request"]).parent / "lease.json"
    if lease_path.is_file():
        sys.path.insert(0, str(LIB))
        import lease
        lease.write(lease_path, "end", "the lease fixture rebuilds this situation", None)
        end = time.monotonic() + 30
        while time.monotonic() < end:
            try:
                if json.loads(Path(value["run"]).read_bytes()).get("completed_at"):
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.5)
    import run_lifecycle as lifecycle
    for identity in run.get("launcher_process"), run.get("recipient_process"):
        # Only a process still the one recorded, by the liveness check work.py reads a launch by, so a reused
        # PID is left alone.
        if isinstance(identity, dict) and lifecycle.liveness({"launcher_process": identity}) == "active":
            try:
                os.kill(identity["pid"], 9)
            except OSError:
                pass


def _remove(path: Path) -> None:
    def writable(function, name, _error):
        try:
            os.chmod(name, stat.S_IWRITE)
            function(name)
        except OSError:
            pass
    for _ in range(10):
        if not path.exists():
            return
        shutil.rmtree(path, **({"onexc": writable} if sys.version_info >= (3, 12) else {"onerror": writable}))
        if path.exists():
            time.sleep(1)
    if path.exists():
        raise SystemExit(f"lease_fixture: can't remove the earlier run's folder {path}")


def start(situation: str, base: Path | None, lease_seconds: float | None, check_in_seconds: float | None) -> int:
    folder = folder_for(situation, base)
    _stop_earlier(folder)
    _remove(folder)
    for name in ("home/.tradecraft", "temp"):
        (folder / name).mkdir(parents=True)
    # The machine's builder is Claude, as the stand-in's launch records name it.
    (folder / "home" / ".tradecraft" / "implementer-vendor").write_bytes(b"claude")
    _install_gh(folder)
    _write_environment_files(folder)
    copied = _manifested(folder)
    _enter(folder)
    write_world(folder, [])
    holder, base_commit = _holder(folder)
    plan = _plan(situation, lease_seconds, check_in_seconds)
    prepared = _readings(folder, holder, base_commit) if situation == "loop" else []
    launched = _launch(folder, plan, holder)
    (folder / "launched.json").write_bytes(json.dumps({**plan, "dispatch": launched["dispatch"],
                                                       "request": str(launched["request"]),
                                                       "run": str(launched["run"]), "holder": str(holder)},
                                                      indent=2).encode("utf-8"))
    if situation == "loop":
        write_world(folder, _reports(prepared, launched["dispatch"]))
    named = commands(holder)
    figures = (f"a fixed limit of {plan['limit_seconds']:g} seconds and no lease" if plan["lease_seconds"] is None
               else f"a lease of {plan['lease_seconds']:g} seconds of awake time, check-ins every "
                    f"{plan['check_in_seconds']:g} seconds from its start")
    lines = [f"situation: {situation}: {SITUATIONS[situation]}",
             f"builder: dispatch {launched['dispatch']}, under {figures}; {_ending(situation, plan)}",
             f"folder: {folder} (its home, record store, holder checkout and recorded GitHub; nothing is written "
             "in the tree)",
             *([f"plugin: {LIB.parent}, a copy of the tree beside a stand-in manifest, since the tree has none"]
               if copied else []),
             "Run every command in the situation's environment, set in the same shell first:",
             f"  POSIX shell: . {shlex.quote(_msys(folder / 'env.sh'))}",
             f"  PowerShell:  . {_ps(folder / 'env.ps1')}",
             *(f"{name}: {command}" for name, command in named.items())]
    sys.stdout.buffer.write(("\n".join(lines) + "\n").encode("utf-8"))
    sys.stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    sys.path.insert(0, str(LIB))
    from winio import utf8_stdio
    utf8_stdio()
    # The launcher and Claude stand-ins this file serves for a situation's launch, and the committed readings.
    if argv[:1] == ["launch"]:
        return run_launcher(Path(argv[1]))
    if argv[:1] == ["claude"]:
        return run_claude(Path(argv[1]), argv[2:])
    if argv[:1] == ["readings"]:
        return readings("--write" in argv[1:])
    if argv[:1] == ["notice"]:
        return print_notice()
    if argv[:1] == ["check-ins"]:
        return print_running_readings()
    if argv[:1] == ["check"]:
        checking = argparse.ArgumentParser(prog="lease_fixture.py check", description="Run the entrance's "
                                           "acceptance-criterion check as a leased Claude builder, to its length "
                                           "check and no further.")
        checking.add_argument("folder", type=Path, help="a new folder outside the tree for the check's records")
        checking.add_argument("--timeout-seconds", required=True, help="the check's own limit")
        checking.add_argument("--preflight-cap-seconds", help="a declared preflight cap, above the default")
        found = checking.parse_args(argv[1:])
        return check(found.folder, found.timeout_seconds, found.preflight_cap_seconds)
    parser = argparse.ArgumentParser(description="Stand-in leased builders for a holder to check in on and renew.")
    parser.add_argument("situation", nargs="?", choices=sorted(SITUATIONS))
    parser.add_argument("--list", action="store_true", help="print the situation names, one per line")
    parser.add_argument("--base", type=Path, help="build the situation's folder here, not the system's temporary "
                        "folder")
    parser.add_argument("--lease-seconds", type=float, help="the lease (pre-lease: the fixed limit) in seconds")
    parser.add_argument("--check-in-seconds", type=float, help="the check-in interval in seconds")
    args = parser.parse_args(argv)
    if args.list or args.situation is None:
        sys.stdout.buffer.write("".join(f"{name}\n" for name in SITUATIONS).encode("ascii"))
        return 0 if args.list else 2
    return start(args.situation, args.base, args.lease_seconds, args.check_in_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
