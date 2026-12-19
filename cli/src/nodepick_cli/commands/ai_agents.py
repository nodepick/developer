import json
import os
import shutil
from importlib import resources
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

import tomlkit

SUPPORTED_AGENTS = ("antigravity", "claude", "codex", "opencode")

AGENT_ALIASES = {
    "antigravity": "antigravity",
    "agy": "antigravity",
    "claude": "claude",
    "claude-code": "claude",
    "codex": "codex",
    "openai-codex": "codex",
    "opencode": "opencode",
    "open-code": "opencode",
}


def normalize_agent_name(agent: str) -> str:
    """Normalize an agent name or alias to its canonical key."""
    cleaned = (agent or "").strip().lower()
    canonical = AGENT_ALIASES.get(cleaned)
    if not canonical:
        supported = ", ".join(SUPPORTED_AGENTS)
        raise ValueError(f"Unsupported agent '{agent}'. Supported agents: {supported}")
    return canonical


def normalize_agents(agents: Optional[Sequence[str]]) -> List[str]:
    """Resolve explicit agent arguments or auto-detect installed agents."""
    if agents:
        resolved: List[str] = []
        for item in agents:
            if item.strip().lower() == "all":
                for name in SUPPORTED_AGENTS:
                    if name not in resolved:
                        resolved.append(name)
                continue
            canonical = normalize_agent_name(item)
            if canonical not in resolved:
                resolved.append(canonical)
        return resolved
    return detect_installed_agents()


def detect_installed_agents(home: Optional[Path] = None) -> List[str]:
    """Detect which supported AI agents appear installed on the machine."""
    base = home or Path.home()
    checks = {
        "antigravity": (
            [
                base / ".gemini" / "config",
                base / ".gemini" / "antigravity-cli",
            ],
            ("agy", "antigravity"),
        ),
        "claude": (
            [base / ".claude", base / ".claude.json"],
            ("claude",),
        ),
        "codex": (
            [base / ".codex"],
            ("codex",),
        ),
        "opencode": (
            [base / ".config" / "opencode"],
            ("opencode",),
        ),
    }

    detected: List[str] = []
    for agent_name in SUPPORTED_AGENTS:
        paths, binaries = checks[agent_name]
        if any(p.exists() for p in paths) or any(shutil.which(b) for b in binaries):
            detected.append(agent_name)
    return detected


def load_bundled_skill_markdown() -> str:
    """Load the bundled nodepick SKILL.md content."""
    return (
        resources.files("nodepick_cli")
        .joinpath("skills", "nodepick", "SKILL.md")
        .read_text(encoding="utf-8")
    )


def get_skill_paths(agents: Sequence[str], home: Optional[Path] = None) -> List[Path]:
    """Return deduplicated SKILL.md destinations for the target agents."""
    base = home or Path.home()
    mapping = {
        "antigravity": base / ".gemini" / "config" / "skills" / "nodepick" / "SKILL.md",
        "claude": base / ".claude" / "skills" / "nodepick" / "SKILL.md",
        "codex": base / ".agents" / "skills" / "nodepick" / "SKILL.md",
        "opencode": base / ".agents" / "skills" / "nodepick" / "SKILL.md",
    }
    paths: List[Path] = []
    seen = set()
    for agent in agents:
        canonical = normalize_agent_name(agent)
        dest = mapping[canonical]
        if dest not in seen:
            seen.add(dest)
            paths.append(dest)
    return paths


def install_skill(
    agents: Sequence[str],
    skill_markdown: Optional[str] = None,
    home: Optional[Path] = None,
) -> List[Path]:
    """Install or update the bundled nodepick SKILL.md for target agents."""
    content = skill_markdown if skill_markdown is not None else load_bundled_skill_markdown()
    written: List[Path] = []
    for dest in get_skill_paths(agents, home=home):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        written.append(dest)
    return written


def remove_skill(agents: Sequence[str], home: Optional[Path] = None) -> List[Path]:
    """Remove installed nodepick SKILL.md files for target agents."""
    removed: List[Path] = []
    for dest in get_skill_paths(agents, home=home):
        if dest.exists():
            dest.unlink()
            removed.append(dest)
            try:
                if dest.parent.exists() and not any(dest.parent.iterdir()):
                    dest.parent.rmdir()
            except OSError:
                pass
    return removed


def build_mcp_headers(mcp_key: str) -> Dict[str, str]:
    """Build standard MCP HTTP authentication headers using X-MCP-Key."""
    return {
        "X-MCP-Key": mcp_key,
        "Authorization": f"Bearer {mcp_key}",
    }


def resolve_server_names(mcp_nodes: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """Map node_id -> collision-free MCP server key."""
    base_names: Dict[str, str] = {}
    counts: Dict[str, int] = {}
    for node_id, entry in mcp_nodes.items():
        base = str((entry or {}).get("name") or node_id).strip() or node_id
        base_names[node_id] = base
        counts[base] = counts.get(base, 0) + 1

    resolved: Dict[str, str] = {}
    for node_id, base in base_names.items():
        if counts[base] > 1 and base != node_id:
            resolved[node_id] = f"{base}-{node_id[:8]}"
        else:
            resolved[node_id] = base
    return resolved


def _strip_jsonc(raw: str) -> str:
    """Strip JSONC comments (outside string literals) before json.loads."""
    out: List[str] = []
    i = 0
    n = len(raw)
    in_string = False
    escape = False
    while i < n:
        ch = raw[i]
        if in_string:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and raw[i + 1] == "/":
            i += 2
            while i < n and raw[i] not in ("\n", "\r"):
                i += 1
        elif ch == "/" and i + 1 < n and raw[i + 1] == "*":
            i += 2
            while i + 1 < n and not (raw[i] == "*" and raw[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _read_json_file(path: Path, allow_jsonc: bool = False) -> Dict[str, Any]:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return {}
    text = _strip_jsonc(raw) if allow_jsonc else raw
    data = json.loads(text)
    return data if isinstance(data, dict) else {}


def _write_json_file(path: Path, data: Dict[str, Any], secure: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if secure:
        os.chmod(path, 0o600)


def _antigravity_config_paths(home: Path) -> List[Path]:
    return [
        home / ".gemini" / "config" / "mcp_config.json",
    ]


def _opencode_config_path(home: Path) -> Path:
    jsonc = home / ".config" / "opencode" / "opencode.jsonc"
    json_file = home / ".config" / "opencode" / "opencode.json"
    if jsonc.exists() and not json_file.exists():
        return jsonc
    return json_file


def _build_antigravity_entry(server: Dict[str, Any]) -> Dict[str, Any]:
    url = server["url"]
    entry: Dict[str, Any] = {
        "url": url,
        "serverUrl": url,
        "type": "http",
        "transport": "http",
    }
    if server.get("mcp_key"):
        entry["headers"] = build_mcp_headers(server["mcp_key"])
    if server.get("insecure"):
        entry["insecure"] = True
        entry["insecureSkipVerify"] = True
        entry["rejectUnauthorized"] = False
        entry["verify"] = False
        entry["tls"] = {"insecure": True}
    return entry


def _build_claude_entry(server: Dict[str, Any]) -> Dict[str, Any]:
    entry: Dict[str, Any] = {
        "type": "http",
        "url": server["url"],
    }
    if server.get("mcp_key"):
        entry["headers"] = build_mcp_headers(server["mcp_key"])
    return entry


def _build_opencode_entry(server: Dict[str, Any]) -> Dict[str, Any]:
    entry: Dict[str, Any] = {
        "type": "remote",
        "url": server["url"],
        "oauth": False,
    }
    if server.get("mcp_key"):
        entry["headers"] = build_mcp_headers(server["mcp_key"])
    return entry


def _upsert_json_mcp_servers(
    file_path: Path,
    servers: Dict[str, Dict[str, Any]],
    key_path: Sequence[str],
    entry_builder,
    allow_jsonc: bool = False,
) -> None:
    data = _read_json_file(file_path, allow_jsonc=allow_jsonc)
    container = data
    for key in key_path[:-1]:
        if key not in container or not isinstance(container[key], dict):
            container[key] = {}
        container = container[key]
    leaf = key_path[-1]
    if leaf not in container or not isinstance(container[leaf], dict):
        container[leaf] = {}
    for name, server in servers.items():
        container[leaf][name] = entry_builder(server)
    _write_json_file(file_path, data, secure=True)


def _remove_json_mcp_servers(
    file_path: Path,
    server_names: Iterable[str],
    key_path: Sequence[str],
    allow_jsonc: bool = False,
) -> List[str]:
    if not file_path.exists():
        return []
    data = _read_json_file(file_path, allow_jsonc=allow_jsonc)
    container: Any = data
    for key in key_path:
        if not isinstance(container, dict) or key not in container:
            return []
        container = container[key]
    if not isinstance(container, dict):
        return []

    removed: List[str] = []
    for name in server_names:
        if name in container:
            del container[name]
            removed.append(name)
    if removed:
        _write_json_file(file_path, data, secure=True)
    return removed


def _sync_codex_mcp(file_path: Path, servers: Dict[str, Dict[str, Any]]) -> None:
    raw = file_path.read_text(encoding="utf-8") if file_path.exists() else ""
    doc = tomlkit.parse(raw) if raw.strip() else tomlkit.document()
    if "mcp_servers" not in doc or not isinstance(doc["mcp_servers"], dict):
        doc["mcp_servers"] = tomlkit.table()

    for name, server in servers.items():
        tbl = tomlkit.table()
        tbl["url"] = server["url"]
        tbl["enabled"] = True
        if server.get("mcp_key"):
            headers = tomlkit.table()
            for hk, hv in build_mcp_headers(server["mcp_key"]).items():
                headers[hk] = hv
            tbl["http_headers"] = headers
        doc["mcp_servers"][name] = tbl

    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(tomlkit.dumps(doc), encoding="utf-8")
    os.chmod(file_path, 0o600)


def _remove_codex_mcp(file_path: Path, server_names: Iterable[str]) -> List[str]:
    if not file_path.exists():
        return []
    raw = file_path.read_text(encoding="utf-8")
    if not raw.strip():
        return []
    doc = tomlkit.parse(raw)
    mcp_servers = doc.get("mcp_servers")
    if not isinstance(mcp_servers, dict):
        return []

    removed: List[str] = []
    for name in server_names:
        if name in mcp_servers:
            del mcp_servers[name]
            removed.append(name)
    if removed:
        file_path.write_text(tomlkit.dumps(doc), encoding="utf-8")
        os.chmod(file_path, 0o600)
    return removed


def _opencode_key_path(file_path: Path) -> Sequence[str]:
    """Use OpenCode v2 `mcp.servers` unless file already uses legacy v1 `mcp.<name>`."""
    if not file_path.exists():
        return ("mcp", "servers")
    try:
        data = _read_json_file(file_path, allow_jsonc=file_path.suffix == ".jsonc")
    except Exception:
        return ("mcp", "servers")
    mcp_section = data.get("mcp")
    if isinstance(mcp_section, dict) and "servers" not in mcp_section:
        for val in mcp_section.values():
            if isinstance(val, dict) and any(k in val for k in ("type", "url", "command")):
                return ("mcp",)
    return ("mcp", "servers")


def sync_mcp_servers(
    agents: Sequence[str],
    servers: Dict[str, Dict[str, Any]],
    home: Optional[Path] = None,
) -> List[Path]:
    """Write or update managed MCP server configurations across target agents."""
    if not servers:
        return []
    base = home or Path.home()
    updated_paths: List[Path] = []
    for agent in agents:
        canonical = normalize_agent_name(agent)
        if canonical == "antigravity":
            for path in _antigravity_config_paths(base):
                _upsert_json_mcp_servers(
                    path,
                    servers,
                    ("mcpServers",),
                    _build_antigravity_entry,
                )
                updated_paths.append(path)
        elif canonical == "claude":
            path = base / ".claude.json"
            _upsert_json_mcp_servers(
                path,
                servers,
                ("mcpServers",),
                _build_claude_entry,
            )
            updated_paths.append(path)
        elif canonical == "codex":
            path = base / ".codex" / "config.toml"
            _sync_codex_mcp(path, servers)
            updated_paths.append(path)
        elif canonical == "opencode":
            path = _opencode_config_path(base)
            key_path = _opencode_key_path(path)
            _upsert_json_mcp_servers(
                path,
                servers,
                key_path,
                _build_opencode_entry,
                allow_jsonc=path.suffix == ".jsonc",
            )
            updated_paths.append(path)
    return updated_paths


def remove_mcp_servers(
    agents: Sequence[str],
    server_names: Iterable[str],
    home: Optional[Path] = None,
) -> Dict[Path, List[str]]:
    """Remove only named nodepick-managed MCP entries from target agents."""
    names = list(dict.fromkeys(n for n in server_names if n))
    if not names:
        return {}
    base = home or Path.home()
    results: Dict[Path, List[str]] = {}
    for agent in agents:
        canonical = normalize_agent_name(agent)
        if canonical == "antigravity":
            for path in _antigravity_config_paths(base):
                removed = _remove_json_mcp_servers(path, names, ("mcpServers",))
                if removed:
                    results[path] = removed
        elif canonical == "claude":
            path = base / ".claude.json"
            removed = _remove_json_mcp_servers(path, names, ("mcpServers",))
            if removed:
                results[path] = removed
        elif canonical == "codex":
            path = base / ".codex" / "config.toml"
            removed = _remove_codex_mcp(path, names)
            if removed:
                results[path] = removed
        elif canonical == "opencode":
            path = _opencode_config_path(base)
            key_path = _opencode_key_path(path)
            removed = _remove_json_mcp_servers(
                path,
                names,
                key_path,
                allow_jsonc=path.suffix == ".jsonc",
            )
            if removed:
                results[path] = removed
    return results
