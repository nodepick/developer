import os
import socket
import time
import webbrowser
import httpx
import typer
from typing import Optional
from rich.console import Console
import keyring
import nodepick
from ..core.config import (
    _keyring_delete as _config_keyring_delete,
    _keyring_get as _config_keyring_get,
    _keyring_set as _config_keyring_set,
    get_api_key,
    get_base_url,
    load_config,
    save_config,
)
from ..core.exceptions import handle_error

KEYRING_SERVICE = "nodepick-cli"
KEYRING_API_KEY = "api_key"

app = typer.Typer(name="auth", help="Manage API key and browser authentication.")
console = Console()


def _get_api_key_with_source() -> tuple:
    """Return (api_key, source) where source is a human-readable label."""
    if os.getenv("NODEPICK_API_KEY"):
        return os.getenv("NODEPICK_API_KEY"), "env var NODEPICK_API_KEY"
    try:
        kr_key = keyring.get_password(KEYRING_SERVICE, KEYRING_API_KEY)
        if kr_key:
            return kr_key, "OS keyring"
    except Exception:
        pass
    fallback = _config_keyring_get(KEYRING_API_KEY)
    if fallback:
        return fallback, "~/.nodepick/credentials.json"
    return None, None


def _keyring_get(key_name: str) -> Optional[str]:
    return _config_keyring_get(key_name)


def _keyring_set(key_name: str, value: str) -> None:
    _config_keyring_set(key_name, value)


def _keyring_delete(key_name: str) -> None:
    _config_keyring_delete(key_name)


def run_browser_login(
    base_url: Optional[str] = None,
    open_browser: bool = True,
    timeout_seconds: Optional[int] = None,
) -> str:
    """Authenticate via the browser/device flow and store the minted API key in OS keyring."""
    resolved_url = (base_url or get_base_url()).rstrip("/")
    client = nodepick.NodePickClient(api_key=None, base_url=resolved_url)
    try:
        hostname = socket.gethostname() or "np-cli"
        start = client.auth_cli_start(client_name=f"np-cli ({hostname})")
        device_code = start.get("deviceCode")
        user_code = start.get("userCode")
        verification_url = start.get("verificationUrl")
        expires_in = int(start.get("expiresInSeconds") or 600)
        interval = max(2, int(start.get("intervalSeconds") or 3))

        if not device_code or not verification_url:
            raise RuntimeError("Server returned an incomplete CLI login session.")

        console.print()
        console.print("[bold]Authenticate with Nodepick in your browser[/bold]")
        if user_code:
            console.print(f"Verification code: [bold yellow]{user_code}[/bold yellow]")
        console.print(f"Open URL: [cyan]{verification_url}[/cyan]")

        if open_browser:
            try:
                webbrowser.open(verification_url)
            except Exception:
                pass

        console.print("[dim]Waiting for browser approval... (Press Ctrl+C to cancel)[/dim]")

        deadline = time.monotonic() + (timeout_seconds if timeout_seconds is not None else expires_in)
        while time.monotonic() < deadline:
            time.sleep(interval)
            try:
                poll = client.auth_cli_poll(device_code)
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                if status_code == 429:
                    interval = min(interval + 2, 10)
                    continue
                if status_code == 403:
                    raise RuntimeError("CLI login request was denied in the browser.") from exc
                if status_code == 410:
                    raise RuntimeError("CLI login session expired. Please run 'np auth login' again.") from exc
                raise

            status = poll.get("status")
            if status == "pending":
                continue
            if status == "approved":
                session_token = poll.get("token") or poll.get("apiKey")
                if not session_token:
                    raise RuntimeError("Login approved, but no session token was returned.")
                _keyring_set(KEYRING_API_KEY, session_token.strip())
                save_config({"base_url": resolved_url})
                email = poll.get("email") or "unknown"
                org_id = poll.get("orgId") or "unknown"
                console.print(
                    f"[bold green]Logged in as {email}[/bold green] "
                    f"[dim](org: {org_id})[/dim]"
                )
                return session_token.strip()

        raise TimeoutError("Timed out waiting for browser approval. Run 'np auth login' to try again.")
    finally:
        client.close()


@app.command("login")
def auth_login(
    base_url: Optional[str] = typer.Option(
        None, "--base-url", "-u", help="API base URL (default: https://api.nodepick.ai)"
    ),
    no_browser: bool = typer.Option(
        False, "--no-browser", help="Print the login URL without automatically opening a browser."
    ),
):
    """Log in via your browser and store a developer API key securely in the OS keyring."""
    try:
        run_browser_login(base_url=base_url, open_browser=not no_browser)
    except KeyboardInterrupt:
        console.print("\n[yellow]Login cancelled.[/yellow]")
        raise typer.Exit(1)
    except typer.Exit:
        raise
    except Exception as e:
        handle_error(e, "Browser login failed")


def _revoke_cli_session_if_present() -> bool:
    """Best-effort server-side revocation when the stored credential is a CLI session token."""
    token = _keyring_get(KEYRING_API_KEY)
    if not token or not token.startswith("np_cli_"):
        return False
    client = nodepick.NodePickClient(api_key=token, base_url=get_base_url())
    try:
        res = client.auth_cli_logout()
        return bool(isinstance(res, dict) and res.get("revoked"))
    except Exception:
        return False
    finally:
        client.close()


@app.command("logout")
def auth_logout():
    """Revoke the current CLI session and remove stored credentials from the OS keyring."""
    try:
        revoked = _revoke_cli_session_if_present()
        _keyring_delete(KEYRING_API_KEY)
        if revoked:
            console.print("[bold green]CLI session revoked and local credentials cleared.[/bold green]")
        else:
            console.print("[bold green]Local credentials cleared from OS keyring.[/bold green]")
    except Exception as e:
        handle_error(e, "Failed to log out")


@app.command("clear")
def auth_clear():
    """Remove the stored credential from the OS keyring (and revoke CLI session if active)."""
    try:
        _revoke_cli_session_if_present()
        _keyring_delete(KEYRING_API_KEY)
        console.print("[bold green]Credentials cleared from OS keyring.[/bold green]")
    except Exception as e:
        handle_error(e, "Failed to clear credentials")


@app.command("configure")
def auth_configure(
    base_url: Optional[str] = typer.Option(
        None, "--base-url", "-u", help="API base URL (default: https://api.nodepick.ai)"
    ),
):
    """Configure API key (and optional base URL) securely in the OS keyring."""
    try:
        api_key = typer.prompt("API Key", default="", hide_input=True, show_default=False)
        if not api_key or not api_key.strip():
            console.print("[yellow]No API key entered. Aborting.[/yellow]")
            raise typer.Exit(1)

        resolved_url = (base_url or get_base_url()).rstrip("/")

        _keyring_set(KEYRING_API_KEY, api_key.strip())
        # Save base_url to config file; only the API key lives in the keyring.
        save_config({"base_url": resolved_url})

        console.print(
            "[bold green]Credentials configured.[/bold green] "
            f"API key stored in OS keyring. Base URL: {resolved_url}"
        )
    except typer.Exit:
        raise
    except Exception as e:
        handle_error(e, "Failed to configure credentials")


@app.command("test")
def auth_test():
    """Test API access using the stored API key."""
    key, source = _get_api_key_with_source()
    url = get_base_url()
    if not key:
        console.print(
            "[yellow]No API key found.[/yellow] "
            "Run 'np auth login', 'np auth configure', or set NODEPICK_API_KEY."
        )
        raise typer.Exit(1)

    try:
        client = nodepick.NodePickClient(api_key=key, base_url=url)
        user_info = client.get_me()
        user = user_info.get("user", {}) if isinstance(user_info.get("user"), dict) else {}
        org = user_info.get("org", {}) if isinstance(user_info.get("org"), dict) else {}

        user_id = (
            user.get("id")
            or user.get("userId")
            or user_info.get("userId")
            or user_info.get("user_id")
            or user.get("email")
            or "unknown"
        )
        org_id = (
            org.get("id")
            or org.get("orgId")
            or user_info.get("orgId")
            or user_info.get("org_id")
            or "unknown"
        )

        console.print("[bold green]API access OK[/bold green]")
        console.print(f"API URL: {url}")
        console.print(f"User: {user_id}")
        console.print(f"Organization: {org_id}")
    except Exception as e:
        handle_error(e, "API access test failed")
