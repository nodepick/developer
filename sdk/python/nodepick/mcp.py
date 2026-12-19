import ssl
import logging
import httpx
from typing import Optional, List, Dict, Any
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from .client import _async_log_request, _async_log_response

def create_pq_ssl_context() -> ssl.SSLContext:
    """Create a client-side SSLContext enforcing TLS 1.3 and Post-Quantum hybrid groups."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    
    pq_groups = ["x25519_mlkem768", "X25519MLKEM768", "x25519_kyber768"]
    for group in pq_groups:
        try:
            ctx.set_groups([group])
            break
        except Exception:
            continue
    return ctx

def _unwrap_connect(node_details: Optional[Dict[str, Any]]) -> tuple[Dict[str, Any], Dict[str, Any]]:
    details = node_details or {}
    connect = details.get("connect") or {}
    if not connect and isinstance(details.get("vm"), dict):
        connect = details["vm"].get("connect") or {}
    return details, connect


def _parse_forward_entry(entry: str) -> Optional[tuple[str, int, str, int]]:
    """Parse `<fwd_host>:<ext_port>:<guest_ip>:<guest_port>` forward strings."""
    if not isinstance(entry, str) or not entry.strip():
        return None
    parts = entry.strip().rsplit(":", 3)
    if len(parts) != 4:
        return None
    fwd_host, ext_port_str, guest_ip, guest_port_str = parts
    try:
        return fwd_host.strip("[]"), int(ext_port_str), guest_ip, int(guest_port_str)
    except ValueError:
        return None


def resolve_mcp_url(
    node_details: Optional[Dict[str, Any]] = None,
    url: Optional[str] = None,
    port: Optional[int] = None,
) -> Optional[str]:
    """Derive a node's MCP URL from overrides, public IP, or host port forwards.

    Priority:
    1. Explicit `url` override.
    2. Public IP (`publicIp` / `publicIpv6`) -> `https://<public_ip>:<port or 8000>`.
    3. Private IP via host forwards -> 3rd forward entry (or `:8000` guest port mapping)
       as `https://<fwd_host>:<port or ext_port>`.
    4. `connect.mcpUrl` / `mcpUrl` fallback when neither public IP nor forwards exist.
    """
    if url:
        return url.strip().rstrip("/")

    details, connect = _unwrap_connect(node_details)

    public_v4 = connect.get("publicIp") or details.get("publicIp") or details.get("public_ip")
    if isinstance(public_v4, str):
        public_v4 = public_v4.strip()
    if public_v4 and public_v4.upper() != "N/A":
        clean_v4 = public_v4.split("/")[0].strip()
        target_port = port if port is not None else 8000
        return f"https://{clean_v4}:{target_port}"

    public_v6 = (
        connect.get("publicIpv6")
        or connect.get("ipv6")
        or details.get("publicIpv6")
        or details.get("ipv6")
    )
    if isinstance(public_v6, str):
        public_v6 = public_v6.strip()
    if public_v6 and public_v6.upper() != "N/A":
        clean_v6 = public_v6.split("/")[0].strip().strip("[]")
        target_port = port if port is not None else 8000
        return f"https://[{clean_v6}]:{target_port}"

    forwards = connect.get("forwards") or details.get("forwards") or []
    if isinstance(forwards, list) and forwards:
        selected = None
        if len(forwards) >= 3:
            selected = _parse_forward_entry(forwards[2])
        if selected is None:
            for item in forwards:
                parsed = _parse_forward_entry(item)
                if parsed and parsed[3] == 8000:
                    selected = parsed
                    break
        if selected is not None:
            fwd_host, ext_port, _, _ = selected
            target_port = port if port is not None else ext_port
            return f"https://{fwd_host}:{target_port}"

    fallback_url = connect.get("mcpUrl") or details.get("mcpUrl") or details.get("nmcpUrl")
    if isinstance(fallback_url, str) and fallback_url.strip():
        return fallback_url.strip().rstrip("/")

    return None


class NodepickMCPClient:
    def __init__(
        self,
        node_details: Optional[Dict[str, Any]] = None,
        url: Optional[str] = None,
        mcp_key: Optional[str] = None,
        port: Optional[int] = None,
    ):
        self.url = resolve_mcp_url(node_details=node_details, url=url, port=port)
        self.mcp_key = mcp_key.strip() if isinstance(mcp_key, str) else mcp_key
        if not self.url:
            raise ValueError(
                "Could not determine a valid MCP endpoint URL from arguments or node details."
            )
        if not self.mcp_key:
            raise ValueError(
                "An explicit 'mcp_key' (X-MCP-Key) is required; GET node details no longer returns MCP keys."
            )

    @property
    def api_key(self) -> Optional[str]:
        return self.mcp_key

    def _get_headers(self) -> Dict[str, str]:
        headers = {}
        if self.mcp_key:
            headers["X-MCP-Key"] = self.mcp_key
            headers["Authorization"] = f"Bearer {self.mcp_key}"
        return headers



    async def list_tools(self) -> List[Dict[str, Any]]:
        """List all available tools exposed by the VM's MCP server."""
        ssl_ctx = create_pq_ssl_context()
        headers = self._get_headers()
        
        async with httpx.AsyncClient(
            headers=headers,
            verify=ssl_ctx,
            event_hooks={
                "request": [_async_log_request],
                "response": [_async_log_response],
            }
        ) as http_client:
            async with streamable_http_client(self.url, http_client=http_client) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools_result = await session.list_tools()
                    
                    tools_list = []
                    for tool in tools_result.tools:
                        tools_list.append({
                            "name": tool.name,
                            "description": tool.description,
                            "input_schema": tool.input_schema,
                        })
                    return tools_list

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Call a specific MCP tool on the guest VM."""
        ssl_ctx = create_pq_ssl_context()
        headers = self._get_headers()
        
        async with httpx.AsyncClient(
            headers=headers,
            verify=ssl_ctx,
            event_hooks={
                "request": [_async_log_request],
                "response": [_async_log_response],
            }
        ) as http_client:

            async with streamable_http_client(self.url, http_client=http_client) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool(tool_name, arguments)
                    
                    content_list = []
                    for content in result.content:
                        content_dict = {"type": content.type}
                        if content.type == "text":
                            content_dict["text"] = content.text
                        elif content.type == "image":
                            content_dict["data"] = content.data
                            content_dict["mime_type"] = content.mime_type
                        content_list.append(content_dict)
                        
                    return {
                        "is_error": result.isError,
                        "content": content_list
                    }

