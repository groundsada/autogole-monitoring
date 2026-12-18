"""Unit tests for the SiteRM topology service.

Run with: PYTHONPATH=<siterm>/src/python python3 test_topoproxy.py
"""

import json
import os
import tempfile
import time
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import sensomodel
import topoproxy

TOPOLOGY = {
    "s0": {
        "DeviceInfo": {"type": "switch", "name": "s0"},
        "topo": {
            "Ethernet1": {"device": "h0", "port": "eth0", "bandwidth": 100000},
            "Ethernet9": {"device": "wan0", "port": {"isAlias": "urn:ogf:network:sw9:2020:s1:Ethernet9"}, "localport": "Ethernet9", "bandwidth": 400000},
        },
    },
    "h0": {"DeviceInfo": {"type": "server", "name": "h0"}, "topo": {"eth0": {"device": "s0", "port": "Ethernet1", "bandwidth": 100000}}},
    "wan0": {"DeviceInfo": {"type": "cloud", "name": "urn:ogf:network:sw9:2020:s1:Ethernet9"}, "topo": {"Eth1": {"device": "s0", "port": {"isAlias": "urn:ogf:network:sw9:2020:s1:Ethernet9"}}}},
}

PEER_TOPOLOGY = {
    "s1": {
        "DeviceInfo": {"type": "switch", "name": "s1"},
        "topo": {"Ethernet9": {"device": "wan1", "port": {"isAlias": "urn:ogf:network:sw9:2020:s1:Ethernet9"}, "localport": "Ethernet9", "bandwidth": 400000}},
    },
    "wan1": {"DeviceInfo": {"type": "cloud", "name": "urn:ogf:network:sw9:2020:s1:Ethernet9"}, "topo": {"Eth1": {"device": "s1", "port": {"isAlias": "urn:ogf:network:sw9:2020:s1:Ethernet9"}}}},
}


class TestMerge(unittest.TestCase):
    """Merging the topologies of several sites."""

    def test_devices_are_prefixed_with_their_site(self):
        merged = topoproxy.mergeTopologies({"SITE_A": TOPOLOGY}, {})
        self.assertIn("SITE_A:s0", merged)
        self.assertIn("SITE_A:h0", merged)

    def test_a_peer_site_becomes_a_direct_link(self):
        merged = topoproxy.mergeTopologies({"SITE_A": TOPOLOGY, "SITE_B": PEER_TOPOLOGY}, {"SITE_B": "sw9"})
        peers = [name for name, entry in merged.items() if name.startswith("SITE_A:s0") or name.startswith("SITE_B:s1")]
        self.assertEqual(sorted(peers), ["SITE_A:s0", "SITE_B:s1"])
        # The direct link is kept on the side that reported the peer port.
        links = merged["SITE_B:s1"]["topo"]
        self.assertTrue(any(link.get("device") == "SITE_A:s0" for link in links.values()), links)

    def test_collapsing_keeps_one_node_per_site(self):
        merged = topoproxy.mergeTopologies({"SITE_A": TOPOLOGY, "SITE_B": PEER_TOPOLOGY}, {})
        collapsed = topoproxy.collapseSites(merged, ["SITE_A", "SITE_B"], ())
        sites = [name for name, entry in collapsed.items() if entry["DeviceInfo"]["type"] == "site"]
        self.assertEqual(sorted(sites), ["SITE_A", "SITE_B"])

    def test_an_expanded_site_keeps_its_devices(self):
        merged = topoproxy.mergeTopologies({"SITE_A": TOPOLOGY, "SITE_B": PEER_TOPOLOGY}, {})
        collapsed = topoproxy.collapseSites(merged, ["SITE_A", "SITE_B"], ("SITE_A",))
        self.assertIn("SITE_A:s0", collapsed)
        self.assertNotIn("SITE_B:s1", collapsed)

    def test_cross_site_connections_are_counted(self):
        merged = topoproxy.mergeTopologies({"SITE_A": TOPOLOGY, "SITE_B": PEER_TOPOLOGY}, {"SITE_B": "sw9"})
        connections = topoproxy.siteConnections(merged)
        self.assertTrue(connections, connections)
        self.assertEqual((connections[0]["source"], connections[0]["target"]), ("SITE_A", "SITE_B"))
        self.assertGreaterEqual(connections[0]["links"], 1)


class TestSites(unittest.TestCase):
    """Site discovery and the frontend URL rules."""

    def test_frontend_url_rules(self):
        self.assertEqual(topoproxy._frontendUrl("example.org"), "https://example.org")  # pylint: disable=protected-access
        self.assertEqual(topoproxy._frontendUrl("https://example.org/"), "https://example.org")  # pylint: disable=protected-access
        self.assertIsNone(topoproxy._frontendUrl("http://example.org"))  # pylint: disable=protected-access
        self.assertIsNone(topoproxy._frontendUrl("127.0.0.1"))  # pylint: disable=protected-access
        self.assertIsNone(topoproxy._frontendUrl(""))  # pylint: disable=protected-access

    def test_sites_are_discovered_from_the_config_checkout(self):
        with tempfile.TemporaryDirectory() as work:
            siteDir = os.path.join(work, "T2_US_TEST")
            os.makedirs(os.path.join(siteDir, "FE"))
            with open(os.path.join(siteDir, "mapping.yaml"), "w", encoding="utf-8") as fd:
                fd.write("T2_US_TEST:\n  type: FE\n  config: FE\n")
            with open(os.path.join(siteDir, "FE", "main.yaml"), "w", encoding="utf-8") as fd:
                fd.write("general:\n  webdomain: fe.example.org\n  sitename: T2_US_TEST\nT2_US_TEST:\n  domain: example.org\n  latitude: 32.0\n  longitude: -117.0\n")
            tokenDir = os.path.join(work, "tokens")
            os.makedirs(tokenDir)
            sites = topoproxy.loadSites(work, tokenDir)
            self.assertEqual(list(sites), ["T2_US_TEST"])
            self.assertEqual(sites["T2_US_TEST"].base, "https://fe.example.org")
            self.assertEqual(sites["T2_US_TEST"].latitude, 32.0)
            self.assertTrue(sites["T2_US_TEST"].tokenFile.endswith("oidc-t2_us_test.token"))

    def test_a_disabled_site_is_skipped(self):
        with tempfile.TemporaryDirectory() as work:
            siteDir = os.path.join(work, "T2_US_TEST")
            os.makedirs(os.path.join(siteDir, "FE"))
            with open(os.path.join(siteDir, "disabled"), "w", encoding="utf-8") as fd:
                fd.write("off\n")
            with open(os.path.join(siteDir, "mapping.yaml"), "w", encoding="utf-8") as fd:
                fd.write("T2_US_TEST:\n  type: FE\n  config: FE\n")
            self.assertEqual(topoproxy.loadSites(work, work), {})


class TestPages(unittest.TestCase):
    """The pages and assets the service serves."""

    def test_viewer_page_escapes_the_diagram(self):
        diagram = {"title": "</script><script>alert(1)</script>", "nodes": [], "edges": [], "marks": [], "cards": []}
        page = topoproxy.viewerPage(diagram, "x").decode()
        self.assertNotIn("</script><script>alert(1)", page)
        self.assertIn("\\u003c/script", page)

    def test_viewer_page_carries_the_diagram_and_the_viewer(self):
        page = topoproxy.viewerPage({"title": "t", "nodes": [], "edges": [], "marks": [], "cards": []}, "t").decode()
        self.assertIn('id="siterm-diagram"', page)
        self.assertIn("assets/topology.bundle.js", page)
        self.assertIn("assets/topology.bundle.css", page)

    def test_the_stylesheet_points_at_the_fonts_next_to_it(self):
        with tempfile.TemporaryDirectory() as work:
            with open(os.path.join(work, "topology.bundle.css"), "w", encoding="utf-8") as fd:
                fd.write("@font-face { src: url(/assets/fonts/jetbrains-mono-0.woff2); }")
            previous = topoproxy.VIEWER_DIR
            topoproxy.VIEWER_DIR = work
            try:
                body, contentType = topoproxy.serveAsset("topology.bundle.css")
            finally:
                topoproxy.VIEWER_DIR = previous
            self.assertEqual(contentType, "text/css; charset=utf-8")
            self.assertIn(b"url(fonts/jetbrains-mono-0.woff2)", body)

    def test_a_missing_asset_is_not_served(self):
        body, contentType = topoproxy.serveAsset("does-not-exist.js")
        self.assertIsNone(body)
        self.assertIsNone(contentType)


class TestSiteFilter(unittest.TestCase):
    """The site pattern of the combined view."""

    def test_only_the_matching_sites_stay(self):
        merged = topoproxy.mergeTopologies({"SITE_A": TOPOLOGY, "SITE_B": PEER_TOPOLOGY}, {"SITE_B": "sw9"})
        filtered = topoproxy.filterSites(merged, "SITE_A")
        self.assertIn("SITE_A:s0", filtered)
        self.assertNotIn("SITE_B:s1", filtered)

    def test_a_pattern_that_matches_nothing_keeps_the_diagram_empty(self):
        merged = topoproxy.mergeTopologies({"SITE_A": TOPOLOGY}, {})
        self.assertEqual(topoproxy.filterSites(merged, "NOPE"), {})

    def test_an_invalid_pattern_keeps_everything(self):
        merged = topoproxy.mergeTopologies({"SITE_A": TOPOLOGY}, {})
        self.assertEqual(topoproxy.filterSites(merged, "["), merged)


class TestAuth(unittest.TestCase):
    """Basic auth."""

    def test_authorized_without_a_password(self):
        self.assertTrue(topoproxy.authorized(None))

    def test_authorized_with_the_configured_password(self):
        import base64  # pylint: disable=import-outside-toplevel

        topoproxy.AUTH_USER = "grafana"
        topoproxy.AUTH_PASSWORD = "secret"
        try:
            header = "Basic " + base64.b64encode(b"grafana:secret").decode()
            self.assertTrue(topoproxy.authorized(header))
            self.assertFalse(topoproxy.authorized("Basic " + base64.b64encode(b"grafana:wrong").decode()))
            self.assertFalse(topoproxy.authorized(None))
        finally:
            topoproxy.AUTH_USER = ""
            topoproxy.AUTH_PASSWORD = ""


class StubFrontend(BaseHTTPRequestHandler):
    """A Frontend that answers the calls the service makes."""

    def do_GET(self):  # pylint: disable=invalid-name
        """Answer one request."""
        path = self.path.split("?")[0]
        if not self.headers.get("Authorization"):
            self.send_response(401)
            body = b"unauthorized"
        elif path.endswith("/topo/graph"):
            body = json.dumps({"title": "stub", "subtitle": "s", "nodes": [], "edges": [], "marks": [], "cards": []}).encode()
            self.send_response(200)
        elif path.endswith("/topo/gettopology"):
            body = json.dumps(TOPOLOGY).encode()
            self.send_response(200)
        else:
            self.send_response(404)
            body = b"{}"
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        """Keep the test output clean."""


class TestAgainstAFrontend(unittest.TestCase):
    """The service against a Frontend that answers."""

    @classmethod
    def setUpClass(cls):
        """Start the stub Frontend."""
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), StubFrontend)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.tokenDir = tempfile.mkdtemp()
        with open(os.path.join(cls.tokenDir, "oidc-stub.token"), "w", encoding="utf-8") as fd:
            fd.write("test-token")
        cls.repoDir = tempfile.mkdtemp()
        siteDir = os.path.join(cls.repoDir, "STUB")
        os.makedirs(os.path.join(siteDir, "FE"))
        with open(os.path.join(siteDir, "mapping.yaml"), "w", encoding="utf-8") as fd:
            fd.write("STUB:\n  type: FE\n  config: FE\n")
        with open(os.path.join(siteDir, "FE", "main.yaml"), "w", encoding="utf-8") as fd:
            fd.write(f"general:\n  webdomain: 127.0.0.1:{cls.server.server_address[1]}\n  sitename: STUB\nSTUB:\n  domain: stub\n")
        cls.sites = topoproxy.SiteMap(cls.repoDir, cls.tokenDir)
        cls.sites.sites = {"STUB": topoproxy.SiteTarget(f"http://127.0.0.1:{cls.server.server_address[1]}", os.path.join(cls.tokenDir, "oidc-stub.token"), "stub", 1.0, 2.0)}
        cls.sites.nextScan = time.time() + 3600
        cls.cache = topoproxy.TopologyCache(cls.sites)

    @classmethod
    def tearDownClass(cls):
        """Stop the stub Frontend."""
        cls.server.shutdown()

    def test_the_diagram_of_a_site_is_fetched_and_served(self):
        status, page, contentType = self.cache.get("STUB", "")
        self.assertEqual(contentType, "text/html; charset=utf-8")
        self.assertEqual(status, 200)
        self.assertIn(b"siterm-diagram", page)

    def test_an_unknown_site_is_not_found(self):
        status, _, _ = self.cache.get("NOPE", "")
        self.assertEqual(status, 404)

    def test_the_combined_view_merges_the_sites(self):
        globalTopology = topoproxy.GlobalTopology(self.sites)
        globalTopology._refresh()  # pylint: disable=protected-access
        status, page, contentType = globalTopology.get((), True)
        self.assertEqual(contentType, "text/html; charset=utf-8")
        self.assertEqual(status, 200)
        self.assertIn(b"siterm-diagram", page)



class TestModel(unittest.TestCase):
    """Reading a SENSE-O model and turning it into a topology."""

    def test_nodes_ports_and_links(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "model-fixture.ttl"), encoding="utf-8") as fd:
            model = sensomodel.load(fd.read())
        self.assertEqual(len(model.nodes), 1)
        # The peer port has no node in this slice, so it is not a port here.
        self.assertEqual(len(model.ports), 2)
        self.assertEqual(len(model.links), 1)
        devices = sensomodel.devices(model)
        self.assertIn("sw0", devices)
        self.assertIn("core0", devices)
        # The link is reported by one side only; the other side still becomes a device.
        self.assertEqual(devices["sw0"]["topo"]["port1"]["device"], "core0")
        self.assertEqual(devices["sw0"]["topo"]["port1"]["bandwidth"], 100000000000)
        # A port without a link is not part of the topology.
        self.assertNotIn("port2", devices["sw0"]["topo"])

    def test_a_child_port_is_not_a_port(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "model-fixture.ttl"), encoding="utf-8") as fd:
            model = sensomodel.load(fd.read())
        # The service of a port is not a port itself.
        self.assertNotIn("site:sw0:port1:service+bw", model.ports)

    def test_collapsing_keeps_the_shared_devices(self):
        merged = {
            "sw0": {"DeviceInfo": {"type": "switch", "name": "sw0"}, "topo": {"port1": {"device": "core0", "port": "port9", "bandwidth": 1}}},
            "h0": {"DeviceInfo": {"type": "server", "name": "h0"}, "topo": {}},
            "core0": {"DeviceInfo": {"type": "server", "name": "core0"}, "topo": {"port9": {"device": "sw0", "port": "port1", "bandwidth": 1}}},
        }
        owners = {"sw0": {"A"}, "h0": {"A"}, "core0": {"A", "B"}}
        collapsed = topoproxy.ModelTopology._collapse(merged, owners)
        self.assertIn("A", collapsed)
        self.assertNotIn("sw0", collapsed)
        # A device two sites reach stays, and the links now point at the site node.
        self.assertEqual(collapsed["core0"]["DeviceInfo"]["type"], "cloud")
        self.assertEqual(collapsed["core0"]["topo"]["port9"]["device"], "A")

class TestModelTopology(unittest.TestCase):
    """The combined diagram built from the models."""

    class FakeSites:
        """A site map with one site."""

        def all(self):
            """Return the one site."""
            return {"SITE_A": topoproxy.SiteTarget("https://fe.example", "/tmp/token", "example", 1.0, 2.0)}

    def test_the_combined_view_comes_from_the_models(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "model-fixture.ttl"), encoding="utf-8") as fd:
            model = fd.read()
        topology = topoproxy.ModelTopology(self.FakeSites())
        topology._fetchModel = lambda site, target: model
        status, body, contentType = topology.get(False, True)
        self.assertEqual(status, 200)
        self.assertEqual(contentType, "application/json")
        payload = json.loads(body)
        # A device only this site reaches is folded into the site node.
        labels = sorted(node["label"] for node in payload["nodes"])
        self.assertEqual(labels, ["SITE_A"])
        self.assertEqual(payload["sites"], ["SITE_A"])

    def test_the_full_view_keeps_every_device(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "model-fixture.ttl"), encoding="utf-8") as fd:
            model = fd.read()
        topology = topoproxy.ModelTopology(self.FakeSites())
        topology._fetchModel = lambda site, target: model
        status, body, _ = topology.get(True, True)
        self.assertEqual(status, 200)
        labels = sorted(node["label"] for node in json.loads(body)["nodes"])
        self.assertEqual(labels, ["core0", "sw0"])

    def test_a_site_pattern_limits_the_view(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "model-fixture.ttl"), encoding="utf-8") as fd:
            model = fd.read()
        topology = topoproxy.ModelTopology(self.FakeSites())
        topology._fetchModel = lambda site, target: model
        status, body, _ = topology.get(False, True, "NOPE")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["nodes"], [])



if __name__ == "__main__":
    unittest.main()
