# Home Assistant integration guide

The bridge can reach Home Assistant in several ways. Pick **one** of the
first two paths: they create different entities for the same robots, so
running both at once produces duplicate devices.

| Path | HA side | Bridge side | Best for |
|---|---|---|---|
| **A. MQTT discovery** (default) | MQTT integration | `[mqtt] enabled=true`, `discovery=true` | The bridge's entities, map camera, room buttons and custom cards |
| **B. Native `ecovacs` integration** | Official Ecovacs integration, self-hosted mode | `servers.http_full_api=true`, `[mqtt] enabled=false` | Native HA entities (model-dependent), no bridge discovery |
| **C. Bumper legacy** | Official Ecovacs integration, self-hosted mode | Vendored Bumper under the `legacy` profile | Native HA without running the bridge |
| **D. Native + bridge data topics** | Official Ecovacs integration | `servers.http_full_api=true`, `[mqtt] enabled=true`, `discovery=false` | Native entities plus raw bridge topics for Node-RED/other consumers |

---

## Ports and responsibilities

| Port | Service | Used by |
|---|---|---|
| `8007` HTTP | Robot lookup (`/lookup.do`). With `servers.http_full_api=true`: **full Bumper API** (lookup + login/getAuthCode/user.do + appsvr) | Robots, native HA REST |
| `8883` TLS | Embedded MQTT broker (eco-ng robots) | T8+ robots, native HA MQTT client |
| `5223` | Embedded XMPP server (legacy robots) | 930-era robots, native HA `py-sucks` client |
| `443` TLS | Optional Ecovacs app API (`servers.conf`) | Legacy "Ecovacs" app only |
| `1883` | External mosquitto, bridge's HA publisher | HA MQTT discovery and custom cards |
| `8181` | Bridge web panel | Browser |

Three different MQTT blocks are involved. Do not confuse them:

| Config | What it is | Used for |
|---|---|---|
| `[servers] mqtt` | Embedded broker on `:8883` | The robots connect here |
| `[bumper_mqtt]` | The bridge's **client** to that broker | The bridge polls/controls T8+ robots |
| `[mqtt]` | The bridge's **publisher** to mosquitto `:1883` | HA MQTT discovery, state/map topics, cards, MQTT commands |

The `--mqtt` CLI flag enables `[bumper_mqtt]` (the robot transport). It
does **not** enable or disable HA MQTT discovery. Use
`[mqtt] enabled` / `[mqtt] discovery` for that.

---

## Path A — MQTT discovery (default)

### Requirements

- Mosquitto (or any MQTT broker) reachable by both the bridge and HA.
- HA's built-in **MQTT** integration configured.
- The bridge's `[mqtt]` publisher enabled.

### Bridge config

```toml
[servers]
lookup = true       # :8007 robot bootstrap
xmpp = true         # :5223 legacy robots
mqtt = true         # :8883 embedded broker for eco-ng robots

[mqtt]
host = "mosquitto"
port = 1883
base_topic = "deebot"
enabled = true
discovery = true
```

The compose file already publishes `1883`, `5223`, `8007` and `8883`.

### What you get

One HA device per robot with:

- `vacuum.<slug>` — state, start/pause/dock/locate/spot, battery, fan speed
- `camera.<slug>_map` — map PNG
- consumable sensors (brush, side brush, dust case, air filter)
- error, firmware, cleaning time/area/count sensors
- reset-lifespan buttons
- one clean button per mapped room
- DND and silent-mode switches
- water-flow select on mopping models

Entity ids derive from the robot name (for example
`vacuum.deebot_ozmo_930`). The full topic contract lives in
[`docs/home-assistant.md`](docs/home-assistant.md).

### Custom Lovelace cards (optional)

The `hass/` directory contains a live map card, a control card and a
status card. They use the bridge's MQTT topics and its `slug` attribute.

```bash
cp hass/ecovacs-card-common.js  <ha-config>/www/ecovacs/
cp hass/ecovacs-map-card.js     <ha-config>/www/ecovacs/
cp hass/ecovacs-control-card.js <ha-config>/www/ecovacs/
cp hass/ecovacs-status-card.js  <ha-config>/www/ecovacs/
```

`<ha-config>` is the folder containing `configuration.yaml`; create
`www/ecovacs/` if needed. Add the resources under **Settings →
Dashboards → ⋮ → Resources** (or in YAML):

```yaml
resources:
  - url: /local/ecovacs/ecovacs-card-common.js
    type: module
  - url: /local/ecovacs/ecovacs-map-card.js
    type: module
  - url: /local/ecovacs/ecovacs-control-card.js
    type: module
  - url: /local/ecovacs/ecovacs-status-card.js
    type: module
```

Example card:

```yaml
type: custom:ecovacs-map-card
entity: vacuum.deebot_ozmo_930
height: 420
```

A complete view is in [`hass/dashboard-example.yaml`](hass/dashboard-example.yaml).

Notes:

- The map card subscribes to MQTT over the HA websocket and needs an
  **admin** user (HA gates `mqtt/subscribe`).
- If you changed `base_topic` in the bridge config, set `base_topic` on
  the card too.
- The map appears after the first `map_data` publication (retained). Run
  a clean once if it is empty.

---

## Path B — Native `ecovacs` integration (self-hosted, `:8007`)

HA's official `ecovacs` integration has a **self-hosted** mode designed
for Bumper. It uses `deebot-client` for eco-ng robots and `py-sucks` for
legacy XMPP robots. The bridge exposes the same API surface on `:8007`
plain HTTP when `servers.http_full_api=true`.

> **Scope of "full API"**: the same `ConfServer` surface the bridge
> already serves on `:443` — `/lookup.do`, `/newauth.do`, `user/login`,
> `user/getAuthCode`, `user.do` (loginByItToken/GetDeviceList) and
> `appsvr/app.do` — plus the HA-required `GetGlobalDeviceList`. It is not
> every Bumper plugin (pim catalog, `devmanager.do`, OTA, etc.); HA's
> native integration does not need those.

### Requirements

- The bridge with the embedded servers enabled:
  - `[servers] mqtt=true` for eco-ng robots.
  - `[servers] xmpp=true` for legacy robots.
  - `[servers] http_full_api=true` to serve the REST API on `:8007`.
- `[bumper_mqtt] enabled=true` so the bridge can still poll/control
  eco-ng robots through the embedded broker.
- Publish ports `8007` and `8883` (and `5223` for legacy robots).
- Port `443` is **not** needed for this path.

### Bridge config

```toml
[servers]
lookup = true
http_full_api = true   # full Bumper API on :8007 plain HTTP
xmpp = true            # legacy XMPP robots
mqtt = true            # embedded broker for eco-ng robots
# conf = false         # :443 is only for the legacy app

[mqtt]
enabled = false        # no bridge MQTT discovery: avoids duplicate entities
# discovery = false    # alternative: keep data topics, no HA entities

[bumper_mqtt]
enabled = true
```

`http_full_api=true` replaces the lookup-only listener on `:8007`; the
full API **also** serves `/lookup.do`, so robots keep bootstrapping
normally. If `lookup=false` and `http_full_api=true`, the API still starts
and serves lookup (a warning is logged).

### HA configuration

1. **Settings → Devices & services → Add integration → Ecovacs**.
2. Choose **Self-hosted**.
3. Fill the form:

| Field | Value |
|---|---|
| Username | Any valid email (`ha@example.com`); auth is disabled |
| Password | Any string |
| Country | Your country (the bridge ignores it) |
| REST URL | `http://<bridge-ip>:8007` |
| MQTT URL | `mqtts://<bridge-ip>:8883` |
| Verify MQTT SSL certificate | **off** |

HA may only show the "Verify MQTT SSL certificate" checkbox after the
first attempt fails on the self-signed certificate. Submit once, uncheck
it, and submit again.

The bridge's REST API is plain HTTP on purpose: HA has no "skip REST
certificate verification" option, and the bridge's `:443` certificate is
self-signed. Do not point the REST URL at `https://<bridge>:443`.

### DNS for legacy XMPP robots

`py-sucks` (inside HA) ignores the REST URL for XMPP and always dials:

```text
msg-<continent>.ecouser.net:5223
```

So the **Home Assistant host** must also resolve `msg-<continent>.ecouser.net`
to the bridge. This is the same wildcard DNS redirection the robots
already need:

```text
ecouser.net / ecovacs.com / ecovacs.net → <bridge-ip>
```

If HA uses a different DNS resolver than the robots (common: HA uses the
router, robots use Pi-hole), add the override to HA's DNS or point HA at
the Pi-hole. Without it, legacy XMPP devices fail to connect even though
the REST login succeeds.

### What you get (and what you do not)

Native HA creates its own entities from the robot model:

- vacuum entity with model-specific features
- map image (SVG) for eco-ng/MQTT robots
- sensors, switches, selects, buttons, events, lawn-mower entities where
  supported

Differences from Path A:

- **No bridge custom cards** (the cards rely on the bridge's `slug` and
  MQTT data topics).
- **No map entity for legacy XMPP robots** in the native integration.
- **No per-room clean buttons** from the bridge.
- Entity ids/names are HA's, not the bridge's `vacuum.deebot_*`.
- The native integration only supports eco-ng device classes known to
  `deebot-client` (18.7.0 at the time of writing). The bridge's generic
  fallback does not help there.

### Security

`http_full_api` exposes an account-less API on the LAN: login accepts any
credentials, and the portal allows listing, renaming and deleting bots.
It is opt-in and intended for a trusted LAN. Do not publish `8007` to the
internet.

### Smoke test

```bash
BASE=http://BRIDGE_IP:8007
DEVID=HA-home

# 1. login
TOKEN=$(curl -s "$BASE/v1/private/es/en/$DEVID/global_e/3.14.0/google_play/1/user/login?account=ha@example.com&password=x" \
  | jq -r .data.accessToken)

# 2. auth code
AUTH=$(curl -s "$BASE/v1/global/auth/getAuthCode?uid=fuid_tmpuser&accessToken=$TOKEN&deviceId=$DEVID" \
  | jq -r .data.authCode)

# 3. loginByItToken
curl -s -X POST "$BASE/api/users/user.do" -H 'Content-Type: application/json' \
  -d "{\"todo\":\"loginByItToken\",\"userId\":\"fuid_tmpuser\",\"token\":\"$AUTH\",\"realm\":\"ecouser.net\",\"resource\":\"$DEVID\"}"

# 4. both device lists (deebot-client calls them in parallel)
curl -s -X POST "$BASE/api/users/user.do" -H 'Content-Type: application/json' \
  -d '{"todo":"GetDeviceList","userid":"fuid_tmpuser"}'
curl -s -X POST "$BASE/api/appsvr/app.do" -H 'Content-Type: application/json' \
  -d '{"todo":"GetGlobalDeviceList","userid":"fuid_tmpuser"}'

# 5. robot lookup still works on the same port
curl -s "$BASE/lookup.do" -d '{"todo":"FindBest","service":"EcoMsgNew"}'
```

Expected: login returns `code: "0000"`, both device lists return `200`
(they may be empty if no robot is connected yet), and lookup returns the
XMPP announcement.

---

## Path C — Bumper legacy (native HA without the bridge)

The repo vendors Bumper under the `legacy` profile. Bumper serves its
full API on `:8007` and `:443`, the broker on `:8883` and XMPP on `:5223`.

```bash
docker compose --profile legacy up -d bumper
```

Use the same HA self-hosted settings as Path B (REST `http://<host>:8007`,
MQTT `mqtts://<host>:8883`, verify off). Bumper's `:8007` is exactly what
the HA docs describe.

Limitations:

- The bridge and Bumper cannot run at the same time: they publish the
  same ports (`5223`, `8007`, `8883`, `443`). Stop the bridge first.
- You lose the bridge's web panel, map decoding, custom cards and
  bridge-specific entities.
- Bumper needs `BUMPER_ANNOUNCE_IP` and its certificates in
  `./data/certs`, like the bridge.

---

## Path D — Native HA + bridge data topics

If you want the native integration for entities but still need the
bridge's raw MQTT topics (for Node-RED, InfluxDB, etc.):

```toml
[servers]
http_full_api = true

[mqtt]
enabled = true
discovery = false   # data topics, no homeassistant/.../config
```

HA gets its entities from the native integration; the bridge publishes
`deebot/<slug>/state`, `map`, `map_data`, etc. without creating duplicate
HA devices. Do not wire the same robot commands from both sides.

---

## Config matrix

| `servers.http_full_api` | `mqtt.enabled` | `mqtt.discovery` | Result |
|---|---|---|---|
| `false` | `true` | `true` | Path A: bridge MQTT discovery (default) |
| `true` | `false` | any | Path B: native HA only; no mosquitto publisher |
| `true` | `true` | `false` | Path D: native HA + bridge data topics |
| `false` | `true` | `false` | Bridge data topics only; no entities |
| `false` | `false` | any | No HA publisher; panel still works; native HA cannot use `:8007` |
| `false` | any | any | `:8007` is lookup-only (native HA config flow fails) |

`servers.http_full_api` is independent of `servers.conf`:

- `servers.conf=true` adds the optional **TLS `:443`** listener for the
  legacy Ecovacs app.
- `servers.http_full_api=true` adds the **plain HTTP `:8007`** listener
  for native HA / external REST clients.

Both can be on at the same time; they share the same `DeviceRegistry`.

---

## Switching from Path A to Path B

1. Set `[mqtt] enabled=false` (or `discovery=false`) and
   `servers.http_full_api=true`.
2. Restart the bridge.
3. Remove the old MQTT-discovered device from HA if it still exists.
4. Delete the retained discovery topics; otherwise HA re-creates the
   entities after a restart:

   ```bash
   # list the retained config topics for your robot slug
   mosquitto_sub -h <broker> -t 'homeassistant/#' -v | grep '<slug>'

   # clear each one
   mosquitto_pub -h <broker> -r -n -t 'homeassistant/vacuum/<slug>/config'
   mosquitto_pub -h <broker> -r -n -t 'homeassistant/camera/<slug>_map/config'
   # ...repeat for every homeassistant/.../<slug>.../config topic
   ```

   Removing the retained config topic makes HA delete the discovered
   entity. The bridge does not create these topics while
   `mqtt.discovery=false`.

---

## Troubleshooting

### Native integration: "Cannot connect" / setup fails

- Confirm `servers.http_full_api=true` in the **mounted** config and
  restart the bridge.
- Check the log: `embedded conf at http://...:8007`.
- Run the smoke test above. If login returns 404, `:8007` is still the
  lookup-only server (flag off or config not mounted).
- If login works but setup fails, check `/api/appsvr/app.do` returns 200
  (it is the endpoint `deebot-client` calls in parallel with
  `GetDeviceList`).
- Make sure ports `8007` and `8883` are published.

### Native integration: MQTT cannot connect

- Use `mqtts://<bridge-ip>:8883`, not `mqtt://`.
- Disable **Verify MQTT SSL certificate** (self-signed bridge cert).
- Confirm `[servers] mqtt=true` and the broker is listening:
  `docker logs eco-sunshine | grep "embedded MQTT broker"`.
- Legacy robots only: check `5223` and the DNS override.

### Legacy XMPP robot missing in native HA

- HA must resolve `msg-<continent>.ecouser.net` to the bridge (see
  "DNS for legacy XMPP robots").
- Check the bridge log for `bot authenticated SN=...`.
- The native integration does not provide a map entity for XMPP robots;
  use Path A if you need the map.

### Duplicate devices/entities

- You are running Path A and Path B together. Disable `[mqtt] discovery`
  or remove one of the HA integrations.
- Clear the retained discovery topics as described above.

### Which path should I use?

- Want the bridge's map, room buttons and custom cards: **Path A**.
- Want the official HA integration's entities and model-specific
  features: **Path B**.
- Want the official integration today without changing the bridge:
  **Path C** (Bumper legacy).
- Want native entities plus raw MQTT data: **Path D**.

---

## References

- HA Ecovacs integration (self-hosted section):
  https://www.home-assistant.io/integrations/ecovacs/#self-hosted-configuration
- Bumper: https://github.com/bmartin5692/bumper
- deebot-client: https://github.com/DeebotUniverse/client.py
- Bridge topic/entity contract: [`docs/home-assistant.md`](docs/home-assistant.md)
- Bumper absorption design: [`docs/bumper-absorption.md`](docs/bumper-absorption.md)
