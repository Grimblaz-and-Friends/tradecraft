#!/usr/bin/env python3
"""Install or uninstall the lab-only holder and builder panes at local scope.

Design: tools/holder_pane/README.md#install
Design: tools/holder_pane/README.md#a-holder-worktree-created-before-the-install
Design: tools/holder_pane/README.md#uninstall

Lab tooling (#888). Every Claude Code CLI call this makes carries
`--scope local`, so nothing reaches user settings and no builder or seat
launched with `--setting-sources user` loads the mod. The hooks-module opt-in
goes in the same checkout's `.claude/settings.local.json`, which must be
untracked and ignored there: a checkout that tracks it (Windgust, until it
stops) is refused before any command runs.

    python tools/holder_pane/install.py install --checkout <main checkout>
    python tools/holder_pane/install.py uninstall --checkout <main checkout>
    python tools/holder_pane/install.py install --worktree <existing holder worktree>

The --worktree copy is only for a session started outside the desktop app; in
the app, restart the session instead, because the app reads every session's
local-scope plugins from the main checkout (#915).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
MARKETPLACE_DIR = HERE / "marketplace"
MARKETPLACE = "tradecraft-holder-pane"
PLUGIN = "holder-pane"
PLUGIN_REF = f"{PLUGIN}@{MARKETPLACE}"
PLUGIN_REFS = (PLUGIN_REF, f"builder-view@{MARKETPLACE}")
OPT_IN = "CLAUDE_CODE_ENABLE_FUNCTION_HOOKS"
LOCAL = Path(".claude") / "settings.local.json"
VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")

Runner = Callable[..., Any]


class Refused(Exception):
    """The checkout cannot take a local-scope install without touching history."""


def newest_desktop_claude(environ: dict[str, str] | None = None) -> Path | None:
    """The newest desktop-app Claude Code: the runtime holder sessions load in.

    The app moved its files on some machines and not others, so its current place and its
    old one are both searched.
    """
    environ = environ if environ is not None else dict(os.environ)
    bases = []
    local = environ.get("LOCALAPPDATA")
    if local:
        try:
            bases.extend(entry / "claude-code" for entry in (Path(local) / "Claude-Data").iterdir())
        except OSError:
            pass
    appdata = environ.get("APPDATA")
    if appdata:
        bases.append(Path(appdata) / "Claude" / "claude-code")
    found = []
    for base in bases:
        try:
            for version in base.iterdir():
                if not VERSION.match(version.name):
                    continue
                for build in version.iterdir():
                    exe = build / "claude.exe"
                    if exe.is_file():
                        found.append((tuple(int(part) for part in version.name.split(".")),
                                      exe))
        except OSError:
            continue
    return max(found)[1] if found else None


def _git(runner: Runner, checkout: Path, *args: str) -> int:
    completed = runner(["git", "-C", str(checkout), *args], stdin=subprocess.DEVNULL,
                       capture_output=True)
    return int(completed.returncode)


def check_local_file(checkout: Path, runner: Runner = subprocess.run) -> None:
    """Refuse unless `.claude/settings.local.json` is untracked and ignored there."""
    relative = LOCAL.as_posix()
    if _git(runner, checkout, "ls-files", "--error-unmatch", "--", relative) == 0:
        raise Refused(f"{checkout}: {relative} is tracked; installing would put a lab-only "
                      f"setting into its history (row 8). Stop tracking it first.")
    if _git(runner, checkout, "check-ignore", "-q", "--", relative) != 0:
        raise Refused(f"{checkout}: {relative} is not ignored; add it to .gitignore first.")


def _read_settings(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_bytes().decode("utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise Refused(f"{path} does not hold a JSON object")
    return value


def _write_settings(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, indent=2) + "\n").encode("utf-8"))


def _install_record_path() -> Path:
    return Path.home() / ".tradecraft" / "status" / ".pane" / "installs.json"


def _install_records() -> dict[str, Any]:
    try:
        value = json.loads(_install_record_path().read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _remember(checkout: Path, added_opt_in: bool, local_before: bytes | None) -> None:
    """Record the first install: whether it added the opt-in, and the local file it found."""
    records = _install_records()
    records[str(checkout)] = {
        "added_opt_in": added_opt_in,
        "local_before": None if local_before is None
        else base64.b64encode(local_before).decode("ascii"),
    }
    path = _install_record_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(records, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def _forget(checkout: Path) -> None:
    """Drop the checkout's install record, once uninstall has restored from it."""
    records = _install_records()
    records.pop(str(checkout), None)
    path = _install_record_path()
    if path.exists():
        path.write_bytes((json.dumps(records, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def _still_installed(checkout: Path) -> list[str]:
    """Every other recorded checkout whose own local file still enables the pane, or can't be read.

    The local file is read as well as the record, so a checkout uninstalled by
    hand or deleted can't keep the shared registration forever. A file that can't
    be read (locked, partly written) counts as still enabling it: removing a
    registration another checkout may still use is the harm this guards.
    """
    found = []
    here = os.path.normcase(str(checkout))
    for name in _install_records():
        other = Path(name)
        if os.path.normcase(name) == here or not other.is_dir():
            continue
        try:
            settings = _read_settings(other / LOCAL)
        except (Refused, OSError, ValueError):
            found.append(f"{other} (its local file can't be read)")
            continue
        plugins = settings.get("enabledPlugins")
        if isinstance(plugins, dict) and any(plugins.get(ref) is True for ref in PLUGIN_REFS):
            found.append(str(other))
    return found


def set_opt_in(path: Path) -> bool:
    """Set the opt-in; answer whether it was absent before (so this installer added it)."""
    settings = _read_settings(path)
    env = settings.get("env")
    env = dict(env) if isinstance(env, dict) else {}
    added = OPT_IN not in env
    env[OPT_IN] = "1"
    settings["env"] = env
    _write_settings(path, settings)
    return added


def restore_local(path: Path, record: dict[str, Any] | None) -> tuple[str | None, bool]:
    """Remove the pane settings and restore the snapshot where the remaining settings match.

    Answers a note for the owner, if any, and whether the install record may go: it stays
    whenever the file was left as it is, so the snapshot is never lost.
    """
    record = record or {}
    # Three states: bytes (the file as it was), None (it was absent), and False for a record
    # kept before snapshots were, which can only have its keys removed.
    snapshot = record.get("local_before", False)
    try:
        before_bytes = base64.b64decode(snapshot, validate=True) if isinstance(
            snapshot, str) else None
        before = json.loads(before_bytes.decode("utf-8")) if before_bytes is not None else {}
    except ValueError:  # bad base64, bad UTF-8 and bad JSON alike
        before_bytes, before = None, None
    if snapshot is not False and not isinstance(before, dict):
        return (f"{path}: left as it is, because the copy taken at the install can't be read "
                f"as a JSON object; the install record is kept"), False
    if not path.exists():
        return None, True
    try:
        settings = _read_settings(path)
    except (Refused, ValueError):
        return (f"{path}: left as it is, because it isn't a JSON object now; remove the pane's "
                f"keys from it by hand; the install record is kept"), False
    removals = [("enabledPlugins", ref) for ref in PLUGIN_REFS]
    removals.append(("extraKnownMarketplaces", MARKETPLACE))
    plugins = settings.get("enabledPlugins")
    other_enabled = isinstance(plugins, dict) and any(
        enabled is True for name, enabled in plugins.items() if name not in PLUGIN_REFS)
    added_opt_in = record.get("added_opt_in") is True
    # Another enabled plugin can rely on the checkout-wide hook setting.
    if added_opt_in and not other_enabled:
        removals.append(("env", OPT_IN))
    elif not added_opt_in:
        held_before = before.get("env") if isinstance(before, dict) else None
        if isinstance(held_before, dict) and OPT_IN in held_before and isinstance(
                settings.get("env"), dict):
            # The file's own opt-in value goes back, so a byte-for-byte restore stays possible.
            settings["env"][OPT_IN] = held_before[OPT_IN]
    for container, key in removals:
        held = settings.get(container)
        if isinstance(held, dict):
            held.pop(key, None)
            kept_empty = snapshot is not False and isinstance(before, dict) and container in before
            if not held and not kept_empty:
                settings.pop(container, None)
    if snapshot is not False and settings == before:
        if before_bytes is None:
            path.unlink()
        else:
            path.write_bytes(before_bytes)
        return None, True
    _write_settings(path, settings)
    env = settings.get("env")
    if added_opt_in and other_enabled and isinstance(env, dict) and OPT_IN in env:
        return f"{path}: kept the function-hooks opt-in for another enabled local plugin", True
    if snapshot is False:
        return None, True
    return (f"{path}: not restored byte for byte, because it changed after the install; "
            f"the pane's keys were removed and every other change kept"), True


def _claude(runner: Runner, claude: Path, checkout: Path, *args: str) -> None:
    argv = [str(claude), *args]
    completed = runner(argv, cwd=str(checkout), stdin=subprocess.DEVNULL, capture_output=True)
    if completed.returncode != 0:
        detail = completed.stderr
        if isinstance(detail, bytes):
            detail = detail.decode("utf-8", errors="replace")
        raise RuntimeError(f"{' '.join(args)} exited {completed.returncode}: {detail}".strip())


def install(checkout: Path, claude: Path, runner: Runner = subprocess.run,
            marketplace: Path = MARKETPLACE_DIR) -> None:
    check_local_file(checkout, runner)
    try:
        local_before: bytes | None = (checkout / LOCAL).read_bytes()
    except FileNotFoundError:
        local_before = None
    # The record, with its snapshot, is written before anything changes the local file, so a
    # failure later never leaves a changed file without its snapshot. A reinstall keeps the
    # first install's record: the opt-in and file it found then are not its own.
    if str(checkout) not in _install_records():
        env = _read_settings(checkout / LOCAL).get("env")
        _remember(checkout, not (isinstance(env, dict) and OPT_IN in env), local_before)
    _claude(runner, claude, checkout, "plugin", "marketplace", "add", str(marketplace),
            "--scope", "local")
    for ref in PLUGIN_REFS:
        _claude(runner, claude, checkout, "plugin", "install", ref, "--scope", "local")
    set_opt_in(checkout / LOCAL)


def uninstall(checkout: Path, claude: Path, runner: Runner = subprocess.run) -> list[str]:
    """Uninstall here; keep the shared marketplace while another checkout has the pane."""
    messages = []
    for ref in PLUGIN_REFS:
        try:
            _claude(runner, claude, checkout, "plugin", "uninstall", ref, "--scope", "local")
        except RuntimeError as error:
            # A retried uninstall finds the plugin already gone and still owes the restore.
            if not re.search(r"not (?:currently )?installed", str(error), re.IGNORECASE):
                raise
            messages.append(f"{ref} was already uninstalled here")
    others = _still_installed(checkout)
    if others:
        messages.append(f"kept the shared marketplace {MARKETPLACE}: still installed in "
                        + ", ".join(others))
    else:
        try:
            _claude(runner, claude, checkout, "plugin", "marketplace", "remove", MARKETPLACE,
                    "--scope", "local")
        except RuntimeError as error:
            # A retried uninstall finds the marketplace already gone and still owes the restore.
            if not re.search(r"not (?:currently )?(?:installed|found)|(?:does not|doesn't) exist",
                             str(error), re.IGNORECASE):
                raise
        messages.append(f"removed the shared marketplace {MARKETPLACE}: no other checkout has it")
    # Other function hooks in the checkout may rely on an opt-in that predates this install.
    note, done = restore_local(checkout / LOCAL, _install_records().get(str(checkout)))
    if done:
        _forget(checkout)
    if note:
        messages.append(note)
    return messages


def install_worktree(worktree: Path, main_checkout: Path, runner: Runner = subprocess.run) -> None:
    """Copy the main checkout's install keys into an existing worktree's local file."""
    check_local_file(worktree, runner)
    source = _read_settings(main_checkout / LOCAL)
    plugins = source.get("enabledPlugins")
    marketplaces = source.get("extraKnownMarketplaces")
    # Copying a partial install would leave the worktree without one of the panes.
    if not (isinstance(plugins, dict) and all(plugins.get(ref) is True for ref in PLUGIN_REFS)
            and isinstance(marketplaces, dict) and MARKETPLACE in marketplaces):
        raise Refused(f"{main_checkout}: both pane plugins must be enabled in "
                      f"{LOCAL.as_posix()}; install the main checkout first.")
    target_path = worktree / LOCAL
    target = _read_settings(target_path)
    entries = [("extraKnownMarketplaces", MARKETPLACE, marketplaces[MARKETPLACE])]
    entries.extend(("enabledPlugins", ref, True) for ref in PLUGIN_REFS)
    for key, name, entry in entries:
        merged = dict(target.get(key) or {})
        merged[name] = entry
        target[key] = merged
    env = dict(target.get("env") or {})
    env[OPT_IN] = "1"
    target["env"] = env
    _write_settings(target_path, target)


def _main_checkout(worktree: Path, runner: Runner) -> Path:
    completed = runner(["git", "-C", str(worktree), "rev-parse", "--path-format=absolute",
                        "--git-common-dir"], stdin=subprocess.DEVNULL, capture_output=True)
    text = completed.stdout.decode("utf-8") if isinstance(completed.stdout, bytes) else str(
        completed.stdout)
    if completed.returncode != 0 or not text.strip():
        raise Refused(f"{worktree}: not a git worktree")
    return Path(text.strip()).parent


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", newline="")
    parser = argparse.ArgumentParser(
        description="Install or uninstall the lab-only holder and builder panes at local scope.")
    parser.add_argument("action", choices=("install", "uninstall"))
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--checkout", type=Path, help="a lab repository's main checkout")
    where.add_argument("--worktree", type=Path,
                       help="an existing holder worktree (install only): copy the keys, "
                            "only for a session started outside the desktop app; in the "
                            "app, restart the session instead")
    parser.add_argument("--claude", type=Path,
                        help="the Claude Code executable (default: the newest desktop one)")
    args = parser.parse_args(argv)
    try:
        if args.worktree is not None:
            if args.action != "install":
                parser.error("--worktree is for install only")
            worktree = args.worktree.resolve()
            install_worktree(worktree, _main_checkout(worktree, subprocess.run))
            print(f"installed in {worktree}; restart that session")
            return 0
        claude = args.claude or newest_desktop_claude()
        if claude is None:
            print("no desktop Claude Code found; pass --claude", file=sys.stderr)
            return 2
        checkout = args.checkout.resolve()
        if args.action == "install":
            install(checkout, claude)
        else:
            for message in uninstall(checkout, claude):
                print(message)
    except (Refused, RuntimeError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    print(f"{args.action}ed {', '.join(PLUGIN_REFS)} at local scope in {checkout}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
