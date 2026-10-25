# CHANGELOG.md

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

