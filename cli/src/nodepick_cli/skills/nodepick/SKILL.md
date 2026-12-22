---
name: nodepick
description: >-
  Manage Nodepick Cloud Linux nodes via the `np` CLI and SSH. Use when creating,
  inspecting, connecting to, configuring networking/IPs on, running remote commands on,
  setting up a dev environment, installing a desktop/GUI (XFCE/XRDP) or AI agent CLI
  tools/harnesses (Claude, OpenCode, Codex, Antigravity) on, or deleting compute nodes
  on nodepick.ai.
---

# Nodepick CLI & SSH Node Operations

Use the `np` CLI to provision and manage Nodepick Linux MicroVMs, and use **SSH** as the primary harness interface for running commands, transferring files, and managing workloads inside nodes.

## 1. Prerequisites & Identity

Check authentication before provisioning:

```bash
np auth test        # Verify API key and active organization
```

If not logged in, authenticate via browser:

```bash
np auth login       # Opens browser to approve CLI login and saves key in OS keyring
```

Static SSH keys are **optional** (`np ssh <node>` and `np sh` mint short-lived User CA certificates automatically). If you still want a static key injected into new nodes:

```bash
np ssh add --name default --file ~/.ssh/id_ed25519.pub
```

## 2. Node Lifecycle (Always Use Node ID UUID)

Display names are non-unique. Always use the **Node ID (UUID)** for lifecycle and inspection commands, and pass `-f json` when parsing output programmatically:

```bash
np sh                                                         # Instant shell (auto-login + free node if needed)
np node create                                                # Create a compute node (auto-uses free compute up to 2 vCPU, 2 GB RAM, 10 GB disk)
np regions
np compute --region us-west-1 --format json
np node create --name dev --region us-west-1 --memory 4 --disk 20
np node list -f json
np node get <node_id> -f json
np ssh <node_id> -- "<command>"                               # Run remote command via short-lived SSH cert
np node attach-ip <node_id>
np node detach-ip <node_id>
np node shutdown <node_id>
np node boot <node_id>
np node reboot <node_id>
np node delete <node_id>
```

Note that `np node create` specifies `--memory` and `--disk` (`--storage`) in **GB**.

## 3. Primary Node Control: SSH

Inspect connection parameters from `np node get <node_id> -f json` (`connect.ssh` and `connect.publicIp`).

Run remote commands non-interactively so SSH never blocks on host-key prompts or stdin:

```bash
ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -p <port> <user>@<host> "<command>"
```

Transfer files and forward ports over the same SSH channel:

```bash
scp -P <port> ./local-file <user>@<host>:/tmp/
rsync -az -e "ssh -p <port>" ./project/ <user>@<host>:~/project/
ssh -N -L 8080:127.0.0.1:8080 -p <port> <user>@<host>
```

## 4. Desktop (GUI / XFCE), Dev Environment & AI Agent Harness Installation

Use this section when the user asks to **setup a dev environment** (or "set up a development environment"), **install a desktop**, **install a GUI**, **install XFCE**, **install an AI agent**, **install an agent harness**, or **install agent CLI tools** on a node.

### Dev Environment & Desktop / GUI Installation (Git + Firefox + XFCE + XRDP)

When the user asks to **setup a dev environment**, always:
1. Install the `git` and `firefox` packages **as `root`** (or via `sudo` over SSH).
2. Set the `nodepick` user's password to a random 8-character string **as `root`** using `chpasswd` (needed for XRDP / desktop login) and report it to the user without writing it to any file.

When the user also asks to **install a desktop**, **install a GUI**, **install XFCE**, **setup a dev environment**, or set up remote desktop (XRDP) on a node, install the XFCE, XRDP, and Firefox packages **as `root`**:

```bash
# Desktop / GUI & Dev Environment (Git + XFCE + XRDP + Firefox) packages (as root)
apt install git xfce4 xrdp xfce4-terminal dbus-x11 firefox

# Set random 8-character password for nodepick user (as root via chpasswd)
NODEPICK_PASS=$(tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 8)
echo "nodepick:${NODEPICK_PASS}" | chpasswd
```

Example over SSH (non-interactive as `root` via `sudo`):

```bash
ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -p <port> nodepick@<host> \
  'sudo apt-get update && sudo DEBIAN_FRONTEND=noninteractive apt install -y git firefox xfce4 xrdp xfce4-terminal dbus-x11 && PASS=$(tr -dc "A-Za-z0-9" < /dev/urandom | head -c 8) && echo "nodepick:${PASS}" | sudo chpasswd && echo "nodepick password: ${PASS}"'
```

### AI Agent / Agent CLI Tools Installation

When the user asks to **setup a dev environment**, **install an AI agent**, **install an agent harness**, or **install agent CLI tools** (Claude Code, OpenCode, Codex, or Antigravity) on a node, run the installer over SSH **as the `nodepick` user — NOT as `root` (do not use `sudo`)**:

```bash
# Claude Code (run as nodepick user, NOT root)
curl -fsSL https://claude.ai/install.sh | bash

# OpenCode (run as nodepick user, NOT root)
curl -fsSL https://opencode.ai/v2/install | bash

# Codex (run as nodepick user, NOT root)
curl -fsSL https://chatgpt.com/codex/install.sh | CODEX_NON_INTERACTIVE=1 bash

# Antigravity CLI (run as nodepick user, NOT root)
curl -fsSL https://antigravity.google/cli/install.sh | bash
```

Example over SSH as `nodepick`:

```bash
ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -p <port> nodepick@<host> \
  'curl -fsSL https://claude.ai/install.sh | bash'
```

## 5. Optional `mcpd` Integration

`mcpd` is not pre-installed on nodes. If a user installs `mcpd` on a node and needs MCP tool access in their AI agent:

```bash
np ai mcp add <node_id>
np ai mcp list
```

- Nodes with an attached public IP serve `mcpd` on port `8000` (`https://<public_ip>:8000`).
- Private-IP nodes use the compute host's 3rd forwarded port (`https://<forward_host>:<port>`).
- Per-node `X-MCP-Key` secrets are stored in the OS keyring (`nodepick-cli`), never printed in output.

## 6. Safety & Cost Hygiene

- Never echo, log, or commit `NODEPICK_API_KEY` or `X-MCP-Key` values.
