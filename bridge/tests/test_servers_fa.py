"""Phase FA tests: [servers] config, embedded lookup, lifecycle."""

from __future__ import annotations

import asyncio
import json

import pytest
from aiohttp import ClientSession

from eco_sunshine.config import Config, ServersConfig, load_config
from eco_sunshine.servers.lookup import LookupServer, lookup_response


class TestServersConfig:
    def test_defaults_all_off_except_panel(self):
        cfg = ServersConfig()
        assert cfg.lookup is False and cfg.xmpp is False
        assert cfg.mqtt is False and cfg.conf is False
        assert cfg.http_full_api is False
        assert cfg.panel is True  # native, still on by default
        assert cfg.lookup_port == 8007 and cfg.conf_port == 443

    def test_mqtt_flags_default_on(self):
        from eco_sunshine.config import MQTTConfig

        cfg = MQTTConfig()
        assert cfg.enabled is True and cfg.discovery is True

    def test_parse_toml(self, tmp_path):
        p = tmp_path / "c.toml"
        p.write_text(
            '[servers]\nlookup = true\nhttp_full_api = true\n'
            'announce_ip = "192.168.1.50"\n'
            'lookup_port = 18007\npanel = false\n'
            '[mqtt]\nenabled = false\ndiscovery = false\n')
        cfg = load_config(str(p))
        assert cfg.servers.lookup and cfg.servers.http_full_api
        assert cfg.servers.announce_ip == "192.168.1.50"
        assert cfg.servers.lookup_port == 18007
        assert cfg.servers.panel is False
        assert cfg.mqtt.enabled is False and cfg.mqtt.discovery is False

    def test_no_section(self, monkeypatch):
        # DEEBOT_ANNOUNCE_IP in the environment could fill announce_ip (FE):
        # without it the default config is exactly ServersConfig()
        monkeypatch.delenv("DEEBOT_ANNOUNCE_IP", raising=False)
        assert load_config(None).servers == ServersConfig()


class TestLookupResponse:
    def test_ecomsgnew_no_spaces(self):
        """The robot's parser is strict: compact JSON (Bumper's trick)."""
        r = lookup_response("EcoMsgNew", "192.168.1.50", 5223)
        body = r.text
        assert " " not in body
        assert json.loads(body) == {"ip": "192.168.1.50", "port": 5223, "result": "ok"}

    def test_ecoupdate_to_real(self):
        r = lookup_response("EcoUpdate", "1.2.3.4", 5223)
        d = json.loads(r.text)
        assert d == {"result": "ok", "ip": "47.88.66.164", "port": 8005}

    def test_unknown_empty(self):
        assert json.loads(lookup_response("Nope", "1.2.3.4", 5223).text) == {}


class TestLookupServer:
    async def test_post_lookup_do(self):
        srv = LookupServer("192.168.1.50", xmpp_port=5223, listen="127.0.0.1",
                           port=18007)
        await srv.start()
        try:
            async with ClientSession() as s:
                # JSON (like the robot with wget)
                async with s.post("http://127.0.0.1:18007/lookup.do",
                                  json={"todo": "FindBest",
                                        "service": "EcoMsgNew"}) as r:
                    assert r.status == 200
                    body = await r.text()
                    assert " " not in body
                    assert json.loads(body)["port"] == 5223
                # form-urlencoded (app variant)
                async with s.post("http://127.0.0.1:18007/lookup.do",
                                  data={"todo": "FindBest",
                                        "service": "EcoUpdate"}) as r:
                    assert json.loads(await r.text())["ip"] == "47.88.66.164"
        finally:
            await srv.stop()

    def test_announce_ip_required(self):
        with pytest.raises(ValueError):
            LookupServer("", 5223)


class TestNullPanel:
    async def test_noop(self):
        from eco_sunshine.webpanel import NullPanel

        p = NullPanel()
        await p.start()
        p.build_and_broadcast_map({})
        p.broadcast_raw("x")
        await p.broadcast({"a": 1}, slug="s")  # raises nothing
