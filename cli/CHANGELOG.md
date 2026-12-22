# CHANGELOG.md

## [0.2.2] - 2026-12-19

### Added
- Added `np auth login` browser/device authentication flow (`POST /api/v1/auth/cli/start` and `/poll`) with automatic browser launch and OS keyring storage.
- Added `--free` flag to `np node create` (and `free=True` / `tier="free"` in Python SDK `node_create`) to provision a free starter node (2 vCPU, 2 GB RAM, 10 GB disk, 24h TTL) without requiring a credit card or static SSH key.
- Added top-level `np sh` command to automatically log in if needed, connect to an active node (or launch a free starter node), and drop directly into an SSH shell using a short-lived User CA certificate.
- Added `auth_cli_start()` and `auth_cli_poll()` to the Python SDK (`nodepick` v0.1.8).

## [0.2.1] - 2026-12-13

### Added
- Added `np ssh <node>` (and `np node ssh <node>`) to connect directly to compute nodes using a freshly minted short-lived OpenSSH user certificate from `POST /api/v1/nodes/{id}/ssh` with a local ephemeral Ed25519 keypair, alongside `-i / --identity` for static SSH keys.
- Added `NodePickClient.node_ssh_cert()` (`nodepick.node_ssh_cert`) in the Python SDK for `POST /api/v1/nodes/{id}/ssh`.

## [0.2.0] - 2026-11-14

### Added
- Added `np ai configure` to auto-detect installed AI agents (`antigravity`, `claude`, `codex`, `opencode`), install the bundled `nodepick` SSH-first operational skill (`SKILL.md`), and sync locally registered `mcpd` servers (`--agent`, `--skill`, `--mcp`, `--dry-run`, `--delete`).
- Added `np ai mcp add <node_id>` to capture and store per-node `X-MCP-Key` credentials in the OS keyring (`nodepick-cli` / `mcp_key:<node_id>`) via SSH (`sudo cat /usr/local/etc/mcpd.conf`) by default, `--from-ask` (masked prompt), `--from-stdin`, or `NODEPICK_MCP_KEY`.
- Added `np ai mcp list` and `np ai mcp remove` for inspecting and pruning locally registered `mcpd` nodes.
- Added automatic cleanup of per-node `X-MCP-Key` keyring secrets, `~/.nodepick/config.json` entries, and agent MCP configurations on `np node delete <node_id>`.

### Changed
- Removed all `mcpApiKey` lookups from `GET /api/v1/nodes/{id}` in both the CLI and Python SDK (`NodepickMCPClient` / `NodePickClient.mcp`).
- Renamed the MCP authentication header from `X-API-Key` to `X-MCP-Key` across all agent adapters and `NodepickMCPClient`.
- Updated default MCP endpoint derivation: `https://<public_ip>:8000` when a public IP is attached, and `https://<forward_host>:<3rd_port>` when using a private IP via host port forwards.
- Removed `np ai mcp configure` in favor of `np ai configure` and `np ai mcp add/list/remove`.

## [0.1.6] - 2026-11-04

### Changed
- Removed client-side VPC resolution loop (`resolve_vpc_id`) on node creation, VPC details retrieval (`vpc_get`), and VPC deletion (`vpc_delete`), eliminating redundant `GET /api/v1/networking` list requests.
- Node creation directly uses the specified VPC ID (e.g. `vpc-1009-xh9rdu` or UUID) to deploy nodes immediately, letting the backend API validate VPC ownership and provisioning criteria.
- Updated CLI `--vpc` option help to specify "VPC network ID to deploy node into".

## [0.1.5] - 2026-10-25

### Added
- Added `--disk` alias to `--storage` (`-s`) on `np node create`.

### Changed
- Confirmed and enforced GB specifications for both `memory` (min: 1 GB) and `storage` / `disk` (min: 10 GB) across SDK and CLI node creation, normalizing legacy byte/MB inputs to prevent sending out-of-scale integer values to the upstream API.
- Updated `np node get` table output to display memory and storage in GB.
- Required Node ID (UUID) for all node lifecycle and management operations (`get`, `delete`, `reboot`, `shutdown`, `boot`, `attach-ip`, `detach-ip`), eliminating accidental mutations caused by duplicate display names.
- Removed client-side node resolution loop (`resolve_node_id`), eliminating redundant `GET /api/v1/nodes` list requests prior to each node operation.
- Updated CLI argument help messages to explicitly specify `Node ID (UUID)`.

## [0.1.4] - 2026-10-08

### Added
- Added short option `-s` alias to `--storage` on `np node create`.
- Added `--region` (`-r`) option to `np node create` to specify the deployment region.
- Added `--host` option to `np node create` to deploy directly onto a specified compute Host ID.
- Added region validation against supported active regions for `np node create` and `np network create`.
- Added `np regions` command to list available compute regions.
- Added `np compute` top-level command for compute discovery with real-time pricing and consolidated RAM/Disk/CPU specs.
- Added `np --version` (`-v`) flag.
- Added `np ai mcp configure <agent> [nodes...]` command to configure MCP servers on AI agents (Antigravity, OpenCode).

### Changed
- Changed authentication command from `np auth save` to `np auth configure`.
- Replaced `np find` and `np node find` with top-level `np compute`.
- Removed NAT configuration options from `np network` commands (outbound NAT enabled upstream by default).
- Updated `--region` help message on `np node create` and `np network create` to "Target region or datacenter (e.g. us-west-1, fmt1)".
- Cleaned option type formatting in `np node create` help output (removed redundant `[x>=...]` range tags).

## [0.1.0] - 2026-07-31

### Added
- Created `np` CLI tool in `cli/` using Typer and Rich.
- Added commands: `list`, `create`, `get`, `delete`, `shutdown`, `reboot`.

