"""Installer proof through a fake CLI.

Design: tools/holder_pane/README.md#install
Design: tools/holder_pane/README.md#a-holder-worktree-created-before-the-install
Design: tools/holder_pane/README.md#uninstall
"""
import json
from pathlib import Path
from subprocess import CompletedProcess

from tools.holder_pane import install as installer


class Claude:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, *, cwd=None, **_):
        if argv[0] == "git":
            return CompletedProcess(argv, int("ls-files" in argv))
        assert argv[-2:] == ["--scope", "local"]
        self.calls.append(argv[1:-2])
        path = Path(cwd) / installer.LOCAL
        settings = installer._read_settings(path)
        if argv[2:4] == ["marketplace", "add"]:
            settings.setdefault("extraKnownMarketplaces", {})[installer.MARKETPLACE] = {"source": argv[4]}
        elif argv[2:4] == ["marketplace", "remove"]:
            settings.get("extraKnownMarketplaces", {}).pop(installer.MARKETPLACE, None)
        elif argv[2] == "install":
            settings.setdefault("enabledPlugins", {})[argv[3]] = True
        elif argv[2] == "uninstall":
            settings.get("enabledPlugins", {}).pop(argv[3], None)
        installer._write_settings(path, settings)
        return CompletedProcess(argv, 0)


def test_two_plugins_install_copy_and_restore_preserving_the_first_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    root = tmp_path / "repo"
    local = root / installer.LOCAL
    local.parent.mkdir(parents=True)
    before = b'{\n  "permissions": { "allow": [] }\n}'
    local.write_bytes(before)
    cli, exe = Claude(), Path("claude")
    installer.install(root, exe, cli)
    old, new = installer.PLUGIN_REFS
    assert cli.calls == [["plugin", "marketplace", "add", str(installer.MARKETPLACE_DIR)],
                         ["plugin", "install", old], ["plugin", "install", new]]
    assert installer._read_settings(local)["enabledPlugins"] == {old: True, new: True}
    snapshot = installer._install_record_path().read_bytes()
    settings = installer._read_settings(local)
    del settings["enabledPlugins"][new]
    installer._write_settings(local, settings)
    installer.install(root, exe, cli)
    assert installer._install_record_path().read_bytes() == snapshot
    assert installer._read_settings(local)["enabledPlugins"] == {old: True, new: True}
    checkout = tmp_path / "worktree"
    installer.install_worktree(checkout, root, cli)
    copied = installer._read_settings(checkout / installer.LOCAL)
    assert copied["enabledPlugins"] == {old: True, new: True}
    assert copied["env"][installer.OPT_IN] == "1"
    installer.uninstall(root, exe, cli)
    assert ["plugin", "uninstall", old] in cli.calls
    assert ["plugin", "uninstall", new] in cli.calls
    assert local.read_bytes() == before


def test_another_enabled_plugin_keeps_the_opt_in_and_either_pane_keeps_the_marketplace(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    cli, exe = Claude(), Path("claude")
    first, second, third = (tmp_path / name for name in ("first", "second", "third"))
    for checkout in (first, second, third):
        installer.install(checkout, exe, cli)
    for checkout, ref in zip((second, third), installer.PLUGIN_REFS):
        local = checkout / installer.LOCAL
        settings = installer._read_settings(local)
        settings["enabledPlugins"] = {ref: True}
        installer._write_settings(local, settings)
    path = first / installer.LOCAL
    settings = installer._read_settings(path)
    settings["enabledPlugins"]["unrelated@market"] = True
    installer._write_settings(path, settings)
    installer.uninstall(first, exe, cli)
    assert installer._read_settings(path) == {"enabledPlugins": {"unrelated@market": True},
                                             "env": {installer.OPT_IN: "1"}}
    remove = ["plugin", "marketplace", "remove", installer.MARKETPLACE]
    assert remove not in cli.calls
    installer.uninstall(second, exe, cli)
    assert remove not in cli.calls
    installer.uninstall(third, exe, cli)
    assert cli.calls.count(remove) == 1
    assert not (third / installer.LOCAL).exists()


def test_uninstall_explains_an_opt_in_retained_for_a_preinstalled_plugin(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    repo = tmp_path / "repo"
    local = repo / installer.LOCAL
    installer._write_settings(local, {"enabledPlugins": {"other@market": True}})
    cli, exe = Claude(), Path("claude")
    installer.install(repo, exe, cli)
    messages = installer.uninstall(repo, exe, cli)
    assert installer._read_settings(local) == {"enabledPlugins": {"other@market": True},
                                              "env": {installer.OPT_IN: "1"}}
    assert any("kept the function-hooks opt-in" in message for message in messages)
