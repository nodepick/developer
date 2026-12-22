# nodepick.ai CLI (`np`)

`np` is a command-line interface tool built with Python for managing Compute nodes.

## Installation

### Recommended Method using Shell Installer (`curl`)

```bash
# Install using auto-detection (uv -> pipx -> pip)
curl -sSL https://raw.githubusercontent.com/nodepick/developer/main/cli/install.sh | bash

# Install latest from a local Git repo
curl -sSL https://raw.githubusercontent.com/nodepick/developer/main/cli/install.sh | bash -s -- --mode git
```

### Recommended Method using (`uv`)

Using [`uv`](https://github.com/astral-sh/uv) is the recommended way to install and manage the `np` CLI tool globally in an isolated environment:

```bash
# Install published package from PyPI
uv tool install nodepick-cli

# Or install from inside the cli directory:
uv tool install -e . --with ../sdk/python

# Or re-install
uv tool install -e . --with ../sdk/python --reinstall
```

### `pip` Method

Installing published package from PyPI:

```bash
pip install nodepick-cli
```

When installing from a local git repository, first install the local `nodepick` SDK dependency before installing `nodepick-cli`:

```bash
# Install from the "cli" folder using pip:
pip install -e ../sdk/python .
```


## Reference

Check the official [`Documentation`](https://docs.nodepick.ai/cli-reference/overview) for the comprehensive reference guide.


### Basic Usage

```bash
# Instant shell: auto-authenticates in your browser, provisions a free node if needed, and connects via SSH
np sh

# Create a free-tier starter node (2 vCPU, 2 GB RAM, 10 GB disk, 24h TTL; no card or SSH key required)
np node create --free

# Check version
np --version

# List available regions
np regions

# Deploy a compute node in a specific region
np node create --name dev-node --region us-west-1

# List compute nodes
np node list

# Connect over SSH using a freshly minted short-lived SSH certificate (no static SSH key required)
np ssh <node_id_or_name>

# Run a single remote command via short-lived SSH certificate
np ssh <node_id_or_name> -- uptime

# Connect using an explicit local static SSH key instead of a certificate
np ssh <node_id_or_name> -i ~/.ssh/id_ed25519
```

### Authentication

```bash
# Log in via your browser (opens /cli-auth and stores a developer API key in OS keyring)
np auth login

# Or manually configure an API key (and optional base URL) in OS keyring
np auth configure

# Test API authentication status & organization details
np auth test

# Clear stored API key from OS keyring
np auth clear
```

### AI Agent Integration

```bash
# Auto-detect installed agents (antigravity, claude, codex, opencode),
# install the nodepick SSH/CLI skill, and sync any saved mcpd nodes
np ai configure

# Limit np ai configure to only the skill or only MCP entries, or preview changes
np ai configure --skill
np ai configure --mcp --agent claude --agent codex
np ai configure --dry-run

# Remove nodepick AI configuration (--skill / --mcp can scope removal)
np ai configure --delete

# Register optional post-creation mcpd for a node:
# reads X-MCP-Key over SSH by default, or uses --from-ask / --from-stdin
np ai mcp add <node_id>
np ai mcp add <node_id> --from-ask
cat key.txt | np ai mcp add <node_id> --from-stdin --insecure

# List or remove locally stored mcpd credentials
np ai mcp list
np ai mcp remove <node_id>
np ai mcp remove --all
```
