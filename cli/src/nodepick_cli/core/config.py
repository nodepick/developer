import os
import json
import keyring
from pathlib import Path
from typing import Optional, Dict, Any

CONFIG_DIR = Path.home() / ".nodepick"
CONFIG_FILE = CONFIG_DIR / "config.json"
CREDENTIALS_FILE = CONFIG_DIR / "credentials.json"

KEYRING_SERVICE = "nodepick-cli"
KEYRING_API_KEY  = "api_key"

_base_url_override: Optional[str] = None


def set_base_url_override(url: Optional[str]) -> None:
    global _base_url_override
    _base_url_override = url.rstrip("/") if url else None


def get_config_dir() -> Path:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_FILE.exists():
        os.chmod(CONFIG_FILE, 0o600)
    return CONFIG_DIR


def load_config() -> Dict[str, Any]:
    if not CONFIG_FILE.exists():
        return {}
    os.chmod(CONFIG_FILE, 0o600)
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(data: Dict[str, Any]) -> None:
    get_config_dir()
    config = load_config()
    config.update(data)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    os.chmod(CONFIG_FILE, 0o600)


MCP_NODES_KEY = "mcp_nodes"


def _load_credentials_file() -> Dict[str, str]:
    if not CREDENTIALS_FILE.exists():
        return {}
    try:
        os.chmod(CREDENTIALS_FILE, 0o600)
        with open(CREDENTIALS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_credentials_file(data: Dict[str, str]) -> None:
    get_config_dir()
    with open(CREDENTIALS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.chmod(CREDENTIALS_FILE, 0o600)


def _keyring_get(key_name: str) -> Optional[str]:
    try:
        val = keyring.get_password(KEYRING_SERVICE, key_name)
        if val:
            return val
    except Exception:
        pass
    return _load_credentials_file().get(key_name) or None


def _keyring_set(key_name: str, value: str) -> None:
    try:
        keyring.set_password(KEYRING_SERVICE, key_name, value)
        return
    except Exception:
        # Headless Linux servers/VMs often have no OS keyring backend; fall back to 0600 file.
        creds = _load_credentials_file()
        creds[key_name] = value
        _save_credentials_file(creds)


def _keyring_delete(key_name: str) -> None:
    try:
        keyring.delete_password(KEYRING_SERVICE, key_name)
    except Exception:
        pass
    creds = _load_credentials_file()
    if key_name in creds:
        creds.pop(key_name, None)
        _save_credentials_file(creds)


def mcp_keyring_key(node_id: str) -> str:
    """Return the OS keyring entry name scoped to a single node UUID."""
    return f"mcp_key:{node_id}"


def get_mcp_key(node_id: str) -> Optional[str]:
    """Retrieve stored X-MCP-Key for a node from OS keyring."""
    if not node_id:
        return None
    return _keyring_get(mcp_keyring_key(node_id))


def set_mcp_key(node_id: str, mcp_key: str) -> None:
    """Store X-MCP-Key for a specific node in OS keyring."""
    if not node_id:
        raise ValueError("Node ID is required")
    _keyring_set(mcp_keyring_key(node_id), mcp_key)


def delete_mcp_key(node_id: str) -> None:
    """Delete stored X-MCP-Key for a specific node from OS keyring."""
    if not node_id:
        return
    _keyring_delete(mcp_keyring_key(node_id))
    _keyring_delete(f"mcp_api_key:{node_id}")


def load_mcp_nodes() -> Dict[str, Dict[str, Any]]:
    """Load locally registered mcpd node metadata from ~/.nodepick/config.json."""
    raw = load_config().get(MCP_NODES_KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def save_mcp_node(node_id: str, entry: Dict[str, Any]) -> None:
    """Persist metadata for a locally registered mcpd node."""
    config = load_config()
    nodes = dict(config.get(MCP_NODES_KEY) or {})
    nodes[node_id] = entry
    config[MCP_NODES_KEY] = nodes
    get_config_dir()
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    os.chmod(CONFIG_FILE, 0o600)


def remove_mcp_node(node_id: str) -> Optional[Dict[str, Any]]:
    """Remove metadata for a registered mcpd node and return the removed record."""
    config = load_config()
    nodes = dict(config.get(MCP_NODES_KEY) or {})
    removed = nodes.pop(node_id, None)
    if removed is not None:
        config[MCP_NODES_KEY] = nodes
        get_config_dir()
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
        os.chmod(CONFIG_FILE, 0o600)
    return removed


def get_api_key(override: Optional[str] = None) -> Optional[str]:
    if override:
        return override
    # 1. Environment variable
    env_key = os.getenv("NODEPICK_API_KEY")
    if env_key:
        return env_key
    # 2. OS keyring (set via 'np auth configure')
    return _keyring_get(KEYRING_API_KEY)


def get_base_url() -> str:
    if _base_url_override:
        return _base_url_override
    # 1. Environment variable
    env_url = os.getenv("NODEPICK_BASE_URL")
    if env_url:
        return env_url.rstrip("/")
    # 2. Config file
    return load_config().get("base_url", "https://api.nodepick.ai").rstrip("/")
