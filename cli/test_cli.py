import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from typer.testing import CliRunner
from nodepick_cli.main import app
from nodepick_cli import __version__

runner = CliRunner()

class TestCliCommands(unittest.TestCase):
    def test_help(self):
        result = runner.invoke(app, ["--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("Nodepick CLI", result.output)
        self.assertIn("node", result.output)
        self.assertIn("auth", result.output)

    def test_version(self):
        result = runner.invoke(app, ["--version"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn(f"nodepick CLI version {__version__}", result.output)

    def test_version_short(self):
        result = runner.invoke(app, ["-v"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn(f"nodepick CLI version {__version__}", result.output)

    def test_node_help(self):
        result = runner.invoke(app, ["node", "--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("Manage Compute Nodes", result.output)

        res_create = runner.invoke(app, ["node", "create", "--help"], env={"COLUMNS": "160"})
        self.assertEqual(res_create.exit_code, 0)
        self.assertIn("-s", res_create.output)
        self.assertIn("--storage", res_create.output)
        self.assertIn("Target region or datacenter (e.g. us-west-1, fmt1)", res_create.output)
        self.assertIn("Number of vCPUs (default: 1, up to 2 on free compute)", res_create.output)
        self.assertIn("Memory size in GB (default: 1, up to 2 on free compute)", res_create.output)
        self.assertIn("Disk storage in GB (min: 10) [default: 10]", res_create.output)
        self.assertNotIn("--free", res_create.output)
        self.assertNotIn("[x>=1]", res_create.output)
        self.assertNotIn("[x>=10]", res_create.output)

    def test_node_get_help(self):
        result = runner.invoke(app, ["node", "get", "--help"], env={"COLUMNS": "160"})
        self.assertEqual(result.exit_code, 0)
        self.assertIn("Get details of a specific node", result.output)
        self.assertIn("Node ID (UUID)", result.output)

        res_del = runner.invoke(app, ["node", "delete", "--help"], env={"COLUMNS": "160"})
        self.assertEqual(res_del.exit_code, 0)
        self.assertIn("Node ID (UUID) to delete", res_del.output)

        res_boot = runner.invoke(app, ["node", "boot", "--help"], env={"COLUMNS": "160"})
        self.assertEqual(res_boot.exit_code, 0)
        self.assertIn("Node ID (UUID) to boot", res_boot.output)

        res_reboot = runner.invoke(app, ["node", "reboot", "--help"], env={"COLUMNS": "160"})
        self.assertEqual(res_reboot.exit_code, 0)
        self.assertIn("Node ID (UUID) to reboot", res_reboot.output)

        res_shut = runner.invoke(app, ["node", "shutdown", "--help"], env={"COLUMNS": "160"})
        self.assertEqual(res_shut.exit_code, 0)
        self.assertIn("Node ID (UUID) to shut down", res_shut.output)

    def test_node_delete_not_found(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.node_delete.side_effect = ValueError("Node not found: 'node-999'")
        with patch("nodepick_cli.commands.node.get_client", return_value=mock_client):
            result = runner.invoke(app, ["node", "delete", "node-999"])
            self.assertEqual(result.exit_code, 1)
            self.assertIn("Node not found", result.output)

    def test_ssh_help(self):
        result = runner.invoke(app, ["ssh", "--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("Manage developer SSH public keys", result.output)

    def test_ssh_add_help(self):
        result = runner.invoke(app, ["ssh", "add", "--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("Add an SSH public key", result.output)

    def test_auth_help(self):
        result = runner.invoke(app, ["auth", "--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("configure", result.output)
        self.assertIn("clear", result.output)
        self.assertIn("test", result.output)

    def test_auth_configure_help(self):
        result = runner.invoke(app, ["auth", "configure", "--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("API key", result.output)

    def test_auth_clear_help(self):
        result = runner.invoke(app, ["auth", "clear", "--help"])
        self.assertEqual(result.exit_code, 0)

    def test_auth_test_help(self):
        result = runner.invoke(app, ["auth", "test", "--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("Test API access", result.output)

    def test_auth_test_success(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.get_me.return_value = {
            "user": {"id": "user-123", "email": "anil@nodepick.ai"},
            "org": {"id": "org-456", "name": "anilj's Org"}
        }
        with patch("nodepick_cli.auth.login._get_api_key_with_source", return_value=("test-key", "env var")), \
             patch("nodepick_cli.auth.login.get_base_url", return_value="https://api.nodepick.ai"), \
             patch("nodepick.NodePickClient", return_value=mock_client):
            result = runner.invoke(app, ["auth", "test"])
            self.assertEqual(result.exit_code, 0)
            self.assertIn("API access OK", result.output)
            self.assertIn("API URL: https://api.nodepick.ai", result.output)
            self.assertIn("User: user-123", result.output)
            self.assertIn("Organization: org-456", result.output)

    def test_auth_configure_no_api_key_flag(self):
        result = runner.invoke(app, ["auth", "configure", "--api-key", "secret123"])
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("No such option", result.output)

    def _fake_keyring_patches(self, store: dict):
        from unittest.mock import patch

        def fake_set(service, key, val):
            store[(service, key)] = val

        def fake_get(service, key):
            return store.get((service, key))

        def fake_del(service, key):
            store.pop((service, key), None)

        return (
            patch("keyring.set_password", side_effect=fake_set),
            patch("keyring.get_password", side_effect=fake_get),
            patch("keyring.delete_password", side_effect=fake_del),
        )

    def test_ai_help(self):
        result = runner.invoke(app, ["--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("[BETA]", result.output)
        self.assertIn("ai", result.output)

        ai_result = runner.invoke(app, ["ai", "--help"])
        self.assertEqual(ai_result.exit_code, 0)
        self.assertIn("configure", ai_result.output)
        self.assertIn("mcp", ai_result.output)

    def test_ai_mcp_help(self):
        result = runner.invoke(app, ["ai", "mcp", "--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("add", result.output)
        self.assertIn("list", result.output)
        self.assertIn("remove", result.output)
        self.assertNotIn("configure", result.output)

    def test_ai_configure_auto_detects_installed_agents_and_dedups_skills(self):
        from unittest.mock import patch
        import tempfile
        import nodepick_cli.core.config as cfg_mod

        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            # Pretend antigravity, codex, and opencode are installed (not claude)
            (tmppath / ".gemini" / "config").mkdir(parents=True)
            (tmppath / ".codex").mkdir(parents=True)
            (tmppath / ".config" / "opencode").mkdir(parents=True)

            kr_store = {}
            p1, p2, p3 = self._fake_keyring_patches(kr_store)
            with p1, p2, p3, \
                 patch.object(cfg_mod, "CONFIG_DIR", tmppath / ".nodepick"), \
                 patch.object(cfg_mod, "CONFIG_FILE", tmppath / ".nodepick" / "config.json"), \
                 patch("pathlib.Path.home", return_value=tmppath), \
                 patch("shutil.which", return_value=None):
                result = runner.invoke(app, ["ai", "configure"])
                self.assertEqual(result.exit_code, 0)
                self.assertIn("antigravity, codex, opencode", result.output)

                agy_skill = tmppath / ".gemini" / "config" / "skills" / "nodepick" / "SKILL.md"
                shared_skill = tmppath / ".agents" / "skills" / "nodepick" / "SKILL.md"
                claude_skill = tmppath / ".claude" / "skills" / "nodepick" / "SKILL.md"
                self.assertTrue(agy_skill.exists())
                self.assertTrue(shared_skill.exists())
                self.assertFalse(claude_skill.exists())
                skill_text = agy_skill.read_text(encoding="utf-8")
                self.assertIn("name: nodepick", skill_text)
                self.assertIn("BatchMode=yes", skill_text)
                self.assertIn("setup a dev environment", skill_text)
                self.assertIn("apt install git xfce4 xrdp xfce4-terminal dbus-x11 firefox", skill_text)
                self.assertIn("head -c 8", skill_text)
                self.assertIn("chpasswd", skill_text)
                self.assertIn("apt install -y git firefox xfce4 xrdp xfce4-terminal dbus-x11", skill_text)
                self.assertIn("curl -fsSL https://claude.ai/install.sh | bash", skill_text)
                self.assertIn("curl -fsSL https://opencode.ai/v2/install | bash", skill_text)
                self.assertIn("curl -fsSL https://chatgpt.com/codex/install.sh | CODEX_NON_INTERACTIVE=1 bash", skill_text)
                self.assertIn("curl -fsSL https://antigravity.google/cli/install.sh | bash", skill_text)

    def test_ai_configure_explicit_agent_and_delete_preserves_unrelated_mcp(self):
        from unittest.mock import patch
        import tempfile
        import json
        import tomlkit
        import nodepick_cli.core.config as cfg_mod

        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            # Pre-existing unrelated MCP servers for antigravity, claude, codex
            agy_cfg = tmppath / ".gemini" / "config" / "mcp_config.json"
            agy_cfg.parent.mkdir(parents=True, exist_ok=True)
            agy_cfg.write_text(json.dumps({"mcpServers": {"github": {"url": "https://gh.local"}}}))

            claude_cfg = tmppath / ".claude.json"
            claude_cfg.write_text(json.dumps({"mcpServers": {"postgres": {"url": "https://pg.local"}}}))

            codex_cfg = tmppath / ".codex" / "config.toml"
            codex_cfg.parent.mkdir(parents=True, exist_ok=True)
            codex_cfg.write_text("# user comment\nmodel = 'gpt-5'\n\n[mcp_servers.other]\nurl = 'https://other.local'\n")

            np_dir = tmppath / ".nodepick"
            np_dir.mkdir(parents=True, exist_ok=True)
            (np_dir / "config.json").write_text(json.dumps({
                "mcp_nodes": {
                    "node-uuid-1": {
                        "name": "dev-vm",
                        "server_name": "dev-vm",
                        "url": "https://203.0.113.10:8000",
                        "insecure": False,
                    }
                }
            }))

            kr_store = {("nodepick-cli", "mcp_key:node-uuid-1"): "secret-mcp-key-1"}
            p1, p2, p3 = self._fake_keyring_patches(kr_store)
            with p1, p2, p3, \
                 patch.object(cfg_mod, "CONFIG_DIR", np_dir), \
                 patch.object(cfg_mod, "CONFIG_FILE", np_dir / "config.json"), \
                 patch("pathlib.Path.home", return_value=tmppath), \
                 patch("shutil.which", return_value=None):
                res = runner.invoke(app, ["ai", "configure", "--agent", "antigravity", "--agent", "claude", "--agent", "codex"])
                self.assertEqual(res.exit_code, 0)

                # Verify X-MCP-Key synced alongside unrelated servers
                agy_data = json.loads(agy_cfg.read_text())
                self.assertIn("github", agy_data["mcpServers"])
                self.assertEqual(agy_data["mcpServers"]["dev-vm"]["headers"]["X-MCP-Key"], "secret-mcp-key-1")
                self.assertFalse((tmppath / ".gemini" / "settings.json").exists())
                self.assertFalse((tmppath / ".gemini" / "antigravity-cli" / "settings.json").exists())

                claude_data = json.loads(claude_cfg.read_text())
                self.assertIn("postgres", claude_data["mcpServers"])
                self.assertEqual(claude_data["mcpServers"]["dev-vm"]["headers"]["X-MCP-Key"], "secret-mcp-key-1")

                codex_raw = codex_cfg.read_text()
                self.assertIn("# user comment", codex_raw)
                codex_doc = tomlkit.parse(codex_raw)
                self.assertIn("other", codex_doc["mcp_servers"])
                self.assertEqual(codex_doc["mcp_servers"]["dev-vm"]["http_headers"]["X-MCP-Key"], "secret-mcp-key-1")

                # Delete via np ai configure --delete must NOT clobber unrelated MCP servers
                del_res = runner.invoke(app, ["ai", "configure", "-a", "antigravity", "-a", "claude", "-a", "codex", "--delete"])
                self.assertEqual(del_res.exit_code, 0)
                self.assertFalse((tmppath / ".claude" / "skills" / "nodepick" / "SKILL.md").exists())
                self.assertIn("github", json.loads(agy_cfg.read_text())["mcpServers"])
                self.assertNotIn("dev-vm", json.loads(agy_cfg.read_text())["mcpServers"])
                self.assertIn("postgres", json.loads(claude_cfg.read_text())["mcpServers"])
                self.assertNotIn("dev-vm", json.loads(claude_cfg.read_text())["mcpServers"])
                codex_after = tomlkit.parse(codex_cfg.read_text())
                self.assertIn("other", codex_after["mcp_servers"])
                self.assertNotIn("dev-vm", codex_after["mcp_servers"])

    def test_ai_mcp_add_public_and_private_ip_and_ssh_and_per_node_keyring(self):
        from unittest.mock import patch, MagicMock
        import tempfile
        import json
        import nodepick_cli.core.config as cfg_mod

        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            (tmppath / ".config" / "opencode").mkdir(parents=True)
            (tmppath / ".codex").mkdir(parents=True)
            np_dir = tmppath / ".nodepick"

            mock_client = MagicMock()

            def details_side_effect(nid):
                if nid == "uuid-pub":
                    return {
                        "display_name": "shared-name",
                        "connect": {
                            "publicIp": "203.0.113.55",
                            "forwards": [
                                "fmt1-sr3.entic.net:10010:10.0.0.3:22",
                                "fmt1-sr3.entic.net:10011:10.0.0.3:443",
                                "fmt1-sr3.entic.net:10012:10.0.0.3:8000",
                            ],
                        },
                    }
                return {
                    "display_name": "shared-name",
                    "connect": {
                        "ssh": {"command": "ssh nodepick@fmt1-sr3.entic.net -p 10020"},
                        "forwards": [
                            "fmt1-sr3.entic.net:10020:10.0.0.4:22",
                            "fmt1-sr3.entic.net:10021:10.0.0.4:443",
                            "fmt1-sr3.entic.net:10022:10.0.0.4:8000",
                        ],
                    },
                }

            mock_client.node_get_details.side_effect = details_side_effect
            mock_ssh_proc = MagicMock(
                returncode=0,
                stdout='[auth]\napi_key = "ssh-extracted-secret-key"\n',
                stderr="",
            )

            kr_store = {}
            p1, p2, p3 = self._fake_keyring_patches(kr_store)
            with p1, p2, p3, \
                 patch.object(cfg_mod, "CONFIG_DIR", np_dir), \
                 patch.object(cfg_mod, "CONFIG_FILE", np_dir / "config.json"), \
                 patch("pathlib.Path.home", return_value=tmppath), \
                 patch("shutil.which", return_value=None), \
                 patch("nodepick_cli.commands.ai.get_client", return_value=mock_client), \
                 patch("subprocess.run", return_value=mock_ssh_proc) as mock_run:

                # 1. Public IP node via stdin -> port 8000
                res1 = runner.invoke(
                    app,
                    ["ai", "mcp", "add", "uuid-pub", "--from-stdin"],
                    input="pub-secret-key\n",
                )
                self.assertEqual(res1.exit_code, 0)
                self.assertIn("https://203.0.113.55:8000", res1.output)

                # 2. Private IP node via default SSH -> 3rd forward port 10022 & collision disambiguation
                res2 = runner.invoke(
                    app,
                    ["ai", "mcp", "add", "uuid-priv"],
                )
                self.assertEqual(res2.exit_code, 0)
                self.assertIn("https://fmt1-sr3.entic.net:10022", res2.output)
                self.assertNotIn("ssh-extracted-secret-key", res2.output)

                # Verify SSH invocation ran sudo cat /usr/local/etc/mcpd.conf
                ssh_argv = mock_run.call_args[0][0]
                self.assertIn("sudo cat /usr/local/etc/mcpd.conf", ssh_argv)

                # Verify per-node OS keyring isolation
                self.assertEqual(kr_store[("nodepick-cli", "mcp_key:uuid-pub")], "pub-secret-key")
                self.assertEqual(kr_store[("nodepick-cli", "mcp_key:uuid-priv")], "ssh-extracted-secret-key")

                # Verify OpenCode config uses oauth:false, X-MCP-Key, and disambiguated names
                oc_cfg = json.loads((tmppath / ".config" / "opencode" / "opencode.json").read_text())
                servers = oc_cfg["mcp"]["servers"]
                self.assertIn("shared-name-uuid-pub", servers)
                self.assertIn("shared-name-uuid-pri", servers)
                self.assertNotIn("shared-name", servers)
                self.assertFalse(servers["shared-name-uuid-pub"]["oauth"])
                self.assertEqual(servers["shared-name-uuid-pub"]["headers"]["X-MCP-Key"], "pub-secret-key")
                self.assertEqual(servers["shared-name-uuid-pri"]["headers"]["X-MCP-Key"], "ssh-extracted-secret-key")

                # Verify np ai mcp list -f json
                list_res = runner.invoke(app, ["ai", "mcp", "list", "-f", "json"])
                self.assertEqual(list_res.exit_code, 0)
                listed = json.loads(list_res.output)
                self.assertEqual(len(listed), 2)
                self.assertTrue(all(item["key_stored"] for item in listed))

                # Deleting uuid-pub via np node delete cleans up ONLY uuid-pub keyring + config + agent entries
                mock_client.node_delete.return_value = {"status": "deleted"}
                with patch("nodepick_cli.commands.node.get_client", return_value=mock_client):
                    del_node_res = runner.invoke(app, ["node", "delete", "uuid-pub"])
                    self.assertEqual(del_node_res.exit_code, 0)

                self.assertNotIn(("nodepick-cli", "mcp_key:uuid-pub"), kr_store)
                self.assertEqual(kr_store[("nodepick-cli", "mcp_key:uuid-priv")], "ssh-extracted-secret-key")
                oc_after = json.loads((tmppath / ".config" / "opencode" / "opencode.json").read_text())["mcp"]["servers"]
                self.assertNotIn("shared-name-uuid-pub", oc_after)
                self.assertIn("shared-name-uuid-pri", oc_after)

    def test_ai_unsupported_agent_and_insecure_antigravity_add(self):
        from unittest.mock import patch, MagicMock
        import tempfile
        import json
        import nodepick_cli.core.config as cfg_mod

        bad_cfg = runner.invoke(app, ["ai", "configure", "--agent", "unsupported-agent"])
        self.assertEqual(bad_cfg.exit_code, 1)
        self.assertIn("Unsupported agent", bad_cfg.output)

        bad_add = runner.invoke(app, ["ai", "mcp", "add", "uuid-1", "--agent", "unsupported-agent"])
        self.assertEqual(bad_add.exit_code, 1)
        self.assertIn("Unsupported agent", bad_add.output)

        bad_combo = runner.invoke(app, ["ai", "mcp", "add", "uuid-1", "--from-stdin", "--from-ask"])
        self.assertEqual(bad_combo.exit_code, 1)
        self.assertIn("Cannot combine --from-stdin and --from-ask", bad_combo.output)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            np_dir = tmppath / ".nodepick"
            mock_client = MagicMock()
            mock_client.node_get_details.side_effect = lambda nid: {
                "display_name": "ask-node" if nid == "uuid-ask" else "dev",
                "connect": {"publicIp": "203.0.113.99"},
            }
            kr_store = {}
            p1, p2, p3 = self._fake_keyring_patches(kr_store)
            with p1, p2, p3, \
                 patch.object(cfg_mod, "CONFIG_DIR", np_dir), \
                 patch.object(cfg_mod, "CONFIG_FILE", np_dir / "config.json"), \
                 patch("pathlib.Path.home", return_value=tmppath), \
                 patch("shutil.which", return_value=None), \
                 patch("nodepick_cli.commands.ai.get_client", return_value=mock_client):
                ask_res = runner.invoke(
                    app,
                    ["ai", "mcp", "add", "uuid-ask", "--agent", "antigravity", "--from-ask"],
                    input="asked-mcp-key\n",
                )
                self.assertEqual(ask_res.exit_code, 0)
                self.assertEqual(kr_store[("nodepick-cli", "mcp_key:uuid-ask")], "asked-mcp-key")
                self.assertNotIn("asked-mcp-key", ask_res.output)

                with patch.dict("os.environ", {"NODEPICK_MCP_KEY": "env-mcp-key"}):
                    res = runner.invoke(app, ["ai", "mcp", "add", "uuid-1", "--agent", "antigravity", "--insecure"])
                    self.assertEqual(res.exit_code, 0)
                    mcp_cfg = json.loads((tmppath / ".gemini" / "config" / "mcp_config.json").read_text())
                    self.assertEqual(mcp_cfg["mcpServers"]["dev"]["url"], "https://203.0.113.99:8000")
                    self.assertEqual(mcp_cfg["mcpServers"]["dev"]["headers"]["X-MCP-Key"], "env-mcp-key")
                    self.assertTrue(mcp_cfg["mcpServers"]["dev"]["insecure"])

    def test_ai_configure_dry_run_skill_mcp_remove_and_opencode_jsonc(self):
        from unittest.mock import patch, MagicMock
        import tempfile
        import json
        import nodepick_cli.core.config as cfg_mod

        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            oc_dir = tmppath / ".config" / "opencode"
            oc_dir.mkdir(parents=True)
            jsonc_file = oc_dir / "opencode.jsonc"
            jsonc_file.write_text('// opencode settings\n{\n  "model": "claude-sonnet"\n}\n')
            np_dir = tmppath / ".nodepick"

            mock_client = MagicMock()
            mock_client.node_get_details.return_value = {
                "display_name": "worker-1",
                "connect": {"publicIpv6": "2001:db8::1/64"},
            }

            kr_store = {}
            p1, p2, p3 = self._fake_keyring_patches(kr_store)
            with p1, p2, p3, \
                 patch.object(cfg_mod, "CONFIG_DIR", np_dir), \
                 patch.object(cfg_mod, "CONFIG_FILE", np_dir / "config.json"), \
                 patch("pathlib.Path.home", return_value=tmppath), \
                 patch("shutil.which", return_value=None), \
                 patch("nodepick_cli.commands.ai.get_client", return_value=mock_client):

                # 1. Dry-run writes nothing
                dry_res = runner.invoke(app, ["ai", "configure", "--dry-run"])
                self.assertEqual(dry_res.exit_code, 0)
                self.assertIn("Dry run", dry_res.output)
                self.assertFalse((tmppath / ".agents" / "skills" / "nodepick" / "SKILL.md").exists())

                # 2. Add node with IPv6 public IP -> bracketed https://[2001:db8::1]:8000
                add_res = runner.invoke(
                    app,
                    ["ai", "mcp", "add", "uuid-v6", "--from-stdin"],
                    input="v6-key\n",
                )
                self.assertEqual(add_res.exit_code, 0)
                self.assertIn("https://[2001:db8::1]:8000", add_res.output)
                oc_data = json.loads(jsonc_file.read_text())
                self.assertEqual(oc_data["model"], "claude-sonnet")
                self.assertEqual(oc_data["mcp"]["servers"]["worker-1"]["headers"]["X-MCP-Key"], "v6-key")

                # 3. Configure --skill only installs skill; --mcp only syncs MCP; combining fails
                skill_res = runner.invoke(app, ["ai", "configure", "--skill"])
                self.assertEqual(skill_res.exit_code, 0)
                self.assertTrue((tmppath / ".agents" / "skills" / "nodepick" / "SKILL.md").exists())

                mcp_dry = runner.invoke(app, ["ai", "configure", "--mcp", "--dry-run"])
                self.assertEqual(mcp_dry.exit_code, 0)
                self.assertIn("Registered mcpd nodes", mcp_dry.output)
                self.assertNotIn("Skill path:", mcp_dry.output)

                both_res = runner.invoke(app, ["ai", "configure", "--skill", "--mcp"])
                self.assertNotEqual(both_res.exit_code, 0)
                self.assertIn("Cannot combine --skill and --mcp", both_res.output)

                # 4. np ai mcp remove --all cleans keyring, registry, and jsonc server
                rm_res = runner.invoke(app, ["ai", "mcp", "remove", "--all"])
                self.assertEqual(rm_res.exit_code, 0)
                self.assertNotIn(("nodepick-cli", "mcp_key:uuid-v6"), kr_store)
                oc_after = json.loads(jsonc_file.read_text())
                self.assertNotIn("worker-1", oc_after["mcp"]["servers"])


    def test_network_help(self):
        result = runner.invoke(app, ["network", "--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("list", result.output)
        self.assertIn("create", result.output)
        self.assertIn("get", result.output)
        self.assertIn("delete", result.output)

    def test_network_list(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.vpc_list.return_value = [
            {"id": "vpc-1", "name": "prod-net", "subnet": "10.0.1.0/24", "region": "fmt1", "enableOutboundNat": True}
        ]
        with patch("nodepick_cli.commands.network.get_client", return_value=mock_client):
            result = runner.invoke(app, ["network", "list"])
            self.assertEqual(result.exit_code, 0)
            self.assertIn("vpc-1", result.output)
            self.assertIn("prod-net", result.output)
            self.assertIn("10.0.1.0/24", result.output)
            # Verify AZ and NAT columns are not present
            self.assertNotIn(" AZ ", result.output)
            self.assertNotIn(" NAT ", result.output)

    def test_network_create(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.vpc_create.return_value = {"id": "vpc-new-123", "name": "devnet"}
        with patch("nodepick_cli.commands.network.get_client", return_value=mock_client):
            result = runner.invoke(app, ["network", "create", "devnet", "--region", "fmt1"])
            self.assertEqual(result.exit_code, 0)
            self.assertIn("VPC network created successfully", result.output)
            self.assertIn("vpc-new-123", result.output)
            mock_client.vpc_create.assert_called_once_with(
                name="devnet",
                region="fmt1",
                description=None,
            )

            # Verify VPC name with dashes (e.g. dev-vpc)
            result_dash = runner.invoke(app, ["network", "create", "dev-vpc", "--region", "fmt1"])
            self.assertEqual(result_dash.exit_code, 0)
            mock_client.vpc_create.assert_called_with(
                name="dev-vpc",
                region="fmt1",
                description=None,
            )

            # Verify --az option is no longer supported
            result_az = runner.invoke(app, ["network", "create", "devnet", "--region", "fmt1", "--az", "zone1"])
            self.assertNotEqual(result_az.exit_code, 0)
            self.assertIn("No such option: --az", result_az.output)

            # Verify --nat option is no longer supported
            result_nat = runner.invoke(app, ["network", "create", "devnet", "--region", "fmt1", "--nat"])
            self.assertNotEqual(result_nat.exit_code, 0)
            self.assertIn("No such option: --nat", result_nat.output)

    def test_network_get(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.vpc_get.return_value = {
            "id": "vpc-123",
            "name": "devnet",
            "subnet": "10.0.1.0/24",
            "vni": 1001,
            "region": "fmt1"
        }
        with patch("nodepick_cli.commands.network.get_client", return_value=mock_client):
            result = runner.invoke(app, ["network", "get", "vpc-123"])
            self.assertEqual(result.exit_code, 0)
            self.assertIn("vpc-123", result.output)
            self.assertIn("devnet", result.output)

    def test_network_delete(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.vpc_delete.return_value = {"deleted": True}
        with patch("nodepick_cli.commands.network.get_client", return_value=mock_client):
            result = runner.invoke(app, ["network", "delete", "vpc-123"])
            self.assertEqual(result.exit_code, 0)
            self.assertIn("VPC network vpc-123 deleted", result.output)

    def test_compute_command(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.find_compute.return_value = [
            {
                "id": "host-1",
                "status": "active",
                "region": "fmt1",
                "datacenter": "facility-1",
                "memory_gb": 32,
                "storage_gb": 500,
                "cpu": {"cores": 16},
                "requested_cpu": 2,
                "requested_memory_gb": 4,
                "requested_storage_gb": 50,
                "pricing": {
                    "hourly": "0.0150",
                    "monthly": "10.95",
                    "currency": "USD"
                }
            },
            {
                "id": "host-2",
                "status": "reservable",
                "region": "fmt1",
                "datacenter": "facility-2",
                "memory_gb": 64,
                "storage_gb": 1000,
                "cpu": {"cores": 32},
                "requested_cpu": 2,
                "requested_memory_gb": 4,
                "requested_storage_gb": 50,
                "pricing": {
                    "hourly": "0.0200",
                    "monthly": "14.60",
                    "currency": "USD"
                }
            }
        ]
        with patch("nodepick_cli.commands.compute.get_client", return_value=mock_client):
            # Test 'np compute'
            result = runner.invoke(app, ["compute", "-c", "2", "-m", "4", "-s", "50", "-p", "50"], env={"COLUMNS": "160"})
            self.assertEqual(result.exit_code, 0)
            # Verify required columns are present in output:
            # host id (full), status, region, datacenter, consolidated specs (RAM/Disk/CPU), price-per-hour, price-per-month
            self.assertIn("Host ID", result.output)
            self.assertIn("Status", result.output)
            self.assertIn("Region", result.output)
            self.assertIn("Datacenter", result.output)
            self.assertIn("RAM/Disk/CPU", result.output)
            self.assertIn("Price/hr ($)", result.output)
            self.assertIn("Price/mo ($)", result.output)
            self.assertIn("host-1", result.output)
            self.assertIn("host-2", result.output)
            self.assertIn("active", result.output)
            self.assertIn("reservable", result.output)
            self.assertIn("fmt1", result.output)
            self.assertIn("facility-1", result.output)
            self.assertIn("$0.0150", result.output)
            self.assertIn("$10.95", result.output)

            # Verify consolidated requested specs "4/50/2" (4 GB RAM, 50 GB Disk, 2 CPU cores)
            self.assertIn("4/50/2", result.output)

            # Test filter with --status reservable
            mock_client.find_compute.reset_mock()
            res_reservable = runner.invoke(app, ["compute", "--status", "reservable"], env={"COLUMNS": "160"})
            self.assertEqual(res_reservable.exit_code, 0)
            mock_client.find_compute.assert_called_once()
            self.assertEqual(mock_client.find_compute.call_args[1]["status"], "reservable")

            # Verify 'np find' is no longer supported (renamed to 'np compute')
            res_find = runner.invoke(app, ["find"])
            self.assertNotEqual(res_find.exit_code, 0)
            self.assertIn("No such command 'find'", res_find.output)

            # Verify 'np node find' is no longer supported
            res_node_find = runner.invoke(app, ["node", "find"])
            self.assertNotEqual(res_node_find.exit_code, 0)
            self.assertIn("No such command 'find'", res_node_find.output)

    def test_node_create_with_vpc_and_no_network_flag(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.node_create.return_value = {"vm_uuid": "node-new-123"}
        with patch("nodepick_cli.commands.node.get_client", return_value=mock_client):
            # 1. Create with --vpc (verifies default memory is 1 GB / value of 1)
            result = runner.invoke(app, ["node", "create", "--name", "my-node", "--vpc", "devnet"])
            self.assertEqual(result.exit_code, 0)
            self.assertIn("Node created successfully", result.output)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="my-node",
                storage_gb=10,
                vpc="devnet",
                region=None,
                host_id=None,
            )

            # 1b. Create with specific VPC ID: np node create --vpc vpc-1009-xh9rdu -n dev2
            mock_client.node_create.reset_mock()
            result_vpc_id = runner.invoke(app, ["node", "create", "--vpc", "vpc-1009-xh9rdu", "-n", "dev2"])
            self.assertEqual(result_vpc_id.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="dev2",
                storage_gb=10,
                vpc="vpc-1009-xh9rdu",
                region=None,
                host_id=None,
            )

            # 2. Create with custom --memory 2
            mock_client.node_create.reset_mock()
            result_mem = runner.invoke(app, ["node", "create", "--name", "my-node-2", "--memory", "2"])
            self.assertEqual(result_mem.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=2,
                cpu=1,
                display_name="my-node-2",
                storage_gb=10,
                vpc=None,
                region=None,
                host_id=None,
            )

            # 3. Create with --region fmt1 and -r us-west-1
            mock_client.node_create.reset_mock()
            result_reg = runner.invoke(app, ["node", "create", "--name", "my-node-reg", "--region", "fmt1"])
            self.assertEqual(result_reg.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="my-node-reg",
                storage_gb=10,
                vpc=None,
                region="fmt1",
                host_id=None,
            )

            mock_client.node_create.reset_mock()
            result_reg_short = runner.invoke(app, ["node", "create", "--name", "my-node-reg2", "-r", "us-west-1"])
            self.assertEqual(result_reg_short.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="my-node-reg2",
                storage_gb=10,
                vpc=None,
                region="us-west-1",
                host_id=None,
            )

            # 4. Create with --storage and short -s
            mock_client.node_create.reset_mock()
            result_storage = runner.invoke(app, ["node", "create", "--name", "my-node-stor", "--storage", "25"])
            self.assertEqual(result_storage.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="my-node-stor",
                storage_gb=25,
                vpc=None,
                region=None,
                host_id=None,
            )

            mock_client.node_create.reset_mock()
            result_storage_short = runner.invoke(app, ["node", "create", "--name", "my-node-stor2", "-s", "30"])
            self.assertEqual(result_storage_short.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="my-node-stor2",
                storage_gb=30,
                vpc=None,
                region=None,
                host_id=None,
            )

            # Test --disk alias
            mock_client.node_create.reset_mock()
            result_disk = runner.invoke(app, ["node", "create", "--name", "my-node-disk", "--disk", "40"])
            self.assertEqual(result_disk.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="my-node-disk",
                storage_gb=40,
                vpc=None,
                region=None,
                host_id=None,
            )

            mock_client.node_create.reset_mock()
            result_combo = runner.invoke(app, ["node", "create", "-n", "combo-node", "-c", "2", "-m", "4", "-s", "50", "-r", "us-west-1"])
            self.assertEqual(result_combo.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=4,
                cpu=2,
                display_name="combo-node",
                storage_gb=50,
                vpc=None,
                region="us-west-1",
                host_id=None,
            )

            # 5. Verify --network option no longer exists
            result_invalid = runner.invoke(app, ["node", "create", "--network", "public"])
            self.assertNotEqual(result_invalid.exit_code, 0)
            self.assertIn("No such option: --network", result_invalid.output)

            # 6. Verify min constraints in CLI (cpu >= 1, memory >= 1 GB, storage >= 10 GB)
            res_bad_cpu = runner.invoke(app, ["node", "create", "--cpu", "0"])
            self.assertNotEqual(res_bad_cpu.exit_code, 0)

            res_bad_storage_short = runner.invoke(app, ["node", "create", "-s", "5"])
            self.assertNotEqual(res_bad_storage_short.exit_code, 0)

    def test_node_create_with_specific_host_id(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.node_create.return_value = {"vm_uuid": "node-pinned-123"}
        with patch("nodepick_cli.commands.node.get_client", return_value=mock_client):
            # 1. Using --host
            result = runner.invoke(app, ["node", "create", "--name", "pinned-node", "--host", "39e77410-ddf4-44aa-bbcc-1234567890ab"])
            self.assertEqual(result.exit_code, 0)
            self.assertIn("Node created successfully", result.output)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="pinned-node",
                storage_gb=10,
                vpc=None,
                region=None,
                host_id="39e77410-ddf4-44aa-bbcc-1234567890ab",
            )

            # 2. Using --host-id
            mock_client.node_create.reset_mock()
            result_host_id = runner.invoke(app, ["node", "create", "--name", "pinned-2", "--host-id", "custom-host-id"])
            self.assertEqual(result_host_id.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="pinned-2",
                storage_gb=10,
                vpc=None,
                region=None,
                host_id="custom-host-id",
            )

            # 3. Using --system-id
            mock_client.node_create.reset_mock()
            result_sys_id = runner.invoke(app, ["node", "create", "--name", "pinned-3", "--system-id", "sys-host-id"])
            self.assertEqual(result_sys_id.exit_code, 0)
            mock_client.node_create.assert_called_once_with(
                memory=1,
                cpu=1,
                display_name="pinned-3",
                storage_gb=10,
                vpc=None,
                region=None,
                host_id="sys-host-id",
            )

            res_bad_mem = runner.invoke(app, ["node", "create", "--memory", "0"])
            self.assertNotEqual(res_bad_mem.exit_code, 0)

            res_bad_storage = runner.invoke(app, ["node", "create", "--storage", "5"])
            self.assertNotEqual(res_bad_storage.exit_code, 0)

    def test_node_create_unsupported_region(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.get_available_regions.return_value = [
            {"id": "us-west-1", "name": "US West", "datacenters": ["fmt1"], "status": "active"},
            {"id": "us-east-1", "name": "US East", "datacenters": ["iad1"], "status": "active"},
        ]
        with patch("nodepick_cli.commands.node.get_client", return_value=mock_client):
            result = runner.invoke(app, ["node", "create", "--region", "unsupported-region"])
            self.assertNotEqual(result.exit_code, 0)
            self.assertIn("Unsupported region 'unsupported-region'", result.output)
            self.assertIn("Supported regions", result.output)
            self.assertIn("us-east-1", result.output)

    def test_network_create_unsupported_region(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.get_available_regions.return_value = [
            {"id": "us-west-1", "name": "US West", "datacenters": ["fmt1"], "status": "active"},
        ]
        with patch("nodepick_cli.commands.network.get_client", return_value=mock_client):
            result = runner.invoke(app, ["network", "create", "test-vpc", "--region", "unsupported-region"])
            self.assertNotEqual(result.exit_code, 0)
            self.assertIn("Unsupported region 'unsupported-region'", result.output)

    def test_top_level_regions_command(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.get_available_regions.return_value = [
            {
                "id": "us-west-1",
                "name": "US West (Silicon Valley)",
                "datacenters": ["fmt1"],
                "location": "Silicon Valley",
            }
        ]
        with patch("nodepick_cli.commands.regions.get_client", return_value=mock_client):
            # Test top-level np regions
            res = runner.invoke(app, ["regions"])
            self.assertEqual(res.exit_code, 0)
            self.assertIn("us-west-1", res.output)
            self.assertIn("fmt1", res.output)
            self.assertIn("Silicon Valley", res.output)
            self.assertNotIn("Status", res.output)

        # Verify np node regions is no longer a command
        res_node_regions = runner.invoke(app, ["node", "regions"])
        self.assertNotEqual(res_node_regions.exit_code, 0)
        self.assertIn("No such command", res_node_regions.output)

    def test_node_attach_and_detach_ip_ipv4(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.node_attach_ip.return_value = {"status": "attached", "ip": "1.2.3.4/26", "ipVersion": 4}
        mock_client.node_detach_ip.return_value = {"status": "detached"}
        with patch("nodepick_cli.commands.node.get_client", return_value=mock_client):
            # Standard: np node attach-ip node-123
            res1 = runner.invoke(app, ["node", "attach-ip", "node-123"])
            self.assertEqual(res1.exit_code, 0)
            self.assertIn("Public IPv4 attached to node node-123", res1.output)
            self.assertIn("1.2.3.4/26", res1.output)
            mock_client.node_attach_ip.assert_called_with("node-123", ip="auto")

            # Inverted: np node node-123 attach-ip
            res2 = runner.invoke(app, ["node", "node-123", "attach-ip"])
            self.assertEqual(res2.exit_code, 0)
            self.assertIn("Public IPv4 attached to node node-123", res2.output)

            # Specific IPv4: np node attach-ip node-123 --ip 1.2.3.4
            res_spec = runner.invoke(app, ["node", "attach-ip", "node-123", "--ip", "1.2.3.4"])
            self.assertEqual(res_spec.exit_code, 0)
            mock_client.node_attach_ip.assert_called_with("node-123", ip="1.2.3.4")

            # Detach: np node detach-ip node-123 and np node node-123 detach-ip
            res3 = runner.invoke(app, ["node", "detach-ip", "node-123"])
            self.assertEqual(res3.exit_code, 0)
            self.assertIn("Public IPv4 detached from node node-123", res3.output)

            res4 = runner.invoke(app, ["node", "node-123", "detach-ip"])
            self.assertEqual(res4.exit_code, 0)
            self.assertIn("Public IPv4 detached from node node-123", res4.output)

    def test_node_attach_and_detach_ip_ipv6(self):
        from unittest.mock import patch, MagicMock
        mock_client = MagicMock()
        mock_client.node_attach_ip.return_value = {"status": "attached", "ip": "2001:470::1/64", "ipVersion": 6}
        mock_client.node_detach_ip.return_value = {"status": "detached"}
        mock_client.node_get_details.return_value = {
            "connect": {"publicIpv6": "2001:470::1/64"}
        }
        with patch("nodepick_cli.commands.node.get_client", return_value=mock_client):
            # Standard with --ip auto-ipv6: np node attach-ip node-123 --ip auto-ipv6
            res1 = runner.invoke(app, ["node", "attach-ip", "node-123", "--ip", "auto-ipv6"])
            self.assertEqual(res1.exit_code, 0)
            self.assertIn("Public IPv6 attached to node node-123", res1.output)
            mock_client.node_attach_ip.assert_called_with("node-123", ip="auto-ipv6")

            # Inverted with --ip ipv6: np node node-123 attach-ip --ip ipv6
            res2 = runner.invoke(app, ["node", "node-123", "attach-ip", "--ip", "ipv6"])
            self.assertEqual(res2.exit_code, 0)
            self.assertIn("Public IPv6 attached to node node-123", res2.output)

            # Auto-detected IPv6 address string: np node attach-ip node-123 --ip 2001:470::1
            res_addr = runner.invoke(app, ["node", "attach-ip", "node-123", "--ip", "2001:470::1"])
            self.assertEqual(res_addr.exit_code, 0)
            mock_client.node_attach_ip.assert_called_with("node-123", ip="2001:470::1")

            # Verify --ipv6 is no longer an option on attach-ip
            res_no_opt = runner.invoke(app, ["node", "attach-ip", "node-123", "--ipv6"])
            self.assertNotEqual(res_no_opt.exit_code, 0)
            self.assertIn("No such option: --ipv6", res_no_opt.output)

            # Detach IPv6: np node detach-ip node-123 --ipv6 and np node node-123 detach-ip --ipv6
            res3 = runner.invoke(app, ["node", "detach-ip", "node-123", "--ipv6"])
            self.assertEqual(res3.exit_code, 0)
            self.assertIn("Public IPv6 detached from node node-123", res3.output)

            res4 = runner.invoke(app, ["node", "node-123", "detach-ip", "--ipv6"])
            self.assertEqual(res4.exit_code, 0)
            self.assertIn("Public IPv6 detached from node node-123", res4.output)

    def test_ssh_connect_mints_fresh_short_lived_cert(self):
        import os
        from unittest.mock import patch, MagicMock

        node_uuid = "be6eaaa6-28ed-4382-a21a-866e48addf88"
        mock_client = MagicMock()
        mock_client.node_ssh_cert.return_value = {
            "nodeId": node_uuid,
            "host": "lax1-mg1.entic.net",
            "port": 10010,
            "username": "nodepick",
            "certificate": "ssh-ed25519-cert-v01@openssh.com AAAATESTCERT user:dev:node:test",
            "expiresInSeconds": 300,
        }

        captured_cmds = []
        captured_cert_paths = []

        def fake_run(cmd, *args, **kwargs):
            captured_cmds.append(cmd)
            if cmd[0] == "ssh-keygen":
                key_path = cmd[cmd.index("-f") + 1]
                with open(key_path, "w", encoding="utf-8") as f:
                    f.write("PRIVATE-KEY")
                with open(f"{key_path}.pub", "w", encoding="utf-8") as f:
                    f.write("ssh-ed25519 AAAATESTEPHEMERAL np-ephemeral\n")
            elif cmd[0] == "ssh":
                for token in cmd:
                    if token.startswith("CertificateFile="):
                        cpath = token.split("=", 1)[1]
                        captured_cert_paths.append(cpath)
                        self.assertTrue(os.path.exists(cpath))
                        with open(cpath, "r", encoding="utf-8") as cf:
                            self.assertIn("ssh-ed25519-cert-v01@openssh.com", cf.read())
            res = MagicMock()
            res.returncode = 0
            return res

        with patch("nodepick_cli.commands.ssh.get_client", return_value=mock_client), \
             patch("nodepick_cli.commands.ssh.subprocess.run", side_effect=fake_run):
            result = runner.invoke(app, ["ssh", node_uuid, "--", "uptime"])
            self.assertEqual(result.exit_code, 0, msg=result.output)

        mock_client.node_ssh_cert.assert_called_once_with(
            node_uuid,
            public_key="ssh-ed25519 AAAATESTEPHEMERAL np-ephemeral",
            ttl_seconds=300,
        )
        ssh_cmd = [c for c in captured_cmds if c[0] == "ssh"][0]
        self.assertIn("-p", ssh_cmd)
        self.assertIn("10010", ssh_cmd)
        self.assertIn("nodepick@lax1-mg1.entic.net", ssh_cmd)
        self.assertIn("uptime", ssh_cmd)
        # Ephemeral cert and temp dir must be cleaned up after exit
        self.assertEqual(len(captured_cert_paths), 1)
        self.assertFalse(os.path.exists(captured_cert_paths[0]))

    def test_ssh_connect_by_name_and_identity_fallback(self):
        from unittest.mock import patch, MagicMock

        node_uuid = "11111111-2222-3333-4444-555555555555"
        mock_client = MagicMock()
        mock_client.node_list.return_value = [
            {"vm_uuid": node_uuid, "display_name": "dev-box"}
        ]
        mock_client.node_get_details.return_value = {
            "connect": {
                "ssh": {
                    "sshHost": "203.0.113.10",
                    "sshPort": 22,
                    "username": "nodepick",
                }
            }
        }
        proc_ok = MagicMock()
        proc_ok.returncode = 0

        with patch("nodepick_cli.commands.ssh.get_client", return_value=mock_client), \
             patch("nodepick_cli.commands.ssh.subprocess.run", return_value=proc_ok) as mock_run:
            res = runner.invoke(app, ["ssh", "dev-box", "-i", "/tmp/my_key"])
            self.assertEqual(res.exit_code, 0, msg=res.output)
            mock_client.node_ssh_cert.assert_not_called()
            ssh_cmd = mock_run.call_args[0][0]
            self.assertEqual(ssh_cmd[0], "ssh")
            self.assertIn("/tmp/my_key", ssh_cmd)
            self.assertIn("nodepick@203.0.113.10", ssh_cmd)

    def test_node_ssh_subcommand(self):
        from unittest.mock import patch, MagicMock

        node_uuid = "be6eaaa6-28ed-4382-a21a-866e48addf88"
        mock_client = MagicMock()
        with patch("nodepick_cli.commands.node.get_client", return_value=mock_client), \
             patch("nodepick_cli.commands.ssh.connect_node_ssh", return_value=0) as mock_connect:
            res1 = runner.invoke(app, ["node", "ssh", node_uuid])
            self.assertEqual(res1.exit_code, 0, msg=res1.output)
            res2 = runner.invoke(app, ["node", node_uuid, "ssh"])
            self.assertEqual(res2.exit_code, 0, msg=res2.output)
            self.assertEqual(mock_connect.call_count, 2)

    def test_auth_login_browser_flow(self):
        from unittest.mock import patch, MagicMock

        mock_client = MagicMock()
        mock_client.auth_cli_start.return_value = {
            "deviceCode": "dev-code-abcdef1234567890",
            "userCode": "ABCD-EFGH",
            "verificationUrl": "https://nodepick.ai/cli-auth?code=ABCD-EFGH",
            "expiresInSeconds": 60,
            "intervalSeconds": 2,
        }
        mock_client.auth_cli_poll.side_effect = [
            {"status": "pending"},
            {
                "status": "approved",
                "apiKey": "np_live_browser_token_123",
                "email": "dev@nodepick.ai",
                "orgId": "org_123",
            },
        ]

        with patch("nodepick_cli.auth.login.nodepick.NodePickClient", return_value=mock_client), \
             patch("nodepick_cli.auth.login._keyring_set") as mock_kr_set, \
             patch("nodepick_cli.auth.login.save_config") as mock_save_cfg, \
             patch("nodepick_cli.auth.login.time.sleep", return_value=None), \
             patch("nodepick_cli.auth.login.webbrowser.open") as mock_browser:
            res = runner.invoke(app, ["auth", "login", "--no-browser"])
            self.assertEqual(res.exit_code, 0, msg=res.output)
            self.assertIn("ABCD-EFGH", res.output)
            self.assertIn("Logged in as dev@nodepick.ai", res.output)
            mock_browser.assert_not_called()
            mock_kr_set.assert_called_once_with("api_key", "np_live_browser_token_123")
            mock_save_cfg.assert_called_once()

    def test_node_create_auto_free_response_display(self):
        from unittest.mock import patch, MagicMock

        mock_client = MagicMock()
        mock_client.node_create.return_value = {
            "id": "free-node-uuid-1",
            "vm_uuid": "free-node-uuid-1",
            "isFreeTier": True,
            "expiresAt": "2026-12-20T12:00:00.000Z",
            "extendUrl": "https://nodepick.ai/nodes/free-node-uuid-1",
        }

        with patch("nodepick_cli.commands.node.get_client", return_value=mock_client):
            res = runner.invoke(app, ["node", "create", "--cpu", "2", "--memory", "2"])
            self.assertEqual(res.exit_code, 0, msg=res.output)
            self.assertIn("free-node-uuid-1", res.output)
            self.assertIn("2026-12-20T12:00:00.000Z", res.output)
            self.assertIn("https://nodepick.ai/nodes/free-node-uuid-1", res.output)
            mock_client.node_create.assert_called_once_with(
                memory=2,
                cpu=2,
                display_name=None,
                storage_gb=10,
                vpc=None,
                region=None,
                host_id=None,
            )

    def test_sh_auto_login_and_free_node_provision(self):
        from unittest.mock import patch, MagicMock

        mock_client = MagicMock()
        mock_client.node_list.return_value = []
        mock_client.node_create.return_value = {
            "id": "free-node-1",
            "vm_uuid": "free-node-1",
            "isFreeTier": True,
            "expiresAt": "2026-12-20T12:00:00.000Z",
            "extendUrl": "https://nodepick.ai/nodes/free-node-1",
        }
        mock_client.node_get_details.return_value = {
            "connect": {"ssh": {"sshHost": "fmt1-sr1.entic.net", "sshPort": 10010, "username": "nodepick"}}
        }

        with patch("nodepick_cli.commands.ssh.get_api_key", return_value=None), \
             patch("nodepick_cli.auth.login.run_browser_login", return_value="np_cli_fresh") as mock_login, \
             patch("nodepick_cli.commands.ssh.nodepick.NodePickClient", return_value=mock_client), \
             patch("nodepick_cli.commands.ssh.connect_node_ssh", return_value=0) as mock_connect:
            res = runner.invoke(app, ["sh", "--no-browser"])
            self.assertEqual(res.exit_code, 0, msg=res.output)
            mock_login.assert_called_once()
            mock_client.node_create.assert_called_once_with(cpu=2, memory=2, storage_gb=10)
            mock_connect.assert_called_once_with(
                client=mock_client,
                node_ref="free-node-1",
                ttl=300,
                remote_args=[],
            )

    def test_sh_reuses_existing_active_node(self):
        from unittest.mock import patch, MagicMock

        mock_client = MagicMock()
        mock_client.node_list.return_value = [
            {"id": "existing-1", "vm_uuid": "existing-1", "status": "active", "isFreeTier": True}
        ]

        with patch("nodepick_cli.commands.ssh.get_api_key", return_value="np_live_existing"), \
             patch("nodepick_cli.commands.ssh.nodepick.NodePickClient", return_value=mock_client), \
             patch("nodepick_cli.commands.ssh.connect_node_ssh", return_value=0) as mock_connect:
            res = runner.invoke(app, ["sh"])
            self.assertEqual(res.exit_code, 0, msg=res.output)
            mock_client.node_create.assert_not_called()
            mock_connect.assert_called_once_with(
                client=mock_client,
                node_ref="existing-1",
                ttl=300,
                remote_args=[],
            )

    def test_auth_login_404_does_not_print_node_not_found(self):
        from unittest.mock import patch, MagicMock
        import httpx
        from nodepick_cli.core.formatters import set_output_format, OutputFormat

        set_output_format(OutputFormat.TABLE)
        req = httpx.Request("POST", "https://api.nodepick.ai/api/v1/auth/cli/start")
        resp = httpx.Response(404, text="<html>Not Found</html>", request=req)
        mock_client = MagicMock()
        mock_client.auth_cli_start.side_effect = httpx.HTTPStatusError(
            "Not Found", request=req, response=resp
        )

        with patch("nodepick_cli.auth.login.nodepick.NodePickClient", return_value=mock_client):
            res = runner.invoke(app, ["auth", "login", "--no-browser"])
            self.assertEqual(res.exit_code, 1)
            self.assertNotIn("Node not found", res.output)
            self.assertIn("Endpoint not found", res.output)
            self.assertIn("/api/v1/auth/cli/start", res.output)


if __name__ == "__main__":
    unittest.main()


