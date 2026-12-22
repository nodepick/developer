import os
import re
import subprocess
import tempfile
import time
import typer
import typer.core
from typing import List, Optional
from rich.console import Console
from rich.table import Table
import nodepick
from ..core.config import get_api_key, get_base_url
from ..core.exceptions import handle_error
from ..core.formatters import OutputFormat, set_output_format, print_output


_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class SshTyperGroup(typer.core.TyperGroup):
    """Allow both 'np ssh add|delete|list' and direct 'np ssh <node> [command...]'."""

    def parse_args(self, ctx, args):
        if args and not args[0].startswith("-") and args[0] not in self.commands:
            args = ["connect"] + list(args)
        return super().parse_args(ctx, args)


app = typer.Typer(
    cls=SshTyperGroup,
    name="ssh",
    help="Manage developer SSH public keys and connect to nodes via short-lived SSH certificates.",
)
console = Console()


@app.callback(invoke_without_command=True)
def ssh_callback():
    pass


def get_client() -> nodepick.NodePickClient:
    key = get_api_key()
    url = get_base_url()
    if not key:
        console.print(
            "[yellow]No API key found.[/yellow] "
            "Run [bold]np auth login[/bold] (or [bold]np auth configure[/bold]) to authenticate."
        )
        raise typer.Exit(1)
    return nodepick.NodePickClient(api_key=key, base_url=url)


def _pick_existing_active_node(nodes: List[dict], prefer_free: bool = False) -> Optional[str]:
    """Select an active node ID from node_list(), preferring active free nodes when requested."""
    active = [
        n for n in (nodes or [])
        if str(n.get("status") or "").lower() == "active"
    ]
    if not active:
        return None
    if prefer_free:
        free_nodes = [n for n in active if n.get("isFreeTier")]
        if not free_nodes:
            return None
        n = free_nodes[0]
        return str(n.get("vm_uuid") or n.get("vmUuid") or n.get("id") or "") or None
    n = active[0]
    return str(n.get("vm_uuid") or n.get("vmUuid") or n.get("id") or "") or None


def _wait_for_ssh_ready(client: nodepick.NodePickClient, node_id: str, timeout_seconds: int = 60) -> None:
    """Wait briefly until the newly provisioned node exposes SSH host/port details."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            details = client.node_get_details(node_id)
            ssh_info = ((details or {}).get("connect") or {}).get("ssh") or {}
            if ssh_info.get("sshHost") and ssh_info.get("sshPort"):
                return
        except Exception:
            pass
        time.sleep(2)


def sh_command(
    ctx: typer.Context,
    node: Optional[str] = typer.Argument(
        None,
        help="Optional Node ID (UUID) or display name. If omitted, connects to an active node or launches a new node.",
    ),
    new: bool = typer.Option(
        False,
        "--new",
        help="Always create a new node instead of reusing an existing active node.",
    ),
    ttl: int = typer.Option(
        300,
        "--ttl",
        help="Short-lived SSH certificate lifetime in seconds (60-3600).",
    ),
    no_browser: bool = typer.Option(
        False,
        "--no-browser",
        help="Do not automatically open a browser window if login is required.",
    ),
):
    """Open an instant SSH shell (auto-authenticates and provisions a node if needed)."""
    from ..auth.login import run_browser_login

    try:
        key = get_api_key()
        url = get_base_url()
        if not key:
            key = run_browser_login(base_url=url, open_browser=not no_browser)

        client = nodepick.NodePickClient(api_key=key, base_url=url)
        target_node = node

        if not target_node and not new:
            nodes = client.node_list()
            target_node = _pick_existing_active_node(nodes)

        if not target_node:
            console.print("[cyan]Provisioning a Linux node (2 vCPU / 2 GB RAM / 10 GB disk)...[/cyan]")
            created = client.node_create(cpu=2, memory=2, storage_gb=10)
            target_node = str(created.get("vm_uuid") or created.get("id") or "")
            if not target_node:
                raise RuntimeError("Node was created, but no node ID was returned.")
            console.print(f"[bold green]Node ready:[/bold green] {target_node}")
            if created.get("expiresAt"):
                console.print(f"[dim]Expires at: {created['expiresAt']}[/dim]")
            if created.get("extendUrl"):
                console.print(f"[dim]Extend 24h in browser: {created['extendUrl']}[/dim]")
            _wait_for_ssh_ready(client, target_node)

        rc = connect_node_ssh(
            client=client,
            node_ref=target_node,
            ttl=ttl,
            remote_args=list(ctx.args),
        )
        if rc != 0:
            raise typer.Exit(rc)
    except KeyboardInterrupt:
        console.print("\n[yellow]Cancelled.[/yellow]")
        raise typer.Exit(1)
    except typer.Exit:
        raise
    except Exception as e:
        handle_error(e, "Error opening shell")


def resolve_node_id(client: nodepick.NodePickClient, node_ref: str) -> str:
    """Resolve a node UUID or display name to its canonical node ID."""
    ref = node_ref.strip()
    if _UUID_RE.match(ref):
        return ref

    nodes = client.node_list()
    matches = []
    for n in nodes:
        nid = str(n.get("vm_uuid") or n.get("vmUuid") or n.get("id") or "")
        name = str(n.get("display_name") or n.get("displayName") or n.get("name") or "")
        if ref == nid or ref == name:
            return nid or ref
        if nid and nid.startswith(ref):
            matches.append(nid)

    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous node prefix '{node_ref}'; matches {len(matches)} nodes.")
    return ref


def connect_node_ssh(
    client: nodepick.NodePickClient,
    node_ref: str,
    ttl: int = 300,
    identity: Optional[str] = None,
    remote_args: Optional[List[str]] = None,
) -> int:
    """Connect to a compute node over SSH, minting a fresh short-lived certificate by default."""
    node_id = resolve_node_id(client, node_ref)
    extra = list(remote_args or [])

    if identity:
        details = client.node_get_details(node_id)
        ssh_info = ((details or {}).get("connect") or {}).get("ssh") or {}
        host = ssh_info.get("sshHost")
        port = ssh_info.get("sshPort") or 22
        username = ssh_info.get("username") or "nodepick"
        if not host:
            raise ValueError(f"SSH connection details are not available for node '{node_id}'.")
        ssh_cmd = [
            "ssh",
            "-i",
            os.path.expanduser(identity),
            "-o",
            "IdentitiesOnly=yes",
            "-p",
            str(port),
            f"{username}@{host}",
            *extra,
        ]
        proc = subprocess.run(ssh_cmd)
        return proc.returncode

    with tempfile.TemporaryDirectory(prefix="np-ssh-") as tmpdir:
        os.chmod(tmpdir, 0o700)
        key_path = os.path.join(tmpdir, "id_ed25519")
        pub_path = f"{key_path}.pub"
        cert_path = f"{key_path}-cert.pub"

        subprocess.run(
            ["ssh-keygen", "-t", "ed25519", "-N", "", "-f", key_path, "-C", "np-ephemeral", "-q"],
            check=True,
        )
        with open(pub_path, "r", encoding="utf-8") as f:
            ephemeral_pub = f.read().strip()

        cert_res = client.node_ssh_cert(
            node_id,
            public_key=ephemeral_pub,
            ttl_seconds=ttl,
        )
        certificate = cert_res.get("certificate")
        host = cert_res.get("host")
        port = cert_res.get("port") or 22
        username = cert_res.get("username") or "nodepick"
        if not certificate or not host:
            raise ValueError("Server did not return a valid SSH certificate and host.")

        with open(cert_path, "w", encoding="utf-8") as f:
            f.write(f"{certificate.strip()}\n")
        os.chmod(cert_path, 0o600)

        ssh_cmd = [
            "ssh",
            "-i",
            key_path,
            "-o",
            f"CertificateFile={cert_path}",
            "-o",
            "IdentitiesOnly=yes",
            "-p",
            str(port),
            f"{username}@{host}",
            *extra,
        ]
        proc = subprocess.run(ssh_cmd)
        return proc.returncode


def _render_ssh_keys_table(keys):
    if not keys:
        console.print("[yellow]No SSH keys found.[/yellow]")
        return

    table = Table("ID", "Name", "Fingerprint", "Created At")
    for key in keys:
        table.add_row(
            str(key.get("id", "N/A")),
            str(key.get("name", "N/A")),
            str(key.get("fingerprint", "N/A")),
            str(key.get("created_at", "N/A")),
        )
    console.print(table)


@app.command(
    "connect",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def connect_ssh(
    ctx: typer.Context,
    node: str = typer.Argument(..., help="Node ID (UUID) or display name"),
    ttl: int = typer.Option(
        300,
        "--ttl",
        help="Short-lived SSH certificate lifetime in seconds (60-3600).",
    ),
    identity: Optional[str] = typer.Option(
        None,
        "--identity",
        "-i",
        help="Use a local static SSH private key instead of minting a short-lived certificate.",
    ),
):
    """Connect to a compute node using a freshly minted short-lived SSH certificate."""
    client = get_client()
    try:
        rc = connect_node_ssh(
            client=client,
            node_ref=node,
            ttl=ttl,
            identity=identity,
            remote_args=list(ctx.args),
        )
        if rc != 0:
            raise typer.Exit(rc)
    except typer.Exit:
        raise
    except Exception as e:
        handle_error(e, "Error connecting via SSH")


@app.command("add")
def add_ssh_key(
    name: str = typer.Option(..., "--name", "-n", help="Friendly name for the SSH key"),
    key_file: Optional[str] = typer.Option(None, "--file", "-f", help="Path to SSH public key file (e.g. ~/.ssh/id_ed25519.pub)"),
    public_key: Optional[str] = typer.Option(None, "--key", help="Raw SSH public key string"),
):
    """Add an SSH public key for automatic injection into new compute nodes."""
    client = get_client()
    try:
        ssh_str = public_key
        if not ssh_str and key_file:
            with open(key_file, "r", encoding="utf-8") as f:
                ssh_str = f.read().strip()
        if not ssh_str:
            raise ValueError("Must provide either --file or --key")

        res = client.key_create(name=name, public_key=ssh_str)
        key_id = res.get("key", {}).get("id", "N/A")
        console.print(f"[bold green]SSH Key registered successfully![/bold green] Key ID: {key_id}")
    except Exception as e:
        handle_error(e, "Error adding SSH key")


@app.command("delete")
def delete_ssh_key(
    key_id: str = typer.Argument(..., help="Key ID to delete"),
):
    """Delete an SSH key."""
    client = get_client()
    try:
        res = client.key_delete(key_id)
        console.print(f"[bold green]SSH key {key_id} deleted.[/bold green]")
    except Exception as e:
        handle_error(e, "Error deleting SSH key")


@app.command("list")
def list_ssh_keys(
    format: OutputFormat = typer.Option(
        OutputFormat.TABLE,
        "--format", "-f",
        help="Output format (table or json).",
        case_sensitive=False,
    ),
):
    """List all SSH keys for the current user."""
    set_output_format(format)
    client = get_client()
    try:
        keys = client.key_list()
        print_output(keys, table_render_func=_render_ssh_keys_table)
    except Exception as e:
        handle_error(e, "Error listing SSH keys")
