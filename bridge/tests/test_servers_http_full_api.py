"""HA self-hosted wiring: full Bumper API on :8007 over plain HTTP."""

from __future__ import annotations

import json
import socket

from aiohttp import ClientSession, TCPConnector

from eco_sunshine.config import Config
from eco_sunshine.serve import Service


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_config(*, http_full_api: bool, lookup: bool = True) -> Config:
    cfg = Config()
    cfg.servers.panel = False
    cfg.servers.listen = "127.0.0.1"
    cfg.servers.lookup = lookup
    cfg.servers.http_full_api = http_full_api
    cfg.servers.lookup_port = free_port()
    cfg.servers.announce_ip = "127.0.0.1"
    return cfg


async def test_http_full_api_replaces_lookup_and_serves_ha_flow():
    cfg = make_config(http_full_api=True)
    svc = Service(cfg, None)
    await svc._start_embedded_servers()
    try:
        assert "http_full_api" in svc.embedded
        assert "lookup" not in svc.embedded
        base = f"http://127.0.0.1:{cfg.servers.lookup_port}"
        async with ClientSession() as s:
            # robot bootstrap still lives in the same app
            async with s.post(f"{base}/lookup.do", json={
                    "todo": "FindBest", "service": "EcoMsgNew"}) as r:
                text = await r.text()
            assert json.loads(text) == {
                "ip": "127.0.0.1", "port": 5223, "result": "ok"}

            # deebot-client login (the exact path HA uses)
            login = (
                "/v1/private/us/en/HA-test/global_e/3.14.0/"
                "google_play/1/user/login")
            async with s.get(f"{base}{login}", params={
                    "account": "ha@example.com", "password": "x"}) as r:
                body = await r.json()
            assert r.status == 200 and body["code"] == "0000"
            assert body["data"]["uid"] == "fuid_tmpuser"

            # and the second device-list endpoint deebot-client requires
            async with s.post(f"{base}/api/appsvr/app.do", json={
                    "userid": "fuid_tmpuser",
                    "todo": "GetGlobalDeviceList"}) as r:
                body = await r.json()
            assert r.status == 200 and body["ret"] == "ok"
    finally:
        await svc._stop_embedded_servers()


async def test_native_ha_rest_contract():
    """The exact REST sequence used by deebot-client 18.7.0 / HA."""
    cfg = make_config(http_full_api=True)
    svc = Service(cfg, None)
    await svc._start_embedded_servers()
    try:
        svc.registry.bot_add("E00010571234567890ab", "legacy-did",
                             "yna5xh", "atom", "eco-legacy")
        base = f"http://127.0.0.1:{cfg.servers.lookup_port}"
        devid = "HA-test"
        login_path = (f"/v1/private/us/en/{devid}/global_e/3.14.0/"
                      "google_play/1/user/login")
        async with ClientSession() as s:
            async with s.get(f"{base}{login_path}", params={
                    "account": "ha@example.com", "password": "x",
                    "authSign": "x", "authAppkey": "x"}) as r:
                login = await r.json()
            assert login["code"] == "0000"
            token, uid = login["data"]["accessToken"], login["data"]["uid"]

            async with s.get(f"{base}/v1/global/auth/getAuthCode", params={
                    "uid": uid, "accessToken": token,
                    "bizType": "ECOVACS_IOT", "deviceId": devid}) as r:
                auth = await r.json()
            assert auth["code"] == "0000"
            authcode = auth["data"]["authCode"]

            async with s.post(f"{base}/api/users/user.do", json={
                    "edition": "ECOGLOBLE", "userId": uid, "token": authcode,
                    "realm": "ecouser.net", "resource": devid,
                    "org": "ECOWW", "last": "", "country": "US",
                    "todo": "loginByItToken"}) as r:
                body = await r.json()
            assert body["result"] == "ok" and body["userId"] == uid

            async with s.post(f"{base}/api/users/user.do", json={
                    "userid": uid, "todo": "GetDeviceList"}) as r:
                body = await r.json()
            assert body["result"] == "ok"
            assert {d["did"] for d in body["devices"]} == {"legacy-did"}

            async with s.post(f"{base}/api/appsvr/app.do", json={
                    "userid": uid, "todo": "GetGlobalDeviceList"}) as r:
                body = await r.json()
            assert body["ret"] == "ok"
            assert {d["did"] for d in body["devices"]} == {"legacy-did"}
    finally:
        await svc._stop_embedded_servers()


async def test_lookup_flag_still_uses_lookup_only_server():
    cfg = make_config(http_full_api=False)
    svc = Service(cfg, None)
    await svc._start_embedded_servers()
    try:
        assert "lookup" in svc.embedded
        assert "http_full_api" not in svc.embedded
        base = f"http://127.0.0.1:{cfg.servers.lookup_port}"
        async with ClientSession() as s:
            async with s.get(
                    f"{base}/v1/private/us/en/HA-test/global_e/3.14.0/"
                    "google_play/1/user/login") as r:
                assert r.status == 404
    finally:
        await svc._stop_embedded_servers()


async def test_http_full_api_starts_even_with_lookup_false():
    cfg = make_config(http_full_api=True, lookup=False)
    svc = Service(cfg, None)
    await svc._start_embedded_servers()
    try:
        assert "http_full_api" in svc.embedded
        base = f"http://127.0.0.1:{cfg.servers.lookup_port}"
        async with ClientSession() as s:
            async with s.post(f"{base}/lookup.do", json={
                    "todo": "FindBest", "service": "EcoMsgNew"}) as r:
                assert json.loads(await r.text())["result"] == "ok"
    finally:
        await svc._stop_embedded_servers()


async def test_http_full_api_and_tls_conf_share_the_registry(tmp_path):
    cfg = make_config(http_full_api=True)
    cfg.servers.conf = True
    cfg.servers.conf_port = free_port()
    cfg.servers.ca_file = str(tmp_path / "ca.crt")
    cfg.servers.server_cert = str(tmp_path / "server.crt")
    cfg.servers.server_key = str(tmp_path / "server.key")
    svc = Service(cfg, None)
    await svc._start_embedded_servers()
    try:
        assert "http_full_api" in svc.embedded and "conf" in svc.embedded
        login = ("/v1/private/us/en/HA-test/global_e/3.14.0/"
                 "google_play/1/user/login")
        async with ClientSession() as s:
            async with s.get(
                    f"http://127.0.0.1:{cfg.servers.lookup_port}{login}") as r:
                assert r.status == 200
                assert (await r.json())["code"] == "0000"
        async with ClientSession(connector=TCPConnector(ssl=False)) as s:
            async with s.get(
                    f"https://127.0.0.1:{cfg.servers.conf_port}{login}") as r:
                assert r.status == 200
                assert (await r.json())["code"] == "0000"
    finally:
        await svc._stop_embedded_servers()


def test_service_propagates_mqtt_flags():
    cfg = make_config(http_full_api=True)
    cfg.mqtt.enabled = False
    cfg.mqtt.discovery = False
    svc = Service(cfg, None)
    assert svc.pub.enabled is False
    assert svc.pub.discovery is False
