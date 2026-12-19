import os
import shlex
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import typer
from nodepick.mcp import resolve_mcp_url
from rich.console import Console
from rich.table import Table

from ..core.config import (
    delete_mcp_key,
    get_mcp_key,
    load_mcp_nodes,
    remove_mcp_node,
    save_mcp_node,
    set_mcp_key,
)
from ..core.exceptions import handle_error
from ..core.formatters import OutputFormat, print_output, set_output_format
from .ai_agents import (
    SUPPORTED_AGENTS,
    get_skill_paths,
    install_skill,
    normalize_agent_name,
    normalize_agents,
    remove_mcp_servers,
    remove_skill,
    resolve_server_names,
    sync_mcp_servers,
)
from .node import get_client

app = typer.Typer(name="ai", help="[BETA] Manage AI agent skills and optional mcpd integrations.")
mcp_app = typer.Typer(name="mcp", help="Manage per-node mcpd servers and X-MCP-Key credentials.")
app.add_typer(mcp_app, name="mcp")

console = Console()


def _extract_ssh_args(details: Dict[str, Any]) -> List[str]:
    """Build base `ssh` argv tokens from node details."""
    connect = (details or {}).get("connect") or {}
    if not connect and isinstance((details or {}).get("vm"), dict):
        connect = details["vm"].get("connect") or {}
    ssh = connect.get("ssh") or {}

    cmd = ssh.get("command")
    if isinstance(cmd, str) and cmd.strip():
        parts = shlex.split(cmd.strip())
        if parts and parts[0] != "ssh":
            return ["ssh", *parts]
        return parts

    host = ssh.get("sshHost")
    port = ssh.get("sshPort")
    username = ssh.get("username") or "nodepick"
    if host:
        args = ["ssh", f"{username}@{host}"]
        if port:
            args.extend(["-p", str(port)])
        return args

    raise ValueError("Node details do not contain SSH connection parameters ('connect.ssh').")


def _fetch_mcp_key_via_ssh(details: Dict[str, Any]) -> str:
    """Read `api_key` from `/usr/local/etc/mcpd.conf` over SSH without logging secrets."""
    ssh_args = _extract_ssh_args(details)
    full_cmd = [
        *ssh_args,
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "sudo cat /usr/local/etc/mcpd.conf",
    ]
    proc = subprocess.run(full_cmd, capture_output=True, text=True, timeout=15)
    if proc.returncode != 0:
        err_msg = (proc.stderr or "").strip() or f"SSH exited with status {proc.returncode}"
        raise RuntimeError(
            f"Failed to read /usr/local/etc/mcpd.conf over SSH: {err_msg}. "
            "Pass --from-ask to enter X-MCP-Key interactively, or --from-stdin to read from stdin."
        )

    parsed = tomllib.loads(proc.stdout)
    auth = parsed.get("auth") if isinstance(parsed, dict) else None
    key = auth.get("api_key") if isinstance(auth, dict) else None
    if not isinstance(key, str) or not key.strip():
        raise ValueError("Could not find '[auth] api_key' in /usr/local/etc/mcpd.conf.")
    return key.strip()


def _capture_mcp_key(
    details: Dict[str, Any],
    from_ask: bool = False,
    from_stdin: bool = False,
) -> str:
    """Capture a node's X-MCP-Key from stdin, prompt (--from-ask), env var, or SSH (default)."""
    if from_stdin and from_ask:
        raise ValueError("Cannot combine --from-stdin and --from-ask.")

    if from_stdin:
        raw = sys.stdin.read().strip()
        if not raw:
            raise ValueError("No X-MCP-Key received on standard input.")
        return raw

    if from_ask:
        prompted = typer.prompt("mcpd X-MCP-Key", default="", hide_input=True, show_default=False).strip()
        if not prompted:
            raise ValueError("No X-MCP-Key entered.")
        return prompted

    env_key = os.getenv("NODEPICK_MCP_KEY", "").strip()
    if env_key:
        return env_key

    return _fetch_mcp_key_via_ssh(details)


def _build_sync_servers(
    mcp_nodes: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Resolve stored MCP node metadata + OS keyring keys into agent sync payloads."""
    name_map = resolve_server_names(mcp_nodes)
    servers: Dict[str, Dict[str, Any]] = {}
    missing_keys: List[str] = []

    for node_id, meta in mcp_nodes.items():
        mcp_key = get_mcp_key(node_id)
        if not mcp_key:
            missing_keys.append(node_id)
            continue
        server_name = name_map[node_id]
        servers[server_name] = {
            "node_id": node_id,
            "url": meta["url"],
            "mcp_key": mcp_key,
            "insecure": bool(meta.get("insecure", False)),
        }
    return servers, missing_keys


def _candidate_server_names(mcp_nodes: Dict[str, Dict[str, Any]], node_ids: List[str]) -> List[str]:
    """Collect possible MCP server names used in agent configs for the given node IDs."""
    resolved = resolve_server_names(mcp_nodes) if mcp_nodes else {}
    names: List[str] = []
    for nid in node_ids:
        entry = mcp_nodes.get(nid) or {}
        for candidate in (resolved.get(nid), entry.get("server_name"), entry.get("name"), nid):
            if isinstance(candidate, str) and candidate and candidate not in names:
                names.append(candidate)
    return names


def cleanup_deleted_node_mcp(node_id: str) -> bool:
    """Remove stored X-MCP-Key, registry entry, and agent MCP entries for a deleted node."""
    mcp_nodes = load_mcp_nodes()
    had_entry = node_id in mcp_nodes
    had_key = get_mcp_key(node_id) is not None
    candidate_names = _candidate_server_names(mcp_nodes, [node_id])

    removed_from_agents = remove_mcp_servers(SUPPORTED_AGENTS, candidate_names)
    remove_mcp_node(node_id)
    delete_mcp_key(node_id)

    return had_entry or had_key or bool(removed_from_agents)


def _register_and_sync_node(
    client,
    node_id: str,
    target_agents: List[str],
    url_override: Optional[str] = None,
    port_override: Optional[int] = None,
    from_ask: bool = False,
    from_stdin: bool = False,
    insecure: bool = False,
) -> Tuple[str, str, List[str]]:
    """Fetch node details, resolve endpoint, capture X-MCP-Key, save to keyring, and sync."""
    details = client.node_get_details(node_id)
    mcp_url = resolve_mcp_url(details, url=url_override, port=port_override)
    if not mcp_url:
        raise ValueError(
            f"Could not determine MCP URL for node '{node_id}'. Pass --url explicitly."
        )

    mcp_key = _capture_mcp_key(details, from_ask=from_ask, from_stdin=from_stdin)

    display_name = (
        details.get("display_name")
        or details.get("displayName")
        or (details.get("vm") or {}).get("display_name")
        or node_id
    )

    set_mcp_key(node_id, mcp_key)

    existing_nodes = load_mcp_nodes()
    stale_names: List[str] = []
    previous_names = {
        nid: (meta or {}).get("server_name")
        for nid, meta in existing_nodes.items()
        if isinstance(meta, dict)
    }

    existing_nodes[node_id] = {
        "name": display_name,
        "url": mcp_url,
        "insecure": insecure,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    name_map = resolve_server_names(existing_nodes)
    for nid, srv_name in name_map.items():
        old_name = previous_names.get(nid)
        if old_name and old_name != srv_name:
            stale_names.append(old_name)
        existing_nodes[nid]["server_name"] = srv_name
        save_mcp_node(nid, existing_nodes[nid])

    server_name = name_map[node_id]

    if target_agents:
        if stale_names:
            remove_mcp_servers(target_agents, stale_names)
        full_servers, missing = _build_sync_servers(existing_nodes)
        sync_mcp_servers(target_agents, full_servers)
        return server_name, mcp_url, missing

    return server_name, mcp_url, []


@app.command("configure")
def ai_configure(
    agent: Optional[List[str]] = typer.Option(
        None,
        "--agent",
        "-a",
        help=f"Specific AI agent(s) to configure ({', '.join(SUPPORTED_AGENTS)}). Defaults to all detected agents.",
    ),
    skill: bool = typer.Option(
        False,
        "--skill",
        help="Only install or remove the bundled nodepick SKILL.",
    ),
    mcp: bool = typer.Option(
        False,
        "--mcp",
        help="Only sync or remove locally registered mcpd servers.",
    ),
    delete: bool = typer.Option(
        False,
        "--delete",
        "-d",
        help="Remove nodepick SKILL and nodepick-managed MCP entries from target agents.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Preview detected agents and target paths without writing files.",
    ),
):
    """Auto-detect installed AI agents and configure the nodepick SKILL + saved mcpd servers."""
    if skill and mcp:
        console.print("[bold red]Cannot combine --skill and --mcp.[/bold red]")
        raise typer.Exit(1)

    try:
        target_agents = normalize_agents(agent)
    except ValueError as e:
        console.print(f"[bold red]{e}[/bold red]")
        raise typer.Exit(1)

    if not target_agents:
        supported = ", ".join(SUPPORTED_AGENTS)
        console.print(
            "[yellow]No installed AI agents detected.[/yellow] "
            f"Pass [bold]--agent <name>[/bold] to configure one explicitly ({supported})."
        )
        return

    mcp_nodes = load_mcp_nodes()
    action = "remove" if delete else "configure"

    if dry_run:
        console.print(f"[bold cyan]Dry run ({action}):[/bold cyan] agents = {', '.join(target_agents)}")
        if not mcp:
            for p in get_skill_paths(target_agents):
                console.print(f"  Skill path: {p}")
        if not skill:
            console.print(f"  Registered mcpd nodes: {len(mcp_nodes)}")
            for nid, srv_name in resolve_server_names(mcp_nodes).items():
                console.print(f"    - {srv_name} ({nid}) -> {mcp_nodes[nid].get('url')}")
        return

    if delete:
        if not mcp:
            removed_skills = remove_skill(target_agents)
            for p in removed_skills:
                console.print(f"[green]Removed skill:[/green] {p}")
        if not skill:
            names = _candidate_server_names(mcp_nodes, list(mcp_nodes.keys()))
            removed_mcp = remove_mcp_servers(target_agents, names)
            for path, entries in removed_mcp.items():
                console.print(f"[green]Removed MCP entries ({', '.join(entries)}):[/green] {path}")
        console.print(
            f"[bold green]Removed nodepick AI configuration for: {', '.join(target_agents)}[/bold green]"
        )
        return

    if not mcp:
        written_skills = install_skill(target_agents)
        for p in written_skills:
            console.print(f"[green]Installed skill:[/green] {p}")

    if not skill:
        if mcp_nodes:
            servers, missing = _build_sync_servers(mcp_nodes)
            if servers:
                written_mcp = sync_mcp_servers(target_agents, servers)
                for p in dict.fromkeys(written_mcp):
                    console.print(f"[green]Synced MCP config:[/green] {p}")
            for nid in missing:
                console.print(
                    f"[yellow]Missing keyring X-MCP-Key for node '{nid}'. "
                    f"Re-run 'np ai mcp add {nid}' to restore it.[/yellow]"
                )
        else:
            console.print(
                "[dim]No local mcpd nodes registered (SSH + nodepick SKILL is ready across all nodes; "
                "use 'np ai mcp add <node_id>' if you install mcpd on a node).[/dim]"
            )

    console.print(
        f"[bold green]Configured AI integration for: {', '.join(target_agents)}[/bold green]"
    )


@mcp_app.command("add")
def mcp_add(
    node_id: str = typer.Argument(..., help="Node ID (UUID) with mcpd installed"),
    url: Optional[str] = typer.Option(
        None,
        "--url",
        help="Explicit MCP endpoint URL override",
    ),
    port: Optional[int] = typer.Option(
        None,
        "--port",
        help="Override MCP port (default: 8000 for public IP, 3rd forwarded port for private IP)",
    ),
    from_stdin: bool = typer.Option(
        False,
        "--from-stdin",
        help="Read X-MCP-Key from standard input",
    ),
    from_ask: bool = typer.Option(
        False,
        "--from-ask",
        help="Prompt interactively for X-MCP-Key (masked input)",
    ),
    insecure: bool = typer.Option(
        False,
        "--insecure",
        help="Disable HTTPS certificate verification in Antigravity MCP configs",
    ),
    agent: Optional[List[str]] = typer.Option(
        None,
        "--agent",
        "-a",
        help="Specific AI agent(s) to sync (default: all detected agents)",
    ),
):
    """Fetch X-MCP-Key over SSH (default), --from-ask, or --from-stdin, save to OS keyring, and sync."""
    if from_stdin and from_ask:
        console.print("[bold red]Cannot combine --from-stdin and --from-ask.[/bold red]")
        raise typer.Exit(1)

    try:
        target_agents = normalize_agents(agent)
    except ValueError as e:
        console.print(f"[bold red]{e}[/bold red]")
        raise typer.Exit(1)

    client = get_client()
    try:
        server_name, mcp_url, _ = _register_and_sync_node(
            client=client,
            node_id=node_id,
            target_agents=target_agents,
            url_override=url,
            port_override=port,
            from_ask=from_ask,
            from_stdin=from_stdin,
            insecure=insecure,
        )
        console.print(
            f"[bold green]Saved X-MCP-Key in OS keyring and registered '{server_name}'[/bold green] ({mcp_url})"
        )
        if target_agents:
            console.print(f"[cyan]Synced MCP configuration to: {', '.join(target_agents)}[/cyan]")
        else:
            console.print(
                "[yellow]No installed AI agents detected; stored node in OS keyring. "
                "Run 'np ai configure' after installing an agent to sync.[/yellow]"
            )
    except typer.Exit:
        raise
    except Exception as e:
        handle_error(e, f"Error adding MCP configuration for node '{node_id}'")


def _render_mcp_nodes_table(rows: List[Dict[str, Any]]) -> None:
    if not rows:
        console.print("[yellow]No locally registered mcpd nodes.[/yellow]")
        return

    table = Table("Node ID", "Server Name", "URL", "Keyring Key", "Insecure")
    for row in rows:
        table.add_row(
            str(row.get("node_id", "N/A")),
            str(row.get("server_name", "N/A")),
            str(row.get("url", "N/A")),
            "stored" if row.get("key_stored") else "missing",
            "yes" if row.get("insecure") else "no",
        )
    console.print(table)


@mcp_app.command("list")
def mcp_list(
    format: OutputFormat = typer.Option(
        OutputFormat.TABLE,
        "--format",
        "-f",
        help="Output format (table or json).",
        case_sensitive=False,
    ),
):
    """List locally registered mcpd nodes and their OS keyring credential status."""
    set_output_format(format)
    mcp_nodes = load_mcp_nodes()
    name_map = resolve_server_names(mcp_nodes)
    rows: List[Dict[str, Any]] = []
    for node_id, meta in mcp_nodes.items():
        rows.append(
            {
                "node_id": node_id,
                "server_name": name_map.get(node_id, meta.get("server_name") or node_id),
                "name": meta.get("name"),
                "url": meta.get("url"),
                "key_stored": get_mcp_key(node_id) is not None,
                "insecure": bool(meta.get("insecure", False)),
                "updated_at": meta.get("updated_at"),
            }
        )
    print_output(rows, table_render_func=_render_mcp_nodes_table)


@mcp_app.command("remove")
def mcp_remove(
    nodes: Optional[List[str]] = typer.Argument(
        None,
        help="Node ID(s) to remove from local mcpd configuration",
    ),
    all_nodes: bool = typer.Option(
        False,
        "--all",
        help="Remove all locally registered nodepick mcpd entries",
    ),
    agent: Optional[List[str]] = typer.Option(
        None,
        "--agent",
        "-a",
        help="Only remove MCP entries from specific agent(s) without deleting OS keyring secrets",
    ),
):
    """Remove per-node mcpd credentials and managed agent MCP server entries."""
    mcp_nodes = load_mcp_nodes()
    if all_nodes:
        target_ids = list(mcp_nodes.keys())
    elif nodes:
        target_ids = list(nodes)
    else:
        console.print("[yellow]Specify node ID(s) or pass --all.[/yellow]")
        raise typer.Exit(1)

    if agent:
        try:
            target_agents = [normalize_agent_name(a) for a in agent]
        except ValueError as e:
            console.print(f"[bold red]{e}[/bold red]")
            raise typer.Exit(1)
        candidate_names = _candidate_server_names(mcp_nodes, target_ids)
        removed = remove_mcp_servers(target_agents, candidate_names)
        if removed:
            for path, entries in removed.items():
                console.print(f"[green]Removed {', '.join(entries)} from[/green] {path}")
        else:
            console.print("[yellow]No matching nodepick MCP entries found for specified agent(s).[/yellow]")
        return

    if not target_ids:
        console.print("[yellow]No registered mcpd nodes to remove.[/yellow]")
        return

    removed_count = 0
    for nid in target_ids:
        if cleanup_deleted_node_mcp(nid):
            console.print(f"[green]Removed MCP configuration and keyring secret for '{nid}'.[/green]")
            removed_count += 1
        else:
            console.print(f"[yellow]No saved MCP configuration found for '{nid}'.[/yellow]")

    console.print(f"[bold green]Cleaned up {removed_count} node(s).[/bold green]")
