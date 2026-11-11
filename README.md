# eco-sunshine — 100% LAN replacement for the Ecovacs cloud with Home Assistant integration

[![CI](https://github.com/Dahrkael/eco-sunshine/actions/workflows/ci.yml/badge.svg)](https://github.com/Dahrkael/eco-sunshine/actions/workflows/ci.yml)

Self-hosted service that removes the dependency on Ecovacs' backend for
Deebot robots (both old ones using XMPP and new ones using MQTT)
by replacing the official cloud with a single service of your own:
bootstrap (lookup), XMPP, MQTT broker, legacy-app API and web panel, plus
a Home Assistant integration with separate entities for each added robot and a live map card.

The bridge supports **48 XMPP models** (detected by JID) and **eco-ng
MQTT** robots (T8+; known class ids + generic fallback). A single `serve`
handles both protocols simultaneously: same panel, same HA entities.

## Architecture

```
legacy robot ────XMPP :5223───►┐
eco-ng robot ──MQTT :8883───►┤  bridge = MONOLITH (lookup :8007, XMPP,
                             │  TLS MQTT broker, panel :8181, conf :443*)
Legacy "Ecovacs" app ───────►┘  *off by default (to pair newer robots:
                                 `servers.conf = true` + 443)

bridge ──► map decoder → MQTT (HA discovery) ──► mosquitto :1883
```
TLS certificates are auto-generated on clean installs; existing
ones are never touched.

## Quickstart (fresh clone)

```bash
git clone <repo> && cd eco-sunshine
cp .env.example .env          # edit: BUMPER_ANNOUNCE_IP = this host's LAN IP
docker compose up -d          # bridge + mosquitto (prebuilt image from ghcr.io)
```

The panel is at `http://<host>:8181`. Before a robot can find the bridge
you also need the **DNS setup** (Pi-hole section below) — robots resolve
Ecovacs domains and must land on your host.

Requirements: Docker + docker compose, a DNS you control (Pi-hole
recommended), Python ≥3.10 only for development/CLI use without Docker.

## Bridge (Python ≥3.10, see `bridge/`)

```bash
cd bridge
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m eco_sunshine serve -c ../configs/bridge-dev.toml --mqtt
# panel: http://localhost:8282 | HA: discovery on mosquitto :1883

.venv/bin/python -m eco_sunshine probe-mqtt --ca-file ../data/certs/ca.crt   # eco-ng diagnostics
python tools/mock_mqtt_robot.py    # synthetic T9 AIVI robot (eco-ng/MQTT), no hardware needed
.venv/bin/python -m pytest         # suite (decoders, assembler, state, routing)
```

## Operation (dev/prod notes)

Deployment is **two containers**: the bridge (everything embedded:
lookup+XMPP+MQTT broker+panel) and mosquitto — see Quickstart above for
the fresh-clone flow.

```bash
cd eco-sunshine
docker compose up -d                  # bridge + mosquitto
docker logs -f eco-sunshine           # embedded servers + robots
```

The compose file pulls `ghcr.io/dahrkael/eco-sunshine` (linux/amd64 +
linux/arm64) published by CI: `latest` = newest version tag, `unstable` =
tip of `main`, `X.Y`/`X.Y.Z` = releases. To build from source instead:

```bash
docker compose -f docker-compose.yml -f compose.build.yml up -d --build
```

Ports published: 5223 (XMPP), 8007 (lookup; full Bumper API when
`servers.http_full_api`), 8883 (eco-ng MQTT), 8181 (panel).
Port 443 (the app API) is **commented out** in the compose file:
publish it only if you enable `servers.conf` — see "Using the Ecovacs app against the bridge".

- `BUMPER_ANNOUNCE_IP` (`.env`) = the IP the bridge announces to the robot
  as its server (via `DEEBOT_ANNOUNCE_IP` → `servers.announce_ip`; the
  toml can pin it and wins).
- Certs: `./data/certs` mounted RW — on a clean install the bridge
  auto-generates CA+cert on first boot (robots must then pair against
  that CA). If they already exist (migration from Bumper) they are NOT
  touched: the robots keep trusting the legacy CA.
- Persistent state in `./data/bridge/` (map, positions, registry) — do
  not commit it (`data/` is in `.gitignore`).
- **Bumper legacy** (rollback/comparison during the transition):
  `docker compose --profile legacy up -d bumper` — never alongside the
  bridge (same published ports). With `[servers]` off in the toml, the
  bridge goes back to being a pure client of that Bumper.

## DNS (Pi-hole) — do this BEFORE pairing the robot

Recommended option (wildcard, proof against future subdomains — the app
gets its domains dynamically from the backend, no exact list can be
trusted):

**1. Custom dnsmasq (wildcard)**: `docs/pihole/99-deebot-bumper.conf`.
   It redirects:

```
ecouser.net / ecovacs.com / ecovacs.net  →  192.0.2.10
```

   ⚠️ **Pi-hole v6 does not read `/etc/dnsmasq.d/` by default**: apply it
   via `Settings → All settings (expert) → Miscellaneous → dnsmasq_lines`
   (paste the 3 lines; it persists in pihole.toml) or by enabling
   `etc_dnsmasq_d` + mounting the file as a volume.

2. Local DNS Records alternative (GUI, ~40 exact domains):
   `docs/pihole/local-dns-records.md` + an anti-leak blocklist regex.

The Android phone (legacy "Ecovacs" app) must resolve through the
Pi-hole: Wi-Fi → advanced options → private DNS/IP = the Pi-hole's IP.

## Adding a robot

With the DNS already pointing at the bridge (see above):

- **Robot already configured** (it was paired with the Ecovacs cloud at
  some point): just restart it. It resolves the Ecovacs domains to your
  host and connects to the bridge — no app involved. Watch it appear in
  `docker logs -f eco-sunshine`, the panel and Home Assistant.
- **New robot**: it needs the legacy "Ecovacs" app ONCE, to receive your
  WiFi credentials — enable the app API as described in the next section,
  put the robot in pairing mode (WiFi button until it blinks/speaks) and
  add it from the app. The app is not needed after that. There is also an
  app-less alternative — connect to the robot's own AP and POST the
  credentials via `rcp.do` (`SetApConfig`) — documented in
  `docs/protocol.md`.

## Home Assistant

There are three supported ways to connect the bridge to HA:

- **MQTT discovery (default)** — the bridge publishes HA entities over
  mosquitto: vacuum, map camera, consumables, stats, per-room clean
  buttons, water select and DND/silent switches. No custom component
  needed.
- **Native `ecovacs` integration (self-hosted)** — HA talks to the full
  Bumper-compatible API on `http://<bridge>:8007` and to the embedded
  MQTT broker on `mqtts://<bridge>:8883`. Enable
  `servers.http_full_api = true` and, to avoid duplicate entities, set
  `mqtt.enabled = false`.
- **Bumper legacy** — run the vendored Bumper under the `legacy`
  profile and use HA's native integration against it. It cannot run
  alongside the bridge (same ports).

The complete guide — config matrix, native HA setup, DNS for XMPP
robots, custom Lovelace cards, entity/topic contract, cleanup of
retained discovery topics and troubleshooting — lives in
**[HOME_ASSISTANT.md](HOME_ASSISTANT.md)**.

## Using the Ecovacs app against the bridge (optional)

The **legacy "Ecovacs" app** (XMPP robots) can log in, list the robots
and send commands against the bridge. Supported:
**only the legacy app** — the modern one (Ecovacs Home) signs its
requests with HMAC (`X-ECO-SIGN`) and is not implemented.

1. `configs/bridge.toml`: uncomment `conf = true` under `[servers]`.
2. `docker-compose.yml`: uncomment the bridge's `- "443:443"` mapping.
3. `docker compose up -d` and reinstall/open the legacy app on
   the phone (the Pi-hole DNS already redirects `*.ecovacs.com`/
   `*.ecouser.net` to the bridge; the app will install the certificate's
   CA if needed — the same CA the pairing flow already uses).
4. Log in with any account (use_auth=False, like Bumper): the app does
   `user/login` → `user/getAuthCode` → `user.do loginByItToken` →
   `user.do GetDeviceList` (the bots registered via XMPP/MQTT) and
   connects over XMPP to the embedded :5223.

## References

- Bumper: https://github.com/bmartin5692/bumper (docs: bumper.readthedocs.io)
- sucks + bmartin5692's fork (the historical XMPP client, basis of ha_ecovacs_bumper)

## License

**GPL-3.0** — see [LICENSE](LICENSE) and [NOTICE](NOTICE).

This project vendors [bumper](https://github.com/bmartin5692/bumper)
(GPL-3.0) and its embedded XMPP server, legacy-app API and MQTT auth
derive from it, so the copyleft applies to the whole distribution.
