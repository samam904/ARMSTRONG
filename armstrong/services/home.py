"""Home devices the user connects themselves. Stored privately on this computer; nothing is built in.

Connect a hub once and every device on it is imported, with its room:
  dirigera       IKEA DIRIGERA hub (newer): pair by pressing the hub's action button. No extra packages.
  tradfri        IKEA TRADFRI gateway (older): security code on the gateway. Needs the optional `pytradfri` package.
  applehome      Apple Home, reached through Home Assistant (Apple only lets its own devices talk to Apple Home).
  homeassistant  Home Assistant: address + long-lived token.
  hue            Philips Hue bridge: press the bridge's button.
Plus single devices with on/off web links (Shelly, Tasmota, WLED, webhooks): kind "http".

Every device has: id, name, kind, hub, ref (its id on the hub), room, type (light/plug/blind/fan/speaker/switch/scene),
caps (subset of dim, temp).
"""
import base64
import hashlib
import json
import secrets
import socket
import ssl
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from armstrong.core import platform as P
from armstrong.core import store

KINDS = {
    "dirigera": "IKEA DIRIGERA hub (the newer white hub)",
    "tradfri": "IKEA TRÅDFRI gateway (the older square gateway)",
    "applehome": "Apple Home (through Home Assistant)",
    "homeassistant": "Home Assistant",
    "hue": "Philips Hue bridge",
    "http": "Other: a device with on/off web links",
}
HUB_KINDS = ("dirigera", "tradfri", "applehome", "homeassistant", "hue")
WARM, NEUTRAL, COOL = 2700, 4000, 5500


def enabled():
    return bool(store.get("home_enabled", False))


# ---------------------------------------------------------------- storage
def hubs():
    return store.read_json("hubs.json", []) or []


def devices():
    return store.read_json("devices.json", []) or []


def save_devices(devs):
    store.write_json("devices.json", devs)


def add_device(dev):
    dev = dict(dev)
    dev.setdefault("id", uuid.uuid4().hex[:8])
    dev.setdefault("room", "")
    dev.setdefault("type", "switch")
    dev.setdefault("caps", [])
    devs = devices()
    devs.append(dev)
    save_devices(devs)
    return dev


def remove_device(dev_id):
    save_devices([d for d in devices() if d.get("id") != dev_id])


def rename_device(dev_id, name):
    devs = devices()
    for d in devs:
        if d["id"] == dev_id and name.strip():
            d["name"], d["renamed"] = name.strip()[:40], True
    save_devices(devs)


def set_hidden(dev_id, hidden):
    devs = devices()
    for d in devs:
        if d["id"] == dev_id:
            d["hidden"] = bool(hidden)
    save_devices(devs)


def add_hub(kind, address, secret, name=""):
    hub = {"id": uuid.uuid4().hex[:8], "kind": kind, "address": address.strip().rstrip("/"), "name": name or KINDS[kind].split(" (")[0]}
    store.write_json("hubs.json", hubs() + [hub])
    store.set_secret("hub:" + hub["id"], secret)
    return hub


def remove_hub(hub_id):
    store.write_json("hubs.json", [h for h in hubs() if h["id"] != hub_id])
    save_devices([d for d in devices() if d.get("hub") != hub_id])
    store.set_secret("hub:" + hub_id, "")


def _hub(dev_or_id):
    hid = dev_or_id.get("hub") if isinstance(dev_or_id, dict) else dev_or_id
    return next((h for h in hubs() if h["id"] == hid), None)


def find(name_or_number, devs=None):
    devs = [d for d in (devs if devs is not None else devices())]
    s = str(name_or_number).strip().lower()
    if s.startswith("id:"):
        return next((d for d in devs if d["id"] == s[3:]), None)
    if s.isdigit() and 1 <= int(s) <= len(devs):
        return devs[int(s) - 1]
    return (next((d for d in devs if d.get("name", "").lower() == s), None)
            or next((d for d in devs if s and s in d.get("name", "").lower()), None))


def in_room(room):
    r = room.strip().lower()
    return [d for d in devices() if d.get("room", "").lower() == r and d["type"] not in ("scene", "blind")]


def rooms():
    out = []
    for d in devices():
        if d.get("room") and d["room"] not in out:
            out.append(d["room"])
    return out


# ---------------------------------------------------------------- HTTP
def _http(method, url, body=None, headers=None, timeout=6, insecure=False, form=None):
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    if form is not None:
        data, h["Content-Type"] = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
    ctx = ssl._create_unverified_context() if insecure else None  # noqa: S323 - hubs on your own network use self-signed certificates
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    raw = P.open_url(req, timeout=timeout, context=ctx).read().decode("utf-8", "replace")   # hubs on your network: never via a proxy
    try:
        return json.loads(raw) if raw.strip() else {}
    except ValueError:
        return {"text": raw}


def _k2m(k):
    return int(round(1_000_000 / max(1000, k)))


# ---------------------------------------------------------------- IKEA DIRIGERA
def _dg(hub, method, path, body=None):
    return _http(method, f"https://{hub['address']}:8443/v1{path}", body,
                 {"Authorization": "Bearer " + store.get_secret("hub:" + hub["id"], "")}, insecure=True)


def discover_dirigera(timeout=3.0):
    """Ask the network (mDNS) for DIRIGERA hubs. Returns IP addresses."""
    name = b"".join(bytes([len(p)]) + p.encode() for p in "_ihsp._tcp.local".split(".")) + b"\0"
    query = struct.pack(">6H", 0, 0, 1, 0, 0, 0) + name + struct.pack(">HH", 12, 0x8001)   # PTR, ask for a direct reply
    found = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        s.settimeout(0.5)
        s.sendto(query, ("224.0.0.251", 5353))
        end = time.time() + timeout
        while time.time() < end:
            try:
                data, addr = s.recvfrom(9000)
            except socket.timeout:
                continue
            if b"_ihsp" in data and addr[0] not in found:
                found.append(addr[0])
    except OSError:
        pass
    finally:
        s.close()
    return found


def dirigera_pair(ip, wait=90, on_waiting=lambda: None):
    """Pairs with a DIRIGERA hub: the user presses the action button on the bottom of the hub. Returns (token, message)."""
    verifier = secrets.token_urlsafe(96)[:128]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    try:
        r = _http("GET", f"https://{ip}:8443/v1/oauth/authorize?" + urllib.parse.urlencode(
            {"audience": "homesmart.local", "response_type": "code", "code_challenge": challenge, "code_challenge_method": "S256"}), insecure=True)
    except Exception as e:
        return None, f"Couldn't reach a DIRIGERA hub at {ip}: {e}"
    code = r.get("code")
    if not code:
        return None, "The hub didn't answer as expected. Is that the right address?"
    on_waiting()
    end = time.time() + wait
    while time.time() < end:
        try:
            t = _http("POST", f"https://{ip}:8443/v1/oauth/token", insecure=True,
                      form={"code": code, "name": socket.gethostname()[:30] or "ARMSTRONG", "grant_type": "authorization_code", "code_verifier": verifier})
            if t.get("access_token"):
                return t["access_token"], "Paired with the DIRIGERA hub."
        except urllib.error.HTTPError:
            pass                                            # button not pressed yet
        except Exception as e:
            return None, f"Lost the hub: {e}"
        time.sleep(2)
    return None, "Timed out. Press the action button on the bottom of the hub, then try again."


def _dg_list(hub):
    out = []
    for d in _dg(hub, "GET", "/devices"):
        typ = {"light": "light", "outlet": "plug", "blinds": "blind", "speaker": "speaker", "airPurifier": "fan"}.get(d.get("deviceType"))
        if not typ:
            continue                                        # remotes, sensors, the hub itself
        a, can = d.get("attributes") or {}, (d.get("capabilities") or {}).get("canReceive") or []
        out.append({"ref": d["id"], "name": a.get("customName") or a.get("model") or "Device", "room": (d.get("room") or {}).get("name", ""),
                    "type": typ, "caps": [c for c, k in (("dim", "lightLevel"), ("temp", "colorTemperature")) if k in can]})
    try:
        for s in _dg(hub, "GET", "/scenes"):
            out.append({"ref": s["id"], "name": (s.get("info") or {}).get("name") or "Scene", "room": "", "type": "scene", "caps": []})
    except Exception:
        pass
    return out


def _dg_state(hub):
    st = {}
    for d in _dg(hub, "GET", "/devices"):
        a = d.get("attributes") or {}
        on = a.get("isOn")
        if d.get("deviceType") == "blinds":
            on = (a.get("blindsCurrentLevel") or 0) < 50   # 0 = fully open
        st[d["id"]] = {"on": on, "level": a.get("lightLevel"), "temp": a.get("colorTemperature"), "reachable": d.get("isReachable", True)}
    return st


def _dg_set(hub, dev, on=None, level=None, temp=None):
    if dev["type"] == "scene":
        return _dg(hub, "POST", f"/scenes/{dev['ref']}/trigger")
    if dev["type"] == "blind":
        if on is not None:
            _dg(hub, "PATCH", f"/devices/{dev['ref']}", [{"attributes": {"blindsTargetLevel": 0 if on else 100}}])
        return
    if on is not None:
        _dg(hub, "PATCH", f"/devices/{dev['ref']}", [{"attributes": {"isOn": bool(on)}}])
    if level is not None and "dim" in dev["caps"]:
        _dg(hub, "PATCH", f"/devices/{dev['ref']}", [{"attributes": {"lightLevel": max(1, min(100, int(level)))}}])
    if temp is not None and "temp" in dev["caps"]:
        _dg(hub, "PATCH", f"/devices/{dev['ref']}", [{"attributes": {"colorTemperature": max(2202, min(4000, int(temp)))}}])


# ---------------------------------------------------------------- Home Assistant (and Apple Home through it)
HA_DOMAINS = {"light": "light", "switch": "plug", "fan": "fan", "cover": "blind", "media_player": "speaker", "input_boolean": "switch", "scene": "scene"}
AREA_TEMPLATE = ("{% for s in states %}{% if s.domain in ['light','switch','fan','cover','media_player','input_boolean','scene'] %}"
                 "{{ s.entity_id }}={{ area_name(s.entity_id) or '' }};{% endif %}{% endfor %}")


def _ha(hub, method, path, body=None):
    return _http(method, hub["address"] + path, body, {"Authorization": "Bearer " + store.get_secret("hub:" + hub["id"], "")}, timeout=8)


def _ha_list(hub):
    areas = {}
    try:
        txt = _ha(hub, "POST", "/api/template", {"template": AREA_TEMPLATE})
        for part in (txt.get("text", "") if isinstance(txt, dict) else str(txt)).split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                areas[k.strip()] = v.strip()
    except Exception:
        pass
    out = []
    for e in _ha(hub, "GET", "/api/states"):
        eid = e.get("entity_id", "")
        typ = HA_DOMAINS.get(eid.split(".")[0])
        if not typ:
            continue
        at = e.get("attributes") or {}
        modes = at.get("supported_color_modes") or []
        caps = []
        if typ == "light" and any(m != "onoff" for m in modes):
            caps.append("dim")
        if "color_temp" in modes:
            caps.append("temp")
        out.append({"ref": eid, "name": at.get("friendly_name") or eid, "room": areas.get(eid, ""), "type": typ, "caps": caps})
    return out


def _ha_state(hub):
    st = {}
    for e in _ha(hub, "GET", "/api/states"):
        at, s = e.get("attributes") or {}, e.get("state")
        b = at.get("brightness")
        st[e.get("entity_id")] = {"on": s in ("on", "open", "playing") if s not in ("unavailable", "unknown") else None,
                                  "level": round(b / 2.55) if isinstance(b, (int, float)) else None,
                                  "temp": at.get("color_temp_kelvin"), "reachable": s != "unavailable"}
    return st


def _ha_set(hub, dev, on=None, level=None, temp=None):
    eid, domain = dev["ref"], dev["ref"].split(".")[0]
    if domain == "scene":
        return _ha(hub, "POST", "/api/services/scene/turn_on", {"entity_id": eid})
    if domain == "cover":
        if on is not None:
            _ha(hub, "POST", f"/api/services/cover/{'open_cover' if on else 'close_cover'}", {"entity_id": eid})
        return
    if on is False:
        return _ha(hub, "POST", f"/api/services/{domain}/turn_off", {"entity_id": eid})
    if on or level is not None or temp is not None:
        body = {"entity_id": eid}
        if domain == "light" and level is not None:
            body["brightness_pct"] = max(1, min(100, int(level)))
        if domain == "light" and temp is not None:
            body["color_temp_kelvin"] = int(temp)
        _ha(hub, "POST", f"/api/services/{domain}/turn_on", body)


def ha_check(url, token):
    """Returns a message; raises if the address/token is wrong."""
    r = _http("GET", url.rstrip("/") + "/api/", headers={"Authorization": "Bearer " + token}, timeout=8)
    return r.get("message", "connected")


# ---------------------------------------------------------------- Philips Hue
def _hue(hub, method, path, body=None):
    return _http(method, f"https://{hub['address']}/api/{store.get_secret('hub:' + hub['id'], '')}{path}", body, insecure=True)


def discover_hue():
    try:
        return [b["internalipaddress"] for b in _http("GET", "https://discovery.meethue.com/", timeout=6) if b.get("internalipaddress")]
    except Exception:
        return []


def hue_pair(ip, wait=30):
    """The user presses the bridge's round button within `wait` seconds. Returns (key, message)."""
    end = time.time() + wait
    while time.time() < end:
        try:
            r = _http("POST", f"https://{ip}/api", {"devicetype": "armstrong#" + secrets.token_hex(3)}, insecure=True)
            item = r[0] if isinstance(r, list) and r else {}
            if "success" in item:
                return item["success"]["username"], "Paired with the Hue bridge."
            if item.get("error", {}).get("type") != 101:
                return None, item.get("error", {}).get("description", "The bridge refused.")
        except Exception as e:
            return None, f"Couldn't reach a Hue bridge at {ip}: {e}"
        time.sleep(2)
    return None, "Timed out: press the round button on the bridge, then try again."


def _hue_list(hub):
    rooms_of = {}
    try:
        for g in _hue(hub, "GET", "/groups").values():
            if g.get("type") in ("Room", "Zone"):
                for lid in g.get("lights", []):
                    rooms_of.setdefault(lid, g.get("name", ""))
    except Exception:
        pass
    out = []
    for lid, l in _hue(hub, "GET", "/lights").items():
        s = l.get("state") or {}
        out.append({"ref": lid, "name": l.get("name", lid), "room": rooms_of.get(lid, ""), "type": "plug" if "plug" in l.get("type", "").lower() else "light",
                    "caps": [c for c, k in (("dim", "bri"), ("temp", "ct")) if k in s]})
    return out


def _hue_state(hub):
    return {lid: {"on": (l.get("state") or {}).get("on"), "level": round((l["state"]["bri"]) / 2.54) if "bri" in (l.get("state") or {}) else None,
                  "temp": _k2m(l["state"]["ct"]) if (l.get("state") or {}).get("ct") else None, "reachable": (l.get("state") or {}).get("reachable", True)}
            for lid, l in _hue(hub, "GET", "/lights").items()}


def _hue_set(hub, dev, on=None, level=None, temp=None):
    body = {}
    if on is not None:
        body["on"] = bool(on)
    if level is not None:
        body.update(on=True, bri=max(1, min(254, int(round(int(level) * 2.54)))))
    if temp is not None:
        body.update(on=True, ct=max(153, min(500, _k2m(temp))))
    if body:
        _hue(hub, "PUT", f"/lights/{dev['ref']}/state", body)


# ---------------------------------------------------------------- IKEA TRADFRI (optional extra)
def _tf_run(hub, fn):
    try:
        import asyncio
        from pytradfri import Gateway
        from pytradfri.api.aiocoap_api import APIFactory
    except ImportError:
        raise RuntimeError("The older IKEA gateway needs an extra package. In Settings > Home press PAIR & IMPORT to install it.")
    cred = store.get_secret("hub:" + hub["id"], {})

    async def go():
        f = await APIFactory.init(host=hub["address"], psk_id=cred["identity"], psk=cred["psk"])
        try:
            return await fn(f.request, Gateway())
        finally:
            await f.shutdown()
    return asyncio.run(go())


def _tf_list(hub):
    async def fn(api, gw):
        out = []
        for d in await api(await api(gw.get_devices())):
            if d.has_light_control:
                out.append({"ref": str(d.id), "name": d.name, "room": "", "type": "light", "caps": ["dim"]})
            elif d.has_socket_control:
                out.append({"ref": str(d.id), "name": d.name, "room": "", "type": "plug", "caps": []})
            elif getattr(d, "has_blind_control", False):
                out.append({"ref": str(d.id), "name": d.name, "room": "", "type": "blind", "caps": []})
        return out
    return _tf_run(hub, fn)


def _tf_state(hub):
    async def fn(api, gw):
        st = {}
        for d in await api(await api(gw.get_devices())):
            if d.has_light_control:
                l = d.light_control.lights[0]
                st[str(d.id)] = {"on": l.state, "level": round(l.dimmer / 2.54), "temp": None, "reachable": d.reachable}
            elif d.has_socket_control:
                st[str(d.id)] = {"on": d.socket_control.sockets[0].state, "level": None, "temp": None, "reachable": d.reachable}
        return st
    return _tf_run(hub, fn)


def _tf_set(hub, dev, on=None, level=None, temp=None):
    async def fn(api, gw):
        d = await api(gw.get_device(int(dev["ref"])))
        if getattr(d, "has_blind_control", False) and on is not None:
            return await api(d.blind_control.set_state(0 if on else 100))
        ctl = d.socket_control if d.has_socket_control else d.light_control
        if on is not None:
            await api(ctl.set_state(bool(on)))
        if level is not None and d.has_light_control:
            await api(ctl.set_dimmer(max(1, min(254, int(round(int(level) * 2.54))))))
    return _tf_run(hub, fn)


def tradfri_pair(ip, code):
    """Returns (credentials, message). Installs the optional package the first time."""
    try:
        import pytradfri  # noqa: F401
    except ImportError:
        import subprocess
        import sys
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pytradfri[async]"], capture_output=True, text=True, timeout=900)
        if r.returncode:
            return None, ("Couldn't install support for the older IKEA gateway on this computer"
                          + (" (it often fails on Windows)" if sys.platform == "win32" else "") + ". Home Assistant can connect it instead.")
    import asyncio
    from pytradfri.api.aiocoap_api import APIFactory

    async def pair():
        ident = uuid.uuid4().hex
        f = await APIFactory.init(host=ip, psk_id=ident)
        psk = await f.generate_psk(code)
        await f.shutdown()
        return {"identity": ident, "psk": psk}
    try:
        return asyncio.run(pair()), "Paired with the TRÅDFRI gateway."
    except Exception as e:
        return None, f"Couldn't pair: {e}. Check the address and the code on the bottom of the gateway."


# ---------------------------------------------------------------- web-link devices
def _plain(dev, on):
    url = dev.get("on_url") if on else dev.get("off_url")
    if not url:
        raise RuntimeError("This device has no link for that.")
    urllib.request.urlopen(urllib.request.Request(url, method=dev.get("method", "GET")), timeout=6).read()
    devs = devices()
    for d in devs:
        if d["id"] == dev["id"]:
            d["_last"] = bool(on)
    save_devices(devs)


# ---------------------------------------------------------------- dispatch
_HUB = {
    "dirigera": (_dg_list, _dg_state, _dg_set),
    "homeassistant": (_ha_list, _ha_state, _ha_set),
    "applehome": (_ha_list, _ha_state, _ha_set),
    "hue": (_hue_list, _hue_state, _hue_set),
    "tradfri": (_tf_list, _tf_state, _tf_set),
}


def sync(hub):
    """Import (or refresh) every device on a hub. Keeps names the user changed. Returns how many."""
    found = _HUB[hub["kind"]][0](hub)
    old = {d["ref"]: d for d in devices() if d.get("hub") == hub["id"]}
    others = [d for d in devices() if d.get("hub") != hub["id"]]
    new = []
    for f in found:
        d = old.get(f["ref"]) or {"id": uuid.uuid4().hex[:8]}
        name = d["name"] if d.get("renamed") else f["name"]
        d.update(f, name=name, kind=hub["kind"], hub=hub["id"])
        new.append(d)
    save_devices(others + new)
    return len(found)


def states():
    """{device id: {on, level, temp, reachable}} - one request per hub."""
    out, devs = {}, devices()
    for hub in hubs():
        try:
            st = _HUB[hub["kind"]][1](hub)
        except Exception:
            st = {}
        for d in devs:
            if d.get("hub") == hub["id"]:
                out[d["id"]] = st.get(d["ref"], {"on": None, "level": None, "temp": None, "reachable": False})
    for d in devs:
        if d["kind"] == "http":
            out[d["id"]] = {"on": d.get("_last"), "level": None, "temp": None, "reachable": True}
    return out


def set_device(dev, on=None, level=None, temp=None):
    if dev["kind"] == "http":
        return _plain(dev, bool(on) if on is not None else not dev.get("_last"))
    hub = _hub(dev)
    if not hub:
        raise RuntimeError("Its hub was removed. Reconnect it in Settings > Home.")
    return _HUB[hub["kind"]][2](hub, dev, on, level, temp)


def _is_on(dev):
    if dev["kind"] == "http":
        return bool(dev.get("_last"))
    return bool(states().get(dev["id"], {}).get("on"))


def control(name_or_number, state="toggle", brightness=None, temp=None):
    """Used by commands, the AI and the dashboard buttons. Returns a short message."""
    if not enabled():
        return "HOME access is switched off. Turn it on in Settings > Home."
    target = str(name_or_number).strip()
    devs = [d for d in devices() if d["type"] not in ("scene", "blind")]   # 'all'/rooms never move blinds
    if target.lower().startswith("id:"):
        dev = find(target)
        target = dev["name"] if dev else target
        if dev:
            return _control_one(dev, state, brightness, temp)
    if target.lower() in ("all", "everything") and state == "off":
        errs = []
        for d in devs:
            try:
                set_device(d, on=False)
            except Exception:
                errs.append(d["name"])
        return ("Turned everything off." if not errs else f"Turned everything off except {', '.join(errs)}.") if devs else "No devices are set up yet."
    room = in_room(target)
    if room:
        for d in room:
            set_device(d, on=(state == "on") if state != "toggle" else not _is_on(room[0]), level=brightness)
        return f"{target.title()}: {state if state != 'toggle' else 'switched'}."
    dev = find(target)
    if not dev:
        names = ", ".join(f"{i}. {d['name']}" for i, d in enumerate(devices(), 1))
        return "I don't know that device." + (f" Your devices: {names}" if names else " Add devices in Settings > Home.")
    return _control_one(dev, state, brightness, temp)


def _control_one(dev, state, brightness=None, temp=None):
    try:
        if dev["type"] == "scene":
            set_device(dev, on=True)
            return f"Scene '{dev['name']}' on."
        on = (state == "on") if state in ("on", "off") else (None if temp is not None and state == "temp" else not _is_on(dev))
        set_device(dev, on=on, level=brightness, temp=temp)
        if temp is not None:
            return f"{dev['name']}: {'warmer' if temp <= WARM else 'cooler' if temp >= COOL else 'neutral white'}."
        return f"{dev['name']}: " + ("on" if on else "off") + (f" at {brightness}%" if brightness is not None and on else "") + "."
    except urllib.error.HTTPError as e:
        return f"{dev['name']} refused the command ({e.code}). Check it in Settings > Home."
    except Exception as e:
        return f"Couldn't reach {dev['name']}: {e}"
