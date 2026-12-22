import unittest
from unittest.mock import patch, MagicMock
import httpx
from nodepick import NodePickClient, NodepickMCPClient

class TestNodepickClient(unittest.TestCase):
    @patch("httpx.Client")
    def test_node_create_with_explicit_host_bypasses_discovery(self, mock_client_cls):
        # Setup mocks
        mock_client = mock_client_cls.return_value
        
        mock_post_resp = MagicMock()
        mock_post_resp.json.return_value = {"vm": {"id": "vm-123"}}
        mock_post_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_post_resp
        
        client = NodePickClient(api_key="test-key")
        
        node = client.node_create(system_id="custom-host-id")
        
        self.assertEqual(node["id"], "vm-123")
        self.assertEqual(mock_client.post.call_count, 1)
        call_args = mock_client.post.call_args
        self.assertEqual(call_args[0][0], "/api/v1/nodes")
        payload = call_args[1]["json"]
        self.assertEqual(payload["memory"], 1)
        self.assertEqual(payload["cpu"], 1)
        self.assertEqual(payload["storageGb"], 10)
        self.assertEqual(payload["networkType"], "private")
        self.assertEqual(payload["systemId"], "custom-host-id")
        mock_client.get.assert_not_called()
        client.close()

    @patch("httpx.Client")
    def test_node_create_lets_upstream_select_host(self, mock_client_cls):
        mock_client = mock_client_cls.return_value

        mock_post_resp = MagicMock()
        mock_post_resp.json.return_value = {"vm": {"id": "vm-auto-123"}}
        mock_post_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_post_resp

        client = NodePickClient(api_key="test-key")
        node = client.node_create(cpu=2, memory=1024 * 1024 * 1024)

        self.assertEqual(node["id"], "vm-auto-123")
        # Verify no redundant compute discovery GET call is made
        mock_client.get.assert_not_called()

        # Verify POST payload does NOT pin systemId, letting upstream scheduler decide
        self.assertEqual(mock_client.post.call_count, 1)
        post_payload = mock_client.post.call_args[1]["json"]
        self.assertNotIn("systemId", post_payload)
        self.assertEqual(post_payload["cpu"], 2)
        # Normalized to 1 GB when passed as bytes
        self.assertEqual(post_payload["memory"], 1)
        self.assertEqual(post_payload["storageGb"], 10)
        client.close()

    @patch("httpx.Client")
    def test_node_create_requires_and_sends_memory_and_disk_in_gb(self, mock_client_cls):
        mock_client = mock_client_cls.return_value
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"vm": {"id": "vm-gb-123"}}
        mock_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_resp

        client = NodePickClient(api_key="test-key")

        # 1. Default memory and storage in GB
        client.node_create()
        p1 = mock_client.post.call_args[1]["json"]
        self.assertEqual(p1["memory"], 1)
        self.assertEqual(p1["storageGb"], 10)

        # 2. Explicit memory and storage_gb in GB
        client.node_create(memory=2, storage_gb=20)
        p2 = mock_client.post.call_args[1]["json"]
        self.assertEqual(p2["memory"], 2)
        self.assertEqual(p2["storageGb"], 20)

        # 3. Explicit disk alias in GB
        client.node_create(memory=4, disk=30)
        p3 = mock_client.post.call_args[1]["json"]
        self.assertEqual(p3["memory"], 4)
        self.assertEqual(p3["storageGb"], 30)

        # 4. Explicit storage alias in GB
        client.node_create(memory=8, storage=50)
        p4 = mock_client.post.call_args[1]["json"]
        self.assertEqual(p4["memory"], 8)
        self.assertEqual(p4["storageGb"], 50)

        client.close()

    @patch("httpx.Client")
    def test_node_create_with_vpc_id_bypasses_network_resolution(self, mock_client_cls):
        mock_client = mock_client_cls.return_value

        mock_post_resp = MagicMock()
        mock_post_resp.json.return_value = {"vm": {"id": "vm-vpc-123"}}
        mock_post_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_post_resp

        client = NodePickClient(api_key="test-key")

        # 1. Using vpc ID string (e.g. vpc-1009-xh9rdu)
        client.node_create(vpc="vpc-1009-xh9rdu", system_id="host-1")
        post_payload = mock_client.post.call_args[1]["json"]
        self.assertEqual(post_payload["networkId"], "vpc-1009-xh9rdu")
        mock_client.get.assert_not_called()

        # 2. Using direct UUID string
        client.node_create(network_id="a90f1e84-180b-4866-9aa2-947ca793a39e", system_id="host-1")
        post_payload = mock_client.post.call_args[1]["json"]
        self.assertEqual(post_payload["networkId"], "a90f1e84-180b-4866-9aa2-947ca793a39e")
        mock_client.get.assert_not_called()

        # 3. Using dict object
        client.node_create(vpc={"id": "vpc-dict-789"}, system_id="host-1")
        post_payload = mock_client.post.call_args[1]["json"]
        self.assertEqual(post_payload["networkId"], "vpc-dict-789")
        mock_client.get.assert_not_called()

        client.close()

    @patch("httpx.Client")
    def test_find_compute_filtering_and_pricing(self, mock_client_cls):
        mock_client = mock_client_cls.return_value

        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "hosts": [
                {
                    "id": "host-cheap",
                    "region": "fmt1",
                    "cpu": {"cores": 16},
                    "memory_gb": 32,
                    "pricing": {
                        "hourly": "0.0060",
                        "monthly": "4.41",
                        "currency": "USD"
                    }
                },
                {
                    "id": "host-expensive",
                    "region": "fmt1",
                    "cpu": {"cores": 32},
                    "memory_gb": 64,
                    "pricing": {
                        "hourly": "0.0500",
                        "monthly": "36.50",
                        "currency": "USD"
                    }
                }
            ]
        }
        mock_resp.raise_for_status = MagicMock()
        mock_client.get.return_value = mock_resp

        client = NodePickClient(api_key="test-key")

        # Query with max_price filter (USD/month)
        hosts = client.find_compute(
            min_cpu=2,
            min_memory_gb=4.0,
            min_storage_gb=20,
            max_price=20.0,
            region="fmt1",
            status="active"
        )

        self.assertEqual(len(hosts), 1)
        self.assertEqual(hosts[0]["id"], "host-cheap")
        self.assertEqual(hosts[0]["pricing"]["hourly"], "0.0060")
        self.assertEqual(hosts[0]["pricing"]["monthly"], "4.41")
        self.assertEqual(hosts[0]["pricing"]["currency"], "USD")
        self.assertEqual(hosts[0]["estimated_hourly_cost_usd"], 0.0060)
        self.assertEqual(hosts[0]["estimated_monthly_cost_usd"], 4.41)

        get_params = mock_client.get.call_args[1]["params"]
        self.assertEqual(get_params["min_cpu"], 2)
        self.assertEqual(get_params["min_memory_gb"], 4.0)
        self.assertEqual(get_params["min_storage_gb"], 20)
        self.assertEqual(get_params["region"], "fmt1")
        self.assertEqual(get_params["status"], "active")

        client.close()

    @patch("httpx.Client")
    def test_node_attach_and_detach_ip(self, mock_client_cls):
        mock_client = mock_client_cls.return_value

        mock_post_resp = MagicMock()
        mock_post_resp.json.return_value = {
            "status": "attached",
            "ip": "184.105.163.137/26",
            "ipVersion": 4,
            "billed": True
        }
        mock_post_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_post_resp

        mock_del_resp = MagicMock()
        mock_del_resp.json.return_value = {"status": "detached"}
        mock_del_resp.raise_for_status = MagicMock()
        mock_client.delete.return_value = mock_del_resp

        client = NodePickClient(api_key="test-key")

        # Attach default auto
        attach_res = client.node_attach_ip("node-uuid-123")
        self.assertEqual(attach_res["status"], "attached")
        self.assertEqual(attach_res["ipVersion"], 4)
        mock_client.post.assert_called_once_with(
            "/api/v1/nodes/node-uuid-123/network/ip",
            json={"ip": "auto"}
        )

        # Attach auto-ipv6 via string
        client.node_attach_ip("node-uuid-123", ip="auto-ipv6")
        self.assertEqual(mock_client.post.call_args[1]["json"], {"ip": "auto-ipv6"})

        # Auto-detect via ip="ipv6"
        client.attach_ip("node-uuid-123", ip="ipv6")
        self.assertEqual(mock_client.post.call_args[1]["json"], {"ip": "auto-ipv6"})

        # Auto-detect via version=6
        client.attach_ip("node-uuid-123", version=6)
        self.assertEqual(mock_client.post.call_args[1]["json"], {"ip": "auto-ipv6"})

        # Detach IP
        detach_res = client.detach_ip("node-uuid-123")
        self.assertEqual(detach_res["status"], "detached")
        mock_client.delete.assert_called_with(
            "/api/v1/nodes/node-uuid-123/network/ip",
            params=None
        )

        # Detach specific IPv6
        client.detach_ip("node-uuid-123", ip="2001:470::1")
        mock_client.delete.assert_called_with(
            "/api/v1/nodes/node-uuid-123/network/ip",
            params={"ip": "2001:470::1"}
        )

        client.close()

    @patch("httpx.Client")
    def test_vpc_crud(self, mock_client_cls):
        mock_client = mock_client_cls.return_value

        mock_create_resp = MagicMock()
        mock_create_resp.json.return_value = {
            "network": {
                "id": "vpc-1",
                "name": "devnet",
                "subnet": "10.0.1.0/24"
            }
        }
        mock_create_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_create_resp

        mock_list_resp = MagicMock()
        mock_list_resp.json.return_value = {
            "networks": [
                {"id": "vpc-1", "name": "devnet"}
            ]
        }
        mock_list_resp.raise_for_status = MagicMock()

        mock_get_resp = MagicMock()
        mock_get_resp.json.return_value = {
            "network": {"id": "vpc-1", "name": "devnet"}
        }
        mock_get_resp.raise_for_status = MagicMock()

        mock_del_resp = MagicMock()
        mock_del_resp.json.return_value = {"deleted": True}
        mock_del_resp.raise_for_status = MagicMock()
        mock_client.delete.return_value = mock_del_resp

        client = NodePickClient(api_key="test-key")

        # Create
        created = client.vpc_create(name="devnet", region="fmt1")
        self.assertEqual(created["name"], "devnet")
        mock_client.post.assert_called_once()
        self.assertEqual(mock_client.post.call_args[0][0], "/api/v1/networking")
        post_json = mock_client.post.call_args[1]["json"]
        self.assertEqual(post_json["name"], "devnet")
        self.assertEqual(post_json["region"], "fmt1")
        self.assertNotIn("enableOutboundNat", post_json)
        self.assertNotIn("availabilityZone", post_json)
        self.assertNotIn("subnet", post_json)
        self.assertNotIn("gateway", post_json)

        def mock_get_handler(url, **kwargs):
            if url == "/api/v1/networking":
                return mock_list_resp
            return mock_get_resp

        mock_client.get.side_effect = mock_get_handler

        # List
        vpcs = client.vpc_list()
        self.assertEqual(len(vpcs), 1)
        self.assertEqual(vpcs[0]["id"], "vpc-1")

        # Get
        vpc = client.vpc_get("vpc-1")
        self.assertEqual(vpc["id"], "vpc-1")

        # Delete
        deleted = client.vpc_delete("vpc-1")
        self.assertTrue(deleted["deleted"])
        mock_client.delete.assert_called_once_with("/api/v1/networking/vpc-1")

        client.close()

    @patch("httpx.Client")
    def test_node_wait_polls_with_jitter_until_running(self, mock_client_cls):
        mock_client = mock_client_cls.return_value
        
        mock_get_resp_pending = MagicMock()
        mock_get_resp_pending.json.return_value = {
            "vm": {"id": "vm-123"},
            "vmm": {"state": "Creating"}
        }
        mock_get_resp_pending.raise_for_status = MagicMock()
        
        mock_get_resp_running = MagicMock()
        mock_get_resp_running.json.return_value = {
            "vm": {"id": "vm-123"},
            "vmm": {"state": "Running"}
        }
        mock_get_resp_running.raise_for_status = MagicMock()
        
        mock_client.get.side_effect = [
            mock_get_resp_pending,
            mock_get_resp_running
        ]
        
        client = NodePickClient(api_key="test-key")
        
        with patch("time.sleep", MagicMock()) as mock_sleep:
            progress = list(client.node_wait(["vm-123"], delay=1.0))
            self.assertEqual(progress, [("vm-123", 1, 1)])
            self.assertEqual(mock_client.get.call_count, 2)
            mock_sleep.assert_any_call(1.0)
            
        client.close()

    @patch("httpx.Client")
    def test_node_delete_returns_immediately_without_get(self, mock_client_cls):
        # Setup mocks
        mock_client = mock_client_cls.return_value
        
        mock_delete_resp = MagicMock()
        mock_delete_resp.json.return_value = {"status": "deleted"}
        mock_delete_resp.raise_for_status = MagicMock()
        
        mock_client.delete.return_value = mock_delete_resp
        
        client = NodePickClient(api_key="test-key")
        
        # Act
        res = client.node_delete("vm-123")
        
        # Assert
        self.assertEqual(res["status"], "deleted")
        mock_client.delete.assert_called_once_with("/api/v1/nodes/vm-123")
        # Verify no subsequent GET requests were made
        mock_client.get.assert_not_called()
            
        client.close()

    @patch("httpx.Client")
    def test_node_empty_id_raises_error(self, mock_client_cls):
        client = NodePickClient(api_key="test-key")
        with self.assertRaises(ValueError) as ctx:
            client.node_delete("")
        self.assertIn("Node ID is required", str(ctx.exception))

        with self.assertRaises(ValueError) as ctx2:
            client.node_get_details("")
        self.assertIn("Node ID is required", str(ctx2.exception))
        client.close()

    @patch("httpx.Client")
    def test_mcp_client_creation_and_url_resolution(self, mock_client_cls):
        from nodepick import resolve_mcp_url

        client = NodePickClient(api_key="test-key")

        # 1. Public IP always defaults to port 8000 (ignores any mcpApiKey in response)
        public_details = {
            "connect": {
                "publicIp": "203.0.113.42",
                "mcpApiKey": "ignored-legacy-key",
                "forwards": [
                    "fmt1-sr3.entic.net:10010:10.0.0.3:22",
                    "fmt1-sr3.entic.net:10011:10.0.0.3:443",
                    "fmt1-sr3.entic.net:10012:10.0.0.3:8000",
                ],
            }
        }
        with patch.object(client, "node_get_details", return_value=public_details):
            mcp_client = client.mcp("node-123", mcp_key="user-mcp-key-1")
            self.assertIsInstance(mcp_client, NodepickMCPClient)
            self.assertEqual(mcp_client.url, "https://203.0.113.42:8000")
            self.assertEqual(mcp_client.mcp_key, "user-mcp-key-1")
            headers = mcp_client._get_headers()
            self.assertEqual(headers["X-MCP-Key"], "user-mcp-key-1")
            self.assertNotIn("X-API-Key", headers)
            self.assertEqual(headers["Authorization"], "Bearer user-mcp-key-1")

        # 2. Private IP (no publicIp) uses 3rd forward entry hostname:port
        private_details = {
            "connect": {
                "forwards": [
                    "fmt1-sr3.entic.net:10010:10.0.0.3:22",
                    "fmt1-sr3.entic.net:10011:10.0.0.3:443",
                    "fmt1-sr3.entic.net:10012:10.0.0.3:8000",
                    "fmt1-sr3.entic.net:10013:10.0.0.3:10013",
                ]
            }
        }
        self.assertEqual(resolve_mcp_url(private_details), "https://fmt1-sr3.entic.net:10012")
        with patch.object(client, "node_get_details", return_value=private_details):
            mcp_private = client.mcp("node-456", mcp_key="user-mcp-key-2")
            self.assertEqual(mcp_private.url, "https://fmt1-sr3.entic.net:10012")

        # 3. Explicit URL bypasses node_get_details
        with patch.object(client, "node_get_details") as mock_get:
            mcp_direct = client.mcp("node-789", mcp_key="key-direct", url="https://custom:8443")
            mock_get.assert_not_called()
            self.assertEqual(mcp_direct.url, "https://custom:8443")

        # 4. Missing mcp_key raises ValueError even if mock response has legacy mcpApiKey
        with self.assertRaises(ValueError):
            NodepickMCPClient(node_details=public_details, mcp_key="")

        client.close()

    @patch("httpx.Client")
    def test_node_create_default_memory_one_gb(self, mock_client_cls):
        mock_client = mock_client_cls.return_value
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"vm": {"id": "vm-def-1"}}
        mock_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_resp

        client = NodePickClient(api_key="test-key")
        client.node_create(system_id="host-def")
        payload = mock_client.post.call_args[1]["json"]
        # Default memory must be 1 (representing 1 GB)
        self.assertEqual(payload["memory"], 1)

        # Custom memory in GB
        client.node_create(memory=4, system_id="host-def")
        payload_custom = mock_client.post.call_args[1]["json"]
        self.assertEqual(payload_custom["memory"], 4)
    @patch("httpx.Client")
    def test_node_create_enforces_minimums(self, mock_client_cls):
        mock_client = mock_client_cls.return_value
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"vm": {"id": "vm-min-1"}}
        mock_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_resp

        client = NodePickClient(api_key="test-key")

        # Memory less than 1 GB (tested as GB value, MB value, and bytes value)
        with self.assertRaises(ValueError) as ctx:
            client.node_create(memory=0.5, system_id="host-1")
        self.assertIn("Memory must be at least 1 GB", str(ctx.exception))

        with self.assertRaises(ValueError) as ctx:
            client.node_create(memory=512, system_id="host-1")
        self.assertIn("Memory must be at least 1 GB", str(ctx.exception))

        with self.assertRaises(ValueError) as ctx:
            client.node_create(memory=512 * 1024 * 1024, system_id="host-1")
        self.assertIn("Memory must be at least 1 GB", str(ctx.exception))

        # CPU less than 1
        with self.assertRaises(ValueError) as ctx:
            client.node_create(cpu=0, system_id="host-1")
        self.assertIn("CPU must be at least 1 vCPU", str(ctx.exception))

        # Storage less than 10 GB
        with self.assertRaises(ValueError) as ctx:
            client.node_create(storage_gb=5, system_id="host-1")
        self.assertIn("Storage must be at least 10 GB", str(ctx.exception))

        # Valid minimums succeed
        res = client.node_create(memory=1, cpu=1, storage_gb=10, system_id="host-1")
        self.assertEqual(res["id"], "vm-min-1")
        client.close()

    @patch("httpx.Client")
    def test_find_compute_upstream_pricing_used_directly(self, mock_client_cls):
        mock_client = mock_client_cls.return_value
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "hosts": [
                {
                    "id": "host-1",
                    "region": "us-west-1",
                    "datacenter": "fmt1",
                    "pricing": {
                        "hourly": "0.0060",
                        "monthly": "4.41",
                        "currency": "USD"
                    }
                }
            ]
        }
        mock_resp.raise_for_status = MagicMock()
        mock_client.get.return_value = mock_resp

        client = NodePickClient(api_key="test-key")
        hosts = client.find_compute(min_cpu=1, min_memory_gb=1, min_storage_gb=10)
        self.assertEqual(len(hosts), 1)
        host = hosts[0]
        # Upstream pricing dictionary is used directly without client-side calculation
        self.assertEqual(host["pricing"]["hourly"], "0.0060")
        self.assertEqual(host["pricing"]["monthly"], "4.41")
        self.assertEqual(host["pricing"]["currency"], "USD")
        self.assertEqual(host["estimated_hourly_cost_usd"], 0.0060)
        self.assertEqual(host["estimated_monthly_cost_usd"], 4.41)
        self.assertEqual(host["requested_cpu"], 1)
        self.assertEqual(host["requested_memory_gb"], 1.0)
        self.assertEqual(host["requested_storage_gb"], 10)

        # Calling find_compute() with no arguments defaults params to 1 vCPU, 1 GB RAM, 10 GB Disk
        # and omits status filter so all hosts (active and reservable) are returned
        client.find_compute()
        default_params = mock_client.get.call_args[1]["params"]
        self.assertEqual(default_params["min_cpu"], 1)
        self.assertEqual(default_params["min_memory_gb"], 1)
        self.assertEqual(default_params["min_storage_gb"], 10)
        self.assertNotIn("status", default_params)

        # Calling find_compute(status="active") sends status="active"
        client.find_compute(status="active")
        self.assertEqual(mock_client.get.call_args[1]["params"]["status"], "active")

        # Calling find_compute(status="reservable") sends status="reservable"
        client.find_compute(status="reservable")
        self.assertEqual(mock_client.get.call_args[1]["params"]["status"], "reservable")

        client.close()

    @patch("httpx.Client")
    def test_node_create_with_region(self, mock_client_cls):
        mock_client = mock_client_cls.return_value
        
        # Mock GET /api/v1/regions
        mock_regions_resp = MagicMock()
        mock_regions_resp.json.return_value = {
            "regions": [
                {"id": "us-west-1", "name": "US West", "datacenters": ["fmt1"]}
            ]
        }
        mock_regions_resp.raise_for_status = MagicMock()

        # Mock GET /api/v1/compute
        mock_compute_resp = MagicMock()
        mock_compute_resp.json.return_value = {
            "hosts": [
                {"id": "host-fmt1", "region": "us-west-1", "cpu": {"cores": 16}, "memory_gb": 32}
            ]
        }
        mock_compute_resp.raise_for_status = MagicMock()

        def mock_get(url, **kwargs):
            if "/api/v1/regions" in url:
                return mock_regions_resp
            if "/api/v1/compute" in url:
                return mock_compute_resp
            return MagicMock()

        mock_client.get.side_effect = mock_get

        mock_post_resp = MagicMock()
        mock_post_resp.json.return_value = {"vm": {"id": "vm-reg-1", "region": "us-west-1"}}
        mock_post_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_post_resp

        client = NodePickClient(api_key="test-key")
        res = client.node_create(region="us-west-1")
        self.assertEqual(res["id"], "vm-reg-1")

        post_payload = mock_client.post.call_args[1]["json"]
        self.assertEqual(post_payload["region"], "us-west-1")

        # Unsupported region raises ValueError
        with self.assertRaises(ValueError) as ctx:
            client.node_create(region="unsupported-reg")
        self.assertIn("Unsupported region 'unsupported-reg'", str(ctx.exception))
        self.assertIn("us-west-1", str(ctx.exception))

        # Unsupported region on vpc_create raises ValueError
        with self.assertRaises(ValueError) as ctx2:
            client.vpc_create(name="bad-vpc", region="unsupported-reg")
        self.assertIn("Unsupported region 'unsupported-reg'", str(ctx2.exception))

        client.close()

    @patch("httpx.Client")
    def test_node_ssh_cert(self, mock_client_cls):
        mock_client = mock_client_cls.return_value
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "nodeId": "be6eaaa6-28ed-4382-a21a-866e48addf88",
            "host": "lax1-mg1.entic.net",
            "port": 10010,
            "username": "nodepick",
            "certificate": "ssh-ed25519-cert-v01@openssh.com AAAATESTCERT",
            "expiresInSeconds": 300,
        }
        mock_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_resp

        client = NodePickClient(api_key="test-key")
        res = client.node_ssh_cert(
            "be6eaaa6-28ed-4382-a21a-866e48addf88",
            public_key="ssh-ed25519 AAAATESTPUB",
            ttl_seconds=300,
        )
        self.assertEqual(res["host"], "lax1-mg1.entic.net")
        self.assertEqual(res["port"], 10010)
        mock_client.post.assert_called_with(
            "/api/v1/nodes/be6eaaa6-28ed-4382-a21a-866e48addf88/ssh",
            json={"publicKey": "ssh-ed25519 AAAATESTPUB", "ttlSeconds": 300},
        )

        # Without public_key sends empty JSON object
        client.node_ssh_cert("be6eaaa6-28ed-4382-a21a-866e48addf88")
        mock_client.post.assert_called_with(
            "/api/v1/nodes/be6eaaa6-28ed-4382-a21a-866e48addf88/ssh",
            json={},
        )
        client.close()

    @patch("httpx.Client")
    def test_auth_cli_start_and_poll(self, mock_client_cls):
        mock_client = mock_client_cls.return_value
        mock_client.headers = {}

        start_resp = MagicMock()
        start_resp.json.return_value = {
            "deviceCode": "dev-code-1234567890abcdef",
            "userCode": "ABCD-EFGH",
            "verificationUrl": "https://nodepick.ai/cli-auth?code=ABCD-EFGH",
            "expiresInSeconds": 600,
            "intervalSeconds": 3,
        }
        start_resp.raise_for_status = MagicMock()

        poll_pending = MagicMock()
        poll_pending.json.return_value = {"status": "pending"}
        poll_pending.raise_for_status = MagicMock()

        poll_approved = MagicMock()
        poll_approved.json.return_value = {
            "status": "approved",
            "apiKey": "np_live_cli_secret_123",
            "email": "dev@nodepick.ai",
            "orgId": "org_123",
        }
        poll_approved.raise_for_status = MagicMock()

        mock_client.post.side_effect = [start_resp, poll_pending, poll_approved]

        client = NodePickClient()
        start_data = client.auth_cli_start(client_name="np-cli-test")
        self.assertEqual(start_data["userCode"], "ABCD-EFGH")
        self.assertEqual(mock_client.post.call_args_list[0][0][0], "/api/v1/auth/cli/start")
        self.assertEqual(mock_client.post.call_args_list[0][1]["json"], {"clientName": "np-cli-test"})

        p1 = client.auth_cli_poll("dev-code-1234567890abcdef")
        self.assertEqual(p1["status"], "pending")
        self.assertIsNone(client.api_key)

        p2 = client.auth_cli_poll("dev-code-1234567890abcdef")
        self.assertEqual(p2["status"], "approved")
        self.assertEqual(client.api_key, "np_live_cli_secret_123")
        client.close()

    @patch("httpx.Client")
    def test_node_create_free_tier(self, mock_client_cls):
        mock_client = mock_client_cls.return_value
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "vm": {
                "id": "free-vm-1",
                "isFreeTier": True,
                "expiresAt": "2026-12-20T12:00:00.000Z",
                "extendUrl": "https://nodepick.ai/nodes/free-vm-1",
            }
        }
        mock_resp.raise_for_status = MagicMock()
        mock_client.post.return_value = mock_resp

        client = NodePickClient(api_key="test-key")
        node = client.node_create(free=True)

        self.assertEqual(node["id"], "free-vm-1")
        self.assertTrue(node["isFreeTier"])
        payload = mock_client.post.call_args[1]["json"]
        self.assertEqual(payload["tier"], "free")
        self.assertEqual(payload["cpu"], 2)
        self.assertEqual(payload["memory"], 2)
        self.assertEqual(payload["storageGb"], 10)
        client.close()

if __name__ == "__main__":
    unittest.main()
