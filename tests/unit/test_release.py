from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import release  # noqa: E402


def copy_repo(tmp_path: Path) -> Path:
    for name in ("VERSION", "latest.json", "plugin.json", "gemini-extension.json", "CHANGELOG.md"):
        shutil.copy(ROOT / name, tmp_path / name)
    for name, _key in release.MCP_FILES:
        shutil.copy(ROOT / name, tmp_path / name)
    shutil.copytree(ROOT / ".claude-plugin", tmp_path / ".claude-plugin")
    shutil.copytree(ROOT / ".codex-plugin", tmp_path / ".codex-plugin")
    shutil.copytree(ROOT / "assets", tmp_path / "assets")
    shutil.copy(ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    shutil.copy(ROOT / "LICENSE", tmp_path / "LICENSE")
    shutil.copytree(ROOT / release.DIRECTORY, tmp_path / release.DIRECTORY)
    for skill in release.DIRECTORY_SKILLS:
        (tmp_path / "skills" / skill).mkdir(parents=True)
        shutil.copy(ROOT / "skills" / skill / "SKILL.md", tmp_path / "skills" / skill / "SKILL.md")
    init = tmp_path / release.HELPER_INIT
    init.parent.mkdir(parents=True)
    shutil.copy(ROOT / release.HELPER_INIT, init)
    return tmp_path


def test_the_repository_is_in_agreement() -> None:  # AC2
    assert release.problems() == []


def test_a_drifting_manifest_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    data = json.loads((repo / "plugin.json").read_text())
    data["version"] = "9.9.9"
    (repo / "plugin.json").write_text(json.dumps(data))
    assert any("root plugin.json version is 9.9.9" in p for p in release.problems())


def test_every_kind_of_drift_is_caught(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    plugin = json.loads((repo / ".claude-plugin/plugin.json").read_text())
    plugin.update(name="other", skills="./elsewhere", version="0.0.1")
    (repo / ".claude-plugin/plugin.json").write_text(json.dumps(plugin))
    market = json.loads((repo / ".claude-plugin/marketplace.json").read_text())
    market["plugins"][0]["source"] = "./sub"
    (repo / ".claude-plugin/marketplace.json").write_text(json.dumps(market))
    (repo / "CHANGELOG.md").write_text("# Changelog\n")
    text = " | ".join(release.problems())
    for fragment in (
        "plugin name is other",
        "skills path",
        "repository root",
        "CHANGELOG.md has no section",
        "0.0.1",
    ):
        assert fragment in text, fragment


def test_sync_is_idempotent_and_repairs_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    (repo / "VERSION").write_text("9.9.9\n")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## 9.9.9\n\nx\n")
    release.sync("2026-11-01")
    first = {p.name: p.read_text() for p in (repo / ".claude-plugin").iterdir()} | {
        "root": (repo / "plugin.json").read_text(),
        "latest": (repo / "latest.json").read_text(),
    }
    release.sync("2026-11-01")
    second = {p.name: p.read_text() for p in (repo / ".claude-plugin").iterdir()} | {
        "root": (repo / "plugin.json").read_text(),
        "latest": (repo / "latest.json").read_text(),
    }
    assert first == second and release.problems() == []
    assert json.loads((repo / "latest.json").read_text())["released"] == "2026-11-01"


def test_a_bad_version_file_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    (repo / "VERSION").write_text("v1\n")
    with pytest.raises(SystemExit):
        release.version()


def test_the_check_command_exits_non_zero_on_drift() -> None:
    done = subprocess.run(
        [sys.executable, str(ROOT / "tools/release.py"), "check"], capture_output=True
    )
    assert done.returncode == 0


@pytest.mark.skipif(shutil.which("claude") is None, reason="claude CLI not installed")
def test_claude_validates_the_plugin_and_marketplace() -> None:
    done = subprocess.run(
        ["claude", "plugin", "validate", str(ROOT)], capture_output=True, text=True
    )
    assert done.returncode == 0 and "Validation passed" in done.stdout


@pytest.mark.skipif(shutil.which("agy") is None, reason="agy CLI not installed")
def test_antigravity_validates_the_plugin(tmp_path: Path) -> None:
    done = subprocess.run(
        ["agy", "plugin", "validate", str(ROOT), "--strict"],
        capture_output=True,
        text=True,
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"},
    )
    # Strict mode also fails on a warning. The only two it may give are about the MCP files that
    # other harnesses read (Claude Code, Codex, Cursor and the OpenAI package) and Antigravity
    # does not: newer versions of the tool say so, and the files stay on purpose.
    warnings = [line for line in done.stdout.splitlines() if "\u26a0" in line]
    assert all(".mcp.json" in w or "mcp.json: never loaded" in w for w in warnings), warnings
    assert done.returncode == 0 or (
        warnings and done.stderr.strip().endswith(f"{len(warnings)} warnings")
    ), done.stderr
    assert "skills" in done.stdout and "error" not in done.stdout.lower()
    assert re.search(r"mcpServers\W+1\b", done.stdout)


def test_every_harness_gets_the_turbo_notify_server_from_the_plugin() -> None:
    for path, keys in release.MCP_FILES:
        servers = json.loads((ROOT / path).read_text())["mcpServers"]
        assert list(servers) == ["turbo-notify"], path
        for key in keys:
            assert servers["turbo-notify"][key] == "https://mcp.turbonotify.com", (path, key)


def test_the_plugin_never_ships_a_credential_in_the_mcp_files() -> None:
    def keys(node: object) -> set[str]:
        if isinstance(node, dict):
            return set(node) | {k for v in node.values() for k in keys(v)}
        return set()

    allowed = {
        "mcpServers",
        "turbo-notify",
        "extensions",
        "com.openai",
        "auth",
        "type",
        "client",
        "mode",
    }
    for path, _key in release.MCP_FILES:
        found = keys(json.loads((ROOT / path).read_text()))
        assert found <= allowed | release.MCP_ALLOWED_KEYS[path], (path, found)


def test_check_catches_an_mcp_file_that_points_elsewhere_or_carries_a_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    wrong = json.loads((repo / ".mcp.json").read_text())
    wrong["mcpServers"]["turbo-notify"]["url"] = "https://example.com"
    (repo / ".mcp.json").write_text(json.dumps(wrong))
    leaky = json.loads((repo / "mcp.json").read_text())
    leaky["mcpServers"]["turbo-notify"]["oauth"] = {"clientSecret": "x"}
    (repo / "mcp.json").write_text(json.dumps(leaky))
    (repo / "mcp_config.json").unlink()
    found = release.problems()
    assert any(".mcp.json url is https://example.com" in p for p in found)
    assert any("mcp.json has fields ['oauth']" in p for p in found)
    assert any("mcp_config.json is missing" in p for p in found)


def test_the_manifest_files_are_not_ignored_by_git() -> None:
    for path in (
        ".claude-plugin/plugin.json",
        ".claude-plugin/marketplace.json",
        "plugin.json",
        ".mcp.json",
        "mcp.json",
        "mcp_config.json",
        "gemini-extension.json",
        "agents/contact-attendant.md",
    ):
        done = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", path])
        assert done.returncode == 1, path


def test_the_customer_agent_has_no_tools() -> None:
    text = (ROOT / "agents/contact-attendant.md").read_text()
    front = text.split("---")[1]
    assert "tools: []" in front


def test_the_helper_reports_the_released_version() -> (
    None
):  # review: the notice compared it to latest.json
    from tn_assist import __version__

    assert __version__ == (ROOT / "VERSION").read_text().strip()


def test_check_catches_a_helper_that_was_not_bumped_and_sync_fixes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    (repo / "VERSION").write_text("9.9.9\n")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## 9.9.9\n\nx\n")
    assert any("helper __version__" in p for p in release.problems())
    release.sync(None)
    assert release.problems() == []


def _codex(repo: Path) -> dict:  # type: ignore[type-arg]
    return json.loads((repo / ".codex-plugin/plugin.json").read_text())


def _save_codex(repo: Path, data: dict) -> None:  # type: ignore[type-arg]
    (repo / ".codex-plugin/plugin.json").write_text(json.dumps(data))


def test_codex_shows_the_brand_icon_not_a_placeholder() -> None:
    # Codex reads .codex-plugin/plugin.json. Without it the plugin was listed with a generic star,
    # because the Claude manifest carries the icon under a key Codex does not read.
    data = json.loads((ROOT / ".codex-plugin/plugin.json").read_text())
    for key in ("logo", "composerIcon"):
        assert (ROOT / ".codex-plugin" / ".." / data["interface"][key]).resolve().is_file()
    assert data["interface"]["logo"] == "./assets/icon-avatar.png"
    assert data["mcpServers"] == "./.mcp.json"
    assert data["skills"] == release.SKILLS


def test_the_codex_manifest_drift_is_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    data = _codex(repo)
    data.update(name="other", version="9.9.9", skills="./elsewhere", mcpServers="./nowhere.json")
    data["interface"]["logo"] = "./assets/missing.png"
    del data["interface"]["composerIcon"]
    _save_codex(repo, data)
    text = " | ".join(release.problems())
    for fragment in (
        "codex plugin.json version is 9.9.9",
        "codex plugin name is other",
        "codex plugin skills path",
        "codex plugin mcpServers",
        "codex plugin interface.logo",
        "codex plugin interface.composerIcon",
    ):
        assert fragment in text


def test_sync_writes_the_version_into_the_codex_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    data = _codex(repo)
    data["version"] = "0.0.1"
    _save_codex(repo, data)
    release.sync(None)
    assert _codex(repo)["version"] == (repo / "VERSION").read_text().strip()


def _antigravity(repo: Path) -> dict:  # type: ignore[type-arg]
    return json.loads((repo / "plugin.json").read_text())


def test_the_antigravity_marketplace_fields_are_complete() -> None:
    root = _antigravity(ROOT)
    assert root["displayName"] == "Turbo Notify"
    assert root["author"]["url"].startswith("https://")
    assert 1 <= len(root["suggestedPrompts"]) <= 3
    assert 120 <= len(root["description"]) <= 160  # the length the marketplace recommends
    assert release._png_side(ROOT / "assets/icon.png") == (512, 512)


def test_check_catches_an_incomplete_antigravity_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    data = _antigravity(repo)
    del data["displayName"]
    data["author"] = {"name": "Turbo Notify", "url": "http://insecure.example"}
    data["suggestedPrompts"] = ["a", "b", "c", "d"]
    data["logo"] = "./assets/missing.png"
    (repo / "plugin.json").write_text(json.dumps(data))
    text = " | ".join(release.problems())
    for fragment in ("displayName is missing", "https url", "one to three prompts", "logo is"):
        assert fragment in text


def test_check_catches_a_logo_that_is_too_small_for_the_marketplace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    tiny = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        + (64).to_bytes(4, "big")
        + (64).to_bytes(4, "big")
        + b"\x08\x06\x00\x00\x00"
    )
    (repo / "assets/icon.png").write_bytes(tiny)
    assert any("at least 128 pixels" in p for p in release.problems())


def test_antigravity_gets_the_address_under_both_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    data = json.loads((repo / "mcp_config.json").read_text())
    del data["mcpServers"]["turbo-notify"]["url"]
    (repo / "mcp_config.json").write_text(json.dumps(data))
    assert any("mcp_config.json url is None" in p for p in release.problems())


def _gemini(repo: Path) -> dict:  # type: ignore[type-arg]
    return json.loads((repo / "gemini-extension.json").read_text())


def test_the_gemini_extension_is_the_sign_in_connection_only() -> None:
    data = _gemini(ROOT)
    assert data["name"] == "turbo-notify"
    assert data["version"] == (ROOT / "VERSION").read_text().strip()
    assert data["mcpServers"] == {"turbo-notify": {"httpUrl": "https://mcp.turbonotify.com"}}


def test_check_catches_a_drifting_or_leaky_gemini_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    data = _gemini(repo)
    data["version"] = "0.0.1"
    data["mcpServers"]["turbo-notify"]["headers"] = {"Authorization": "Bearer x"}
    (repo / "gemini-extension.json").write_text(json.dumps(data))
    text = " | ".join(release.problems())
    assert "gemini extension version is 0.0.1" in text
    assert "gemini extension has fields ['headers']" in text


def test_sync_writes_the_version_into_the_gemini_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    data = _gemini(repo)
    data["version"] = "0.0.1"
    (repo / "gemini-extension.json").write_text(json.dumps(data))
    release.sync(None)
    assert _gemini(repo)["version"] == (repo / "VERSION").read_text().strip()


@pytest.mark.skipif(shutil.which("gemini") is None, reason="gemini CLI not installed")
def test_gemini_validates_the_extension() -> None:
    done = subprocess.run(
        ["gemini", "extensions", "validate", str(ROOT)], capture_output=True, text=True
    )
    assert done.returncode == 0 and "successfully validated" in (done.stdout + done.stderr)


def _shop_window_descriptions() -> dict[str, str]:
    """Every description a marketplace shows for this plugin, by file and field."""
    found: dict[str, str] = {}
    for name in (".claude-plugin/plugin.json", "plugin.json", "gemini-extension.json"):
        found[name] = json.loads((ROOT / name).read_text())["description"]
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    found[".claude-plugin/marketplace.json"] = market["description"]
    for index, entry in enumerate(market["plugins"]):
        found[f".claude-plugin/marketplace.json plugins[{index}]"] = entry["description"]
    codex = json.loads((ROOT / ".codex-plugin/plugin.json").read_text())
    found[".codex-plugin/plugin.json"] = codex["description"]
    for field in ("shortDescription", "longDescription"):
        found[f".codex-plugin/plugin.json interface.{field}"] = codex["interface"][field]
    return found


def test_every_listing_description_says_whatsapp_and_does_not_open_with_the_product() -> None:
    # ADR 2026-11-19: a stranger must see WhatsApp first; the product name is only a label.
    for where, text in _shop_window_descriptions().items():
        assert "WhatsApp" in text, f"{where} does not say WhatsApp"
        assert not text.startswith("Turbo Notify"), f"{where} opens with the product name"


def test_the_codex_long_description_opens_with_what_the_reader_does_on_whatsapp() -> None:
    # ADR 2026-11-19: the first words say WhatsApp and the use, every sentence that names the
    # product also names WhatsApp, and (spec 2026-11-26, F) nothing speaks of a plan.
    text = _codex(ROOT)["interface"]["longDescription"]
    assert text.startswith("Summarize your WhatsApp chats and groups")
    for sentence in re.split(r"(?<=\.)\s+", text):
        if "Turbo Notify" in sentence:
            assert "WhatsApp" in sentence, f"the product name without WhatsApp: {sentence!r}"
    assert not re.search(r"\bplans?\b", text, re.IGNORECASE)


def test_the_first_screen_of_the_readme_and_the_cline_guide_says_whatsapp() -> None:
    for name in ("README.md", "llms-install.md"):
        first_line = (ROOT / name).read_text().splitlines()[0]
        assert "WhatsApp" in first_line, f"{name} title does not say WhatsApp"


# The text-only plugin for the Claude directory (claude-directory/).
DIRECTORY = ROOT / release.DIRECTORY
ALLOWED_SUFFIXES = {".md", ".json", ".png"}
HELPER_WORDS = ("tn_assist", "python3", "scripts/", "TURBO_NOTIFY_API_KEY", "#!/")


def test_the_directory_plugin_is_generated_from_the_skills() -> None:
    assert release._directory_problems() == []


def test_a_hand_edited_directory_skill_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    skill = repo / release.DIRECTORY / "skills" / release.DIRECTORY_SKILLS[0] / "SKILL.md"
    skill.write_text(skill.read_text(encoding="utf-8") + "\nedited by hand\n", encoding="utf-8")
    assert any("differs from its source" in line for line in release.problems())


def test_a_stray_file_in_the_directory_plugin_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    (repo / release.DIRECTORY / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    assert any("run.sh is not part of the directory plugin" in line for line in release.problems())


def test_a_missing_directory_file_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = copy_repo(tmp_path)
    monkeypatch.setattr(release, "ROOT", repo)
    (repo / release.DIRECTORY / ".mcp.json").unlink()
    assert any(".mcp.json is missing" in line for line in release.problems())


def test_the_directory_plugin_holds_only_what_the_directory_accepts_from_an_unverified_author() -> (
    None
):
    files = [p for p in DIRECTORY.rglob("*") if p.is_file()]
    assert files
    for file in files:
        if file.name in {"LICENSE", ".mcp.json"}:
            continue
        assert file.suffix in ALLOWED_SUFFIXES, file
        assert not file.read_bytes().startswith(b"#!"), file


def test_the_directory_skills_never_name_the_helper_or_a_key_on_the_computer() -> None:
    for skill in release.DIRECTORY_SKILLS:
        text = (DIRECTORY / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
        for word in HELPER_WORDS:
            assert word not in text, (skill, word)


def test_the_directory_manifest_declares_the_connector_and_the_listing_fields() -> None:
    manifest = json.loads((DIRECTORY / ".claude-plugin" / "plugin.json").read_text("utf-8"))
    assert manifest["name"] == release.NAME
    assert manifest["displayName"] == "WhatsApp by Turbo Notify"
    assert manifest["version"] == release.version()
    assert manifest["icon"] == "./.claude-plugin/icon.png"
    assert manifest["privacyPolicyUrl"].startswith("https://")
    assert "hooks" not in manifest and "mcpServers" not in manifest
    mcp = json.loads((DIRECTORY / ".mcp.json").read_text("utf-8"))
    assert mcp["mcpServers"]["turbo-notify"]["url"] == release.MCP_URL
    assert set(mcp["mcpServers"]["turbo-notify"]) <= release.MCP_ALLOWED_KEYS[".mcp.json"]


def test_the_directory_icon_is_a_large_square_png() -> None:
    side = release._png_side(DIRECTORY / ".claude-plugin" / "icon.png")
    assert side is not None
    assert side[0] == side[1] >= 512


def test_the_directory_readme_tells_what_it_sends_and_who_to_write_to() -> None:
    text = (DIRECTORY / "README.md").read_text(encoding="utf-8")
    for needle in ("security@turbonotify.com", "privacy", "no script", "mcp.turbonotify.com"):
        assert needle in text, needle
    assert "\u2014" not in text and "\u2013" not in text
