from zabbix_graph_helper import get_itemid_for_service, get_series_items_for_service, fetch_zabbix_history
import os
from pathlib import Path

def _load_env_file():
    env_p = Path("/tmp/callies-dash-release/.env")
    if env_p.exists():
        for _line in env_p.read_text(encoding="utf-8").splitlines():
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

_load_env_file()

import json
import os
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import requests
from flask import Flask, jsonify, render_template, request

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
SERVICES_FILE = BASE_DIR / "services.json"


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


load_env_file(ENV_FILE)

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"), static_folder=str(BASE_DIR / "static"))
app.secret_key = os.environ.get("CALLIES_SECRET_KEY") or os.urandom(24).hex()
file_lock = threading.Lock()
cache_lock = threading.Lock()
telemetry_cache = {"expires": 0.0, "data": None}

DEFAULT_SERVICES = [
    {
        "id": "mikrotik",
        "section": "network",
        "title": "MikroTik Router",
        "ip": "192.0.2.1",
        "url": "http://192.0.2.1",
        "ssh": "admin@192.0.2.1",
        "icon": "mikrotik",
        "desc": "RouterOS v7 gateway, firewall & routing",
    },
    {
        "id": "pve-1",
        "section": "proxmox",
        "title": "Proxmox 1st Node",
        "ip": "192.0.2.2:8006",
        "url": "https://192.0.2.2:8006",
        "ssh": "root@192.0.2.2",
        "icon": "proxmox",
        "desc": "Primary Proxmox VE hypervisor node",
    },
    {
        "id": "dns-1",
        "section": "dns",
        "title": "Primary AdGuard Home",
        "ip": "192.0.2.3",
        "url": "http://192.0.2.3",
        "ssh": "root@192.0.2.3",
        "icon": "adguard-home",
        "desc": "Primary DNS filtering & resolution",
    },
    {
        "id": "raptor",
        "section": "dns",
        "title": "RaptorCache",
        "ip": "192.0.2.35:82",
        "url": "http://192.0.2.35:82",
        "ssh": "root@192.0.2.35",
        "icon": "squid",
        "desc": "Squid-based local HTTP cache",
    },
    {
        "id": "adguard-sync",
        "section": "dns",
        "title": "AdGuard Sync",
        "ip": "192.0.2.60:8080",
        "url": "http://192.0.2.60:8080/",
        "ssh": "root@192.0.2.60",
        "icon": "adguard-home",
        "desc": "AdGuard Home configuration & filter sync",
    },
    {
        "id": "pbs-server",
        "section": "proxmox",
        "title": "Proxmox Backup Server",
        "ip": "192.0.2.57:8007",
        "url": "https://192.0.2.57:8007/",
        "ssh": "root@192.0.2.57",
        "icon": "proxmox",
        "desc": "Proxmox Backup Server datastore & snapshots",
    },
    {
        "id": "pve-backup",
        "section": "proxmox",
        "title": "Backup Node",
        "ip": "192.0.2.52:8006",
        "url": "https://192.0.2.52:8006/",
        "ssh": "root@192.0.2.52",
        "icon": "proxmox",
        "desc": "Proxmox VE backup node",
    }
]


def read_services() -> list[dict]:
    with file_lock:
        if not SERVICES_FILE.exists():
            write_services_unlocked(DEFAULT_SERVICES)
            return list(DEFAULT_SERVICES)
        try:
            data = json.loads(SERVICES_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return list(DEFAULT_SERVICES)


def write_services_unlocked(items: list[dict]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".services_", suffix=".tmp", dir=str(BASE_DIR))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(items, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, SERVICES_FILE)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def write_services(items: list[dict]) -> None:
    with file_lock:
        write_services_unlocked(items)


def sanitize_url(val: str) -> str:
    val = (val or "").strip()
    if not val:
        return ""
    parsed = urlparse(val)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return val
    return ""


def normalize_item(payload: dict, existing_id: str | None = None) -> dict:
    title = str(payload.get("title", "")).strip()
    section = str(payload.get("section", "network")).strip() or "network"
    return {
        "id": existing_id or f"srv-{uuid.uuid4().hex[:8]}",
        "section": section,
        "title": title,
        "ip": str(payload.get("ip", "")).strip(),
        "url": sanitize_url(str(payload.get("url", ""))),
        "ssh": str(payload.get("ssh", "")).strip(),
        "icon": str(payload.get("icon", "")).strip(),
        "desc": str(payload.get("desc", "")).strip(),
    }


def check_http_brief(url: str, timeout: float = 1.5) -> dict:
    if not url:
        return {"online": False, "latency_ms": None}
    start = time.monotonic()
    try:
        resp = requests.get(url, timeout=timeout, verify=False)
        ms = round((time.monotonic() - start) * 1000, 1)
        return {"online": resp.status_code < 500, "latency_ms": ms}
    except Exception:
        return {"online": False, "latency_ms": None}


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/services")
def get_services():
    return jsonify({"items": read_services()})


@app.post("/api/services")
def create_service():
    payload = request.get_json(silent=True) or {}
    item = normalize_item(payload)
    if not item["title"]:
        return jsonify({"error": "Title is required"}), 400
    items = read_services()
    items.append(item)
    write_services(items)
    return jsonify({"item": item}), 201


@app.put("/api/services/<item_id>")
def update_service(item_id: str):
    payload = request.get_json(silent=True) or {}
    item = normalize_item(payload, existing_id=item_id)
    if not item["title"]:
        return jsonify({"error": "Title is required"}), 400
    items = read_services()
    updated = False
    for idx, cur in enumerate(items):
        if cur.get("id") == item_id:
            items[idx] = item
            updated = True
            break
    if not updated:
        return jsonify({"error": "Service not found"}), 404
    write_services(items)
    return jsonify({"item": item})


@app.delete("/api/services/<item_id>")
def delete_service(item_id: str):
    items = read_services()
    kept = [cur for cur in items if cur.get("id") != item_id]
    if len(kept) == len(items):
        return jsonify({"error": "Service not found"}), 404
    write_services(kept)
    return jsonify({"deleted": item_id})


@app.get("/api/telemetry")
def get_telemetry():
    now = time.monotonic()
    with cache_lock:
        if telemetry_cache["data"] is not None and now < telemetry_cache["expires"]:
            return jsonify(telemetry_cache["data"])

    proxmox_url = os.environ.get("PROXMOX_URL", "").strip()
    adguard_url = os.environ.get("ADGUARD_URL", "").strip()
    raptor_url = os.environ.get("RAPTOR_URL", "http://192.0.2.35:82").strip()
    mikrotik_url = os.environ.get("MIKROTIK_URL", "http://192.0.2.1").strip()

    payload = {
        "updated_at": int(time.time()),
        "proxmox": probe_proxmox_cluster(),
        "adguard": check_http_brief(adguard_url),
        "raptorcache": check_http_brief(raptor_url),
        "mikrotik": check_http_brief(mikrotik_url),
        "services": {
            item.get("id"): check_http_brief(item.get("url", ""), timeout=1.0)
            for item in read_services()
            if item.get("id") and item.get("url")
        },
    }
    if isinstance(payload.get("proxmox"), dict):
        payload["proxmox"]["nodes"] = _fetch_proxmox_nodes_stats()
    if isinstance(payload.get("adguard"), dict):
        payload["adguard"]["nodes"] = _fetch_adguard_nodes_stats()
    if isinstance(payload.get("mikrotik"), dict):
        payload["mikrotik"].update(_fetch_mikrotik_stats())

    with cache_lock:
        telemetry_cache["data"] = payload
        telemetry_cache["expires"] = time.monotonic() + 2.5

    return jsonify(payload)



def zabbix_graph():
    itemid = request.args.get("itemid", "").strip()
    zabbix_url = os.environ.get("ZABBIX_URL", "").strip()
    zabbix_token = os.environ.get("ZABBIX_TOKEN", "").strip()

    if not itemid or not zabbix_url or not zabbix_token:
        return jsonify({
            "itemid": itemid,
            "points": [18, 22, 19, 25, 21, 24, 20, 23, 19, 22],
            "source": "sample_fallback",
        })

    body = {
        "jsonrpc": "2.0",
        "method": "history.get",
        "params": {
            "output": ["clock", "value"],
            "history": 0,
            "itemids": [itemid],
            "sortfield": "clock",
            "sortorder": "DESC",
            "limit": 30,
        },
        "auth": zabbix_token,
        "id": 1,
    }
    try:
        resp = requests.post(zabbix_url, json=body, timeout=2.5)
        resp.raise_for_status()
        rows = list(reversed(resp.json().get("result", [])))
        points = [float(r["value"]) for r in rows if "value" in r]
        return jsonify({"itemid": itemid, "points": points, "source": "zabbix"})
    except Exception as exc:
        return jsonify({"itemid": itemid, "points": [], "error": str(exc)}), 502



def probe_proxmox_cluster():
    raw = os.environ.get("PROXMOX_URLS") or os.environ.get("PROXMOX_URL") or ""
    urls = [u.strip() for u in raw.split(",") if u.strip()]
    if not urls:
        return {"online": False, "latency_ms": None, "up": 0, "total": 0}

    latencies = []
    up_count = 0
    for u in urls:
        t0 = time.perf_counter()
        try:
            resp = requests.get(u, timeout=2.0, verify=False)
            if resp.status_code < 500:
                up_count += 1
                latencies.append(round((time.perf_counter() - t0) * 1000, 1))
        except Exception:
            continue

    avg_ms = round(sum(latencies) / len(latencies), 1) if latencies else None
    return {
        "online": up_count > 0,
        "latency_ms": avg_ms,
        "up": up_count,
        "total": len(urls),
    }


@app.route("/api/zabbix/graph")
def api_zabbix_graph():
    service_id = (request.args.get("id") or request.args.get("service_id") or "").strip()
    iface = (request.args.get("iface") or "").strip()
    try:
        hours = max(1, min(168, int(request.args.get("hours", 6))))
    except Exception:
        hours = 6

    svc_row = {}
    try:
        svc_file = Path("/tmp/callies-dash-release/services.json")
        if svc_file.exists():
            svc_data = json.loads(svc_file.read_text(encoding="utf-8"))
            if isinstance(svc_data, list):
                for r in svc_data:
                    if isinstance(r, dict) and str(r.get("id", "")).strip() == service_id:
                        svc_row = r
                        break
    except Exception as e:
        app.logger.warning(f"services.json read error: {e}")

    ifaces_dict = svc_row.get("zabbix_interfaces") if isinstance(svc_row.get("zabbix_interfaces"), dict) else {}
    iface_keys = list(ifaces_dict.keys())
    active_iface = iface if iface in ifaces_dict else (iface_keys[0] if iface_keys else "")

    series_defs = []
    if active_iface and isinstance(ifaces_dict.get(active_iface), list):
        series_defs = ifaces_dict[active_iface]
    elif isinstance(svc_row.get("zabbix_itemids"), list) and svc_row.get("zabbix_itemids"):
        series_defs = svc_row["zabbix_itemids"]
    elif svc_row.get("zabbix_itemid"):
        series_defs = [{
            "itemid": str(svc_row["zabbix_itemid"]),
            "label": svc_row.get("title") or service_id,
            "units": "",
        }]

    series_list = []
    for s in series_defs:
        if not isinstance(s, dict):
            continue
        iid = str(s.get("itemid") or "").strip()
        if not iid:
            continue
        try:
            hist = fetch_zabbix_history(iid, hours=hours) or {}
            pts = hist.get("points") or []
            if pts:
                series_list.append({
                    "itemid": iid,
                    "label": s.get("label") or f"Item {iid}",
                    "color": s.get("color") or "",
                    "units": s.get("units") or "",
                    "last": hist.get("last"),
                    "min": hist.get("min"),
                    "points": pts,
                })
        except Exception as e:
            app.logger.warning(f"fetch_zabbix_history error for item {iid} ({service_id}): {e}")

    if series_list:
        primary_pts = series_list[0]["points"]
        return jsonify({
            "id": service_id,
            "itemid": series_list[0]["itemid"],
            "iface": active_iface,
            "interfaces": iface_keys,
            "hours": hours,
            "points": [p.get("value") for p in primary_pts if isinstance(p, dict)],
            "series": primary_pts,
            "series_list": series_list,
            "source": "zabbix",
        })

    return jsonify({
        "id": service_id,
        "itemid": "",
        "iface": active_iface,
        "interfaces": iface_keys,
        "hours": hours,
        "points": [],
        "series": [],
        "series_list": [],
        "source": "none",
    })

@app.route("/api/adguard-telemetry")
def api_adguard_telemetry():
    return jsonify(get_adguard_telemetry())


# === ADGUARD_TELEMETRY_START ===
import time as _adguard_time
import requests as _adguard_requests

_ADGUARD_CACHE = {"ts": 0.0, "data": None}
_ADGUARD_NODES = [
    ("primary", "192.0.2.3"),
    ("secondary", "192.0.2.33"),
    ("ospf", "192.0.2.100"),
]

def get_adguard_telemetry(ttl: float = 15.0):
    now = _adguard_time.time()
    if _ADGUARD_CACHE["data"] is not None and (now - _ADGUARD_CACHE["ts"]) < ttl:
        return _ADGUARD_CACHE["data"]

    user = os.environ.get("ADGUARD_USER", "")
    pwd = os.environ.get("ADGUARD_PASS", "")
    auth = (user, pwd) if (user or pwd) else None

    nodes_out = {}
    for key, ip in _ADGUARD_NODES:
        try:
            r = _adguard_requests.get(f"http://{ip}/control/stats", auth=auth, timeout=2)
            if r.status_code == 200:
                d = r.json()
                queries = int(d.get("num_dns_queries", 0) or 0)
                blocked = int(d.get("num_blocked_filtering", 0) or 0)
                pct = round((blocked / queries) * 100, 1) if queries > 0 else 0.0
                nodes_out[key] = {
                    "ip": ip,
                    "ok": True,
                    "queries": queries,
                    "blocked": blocked,
                    "blocked_pct": pct,
                }
            else:
                nodes_out[key] = {"ip": ip, "ok": False, "error": f"HTTP {r.status_code}"}
        except Exception as exc:
            nodes_out[key] = {"ip": ip, "ok": False, "error": str(exc)}

    result = {
        "updated_at": int(now),
        "nodes": nodes_out,
        "by_ip": {info["ip"]: info for info in nodes_out.values()},
    }
    _ADGUARD_CACHE["ts"] = now
    _ADGUARD_CACHE["data"] = result
    return result
# === ADGUARD_TELEMETRY_END ===



import os as _ag_os
import time as _ag_time
import requests as _ag_req

_AG_NODES_CACHE = {"ts": 0.0, "nodes": None}

def _fetch_adguard_nodes_stats(ttl: float = 15.0):
    now = _ag_time.time()
    if _AG_NODES_CACHE["nodes"] is not None and (now - _AG_NODES_CACHE["ts"]) < ttl:
        return _AG_NODES_CACHE["nodes"]

    user = _ag_os.environ.get("ADGUARD_USER", "")
    pwd = _ag_os.environ.get("ADGUARD_PASS", "")
    auth = (user, pwd) if (user or pwd) else None

    out = {}
    for key, ip in [("primary", "192.0.2.3"), ("secondary", "192.0.2.33")]:
        try:
            r = _ag_req.get(f"http://{ip}/control/stats", auth=auth, timeout=2)
            if r.status_code == 200:
                d = r.json()
                queries = int(d.get("num_dns_queries", 0) or 0)
                blocked = int(d.get("num_blocked_filtering", 0) or 0)
                pct = round((blocked / queries) * 100, 1) if queries > 0 else 0.0
                out[key] = {
                    "ip": ip,
                    "ok": True,
                    "queries": queries,
                    "blocked": blocked,
                    "blocked_pct": pct,
                }
            else:
                out[key] = {"ip": ip, "ok": False, "error": f"HTTP {r.status_code}"}
        except Exception as exc:
            out[key] = {"ip": ip, "ok": False, "error": str(exc)}

    _AG_NODES_CACHE["ts"] = now
    _AG_NODES_CACHE["nodes"] = out
    return out



import os as _pmx_os
import time as _pmx_time
from pathlib import Path as _pmx_Path
from urllib.parse import urlparse as _pmx_urlparse
import requests as _pmx_req
import urllib3 as _pmx_urllib3

_pmx_urllib3.disable_warnings()
_PMX_NODES_CACHE = {"ts": 0.0, "nodes": None}

def _load_pmx_env_fallback():
    env_file = _pmx_Path("/tmp/callies-dash-release/.env")
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                _pmx_os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def _fetch_proxmox_nodes_stats(ttl: float = 15.0):
    now = _pmx_time.time()
    if _PMX_NODES_CACHE["nodes"] is not None and (now - _PMX_NODES_CACHE["ts"]) < ttl:
        return _PMX_NODES_CACHE["nodes"]

    _load_pmx_env_fallback()
    raw_urls = _pmx_os.environ.get("PROXMOX_URLS") or _pmx_os.environ.get("PROXMOX_URL") or ""
    urls = [u.strip() for u in raw_urls.split(",") if u.strip()]
    token_id = (_pmx_os.environ.get("PROXMOX_TOKEN_ID") or "").strip()
    token_secret = (_pmx_os.environ.get("PROXMOX_TOKEN_SECRET") or "").strip()

    headers = {}
    if token_id and token_secret:
        headers["Authorization"] = f"PVEAPIToken={token_id}={token_secret}"

    nodes_out = {}
    for u in urls:
        p = _pmx_urlparse(u)
        host = p.hostname
        if not host:
            continue
        port = p.port or 8006
        scheme = p.scheme or "https"
        base = f"{scheme}://{host}:{port}"

        entry = {
            "ip": host,
            "ok": False,
            "node_name": None,
            "cpu_pct": None,
            "mem_pct": None,
            "vms_running": None,
            "lxcs_running": None,
        }

        try:
            r_nodes = _pmx_req.get(f"{base}/api2/json/nodes", headers=headers, timeout=5.0, verify=False)
            if r_nodes.status_code != 200:
                entry["error"] = f"HTTP {r_nodes.status_code}"
                nodes_out[host] = entry
                continue

            data_nodes = r_nodes.json().get("data") or []
            if not data_nodes:
                entry["error"] = "Empty nodes list"
                nodes_out[host] = entry
                continue

            host_lower = (host or "").lower()
            host_prefix = host_lower.split(".")[0]
            n_info = next(
                (
                    item for item in data_nodes
                    if (item.get("ip") and str(item.get("ip")).lower() == host_lower)
                    or (item.get("node") and str(item.get("node")).lower() in {host_lower, host_prefix})
                ),
                None,
            )
            if n_info is None:
                try:
                    for item in read_services():
                        svc_url = str(item.get("url") or "")
                        svc_ip = str(item.get("ip") or "")
                        if host_lower and (host_lower in svc_url.lower() or host_lower in svc_ip.lower()):
                            cand_name = (str(item.get("name") or "") + " " + str(item.get("id") or "")).lower()
                            matched = next(
                                (d for d in data_nodes if d.get("node") and str(d.get("node")).lower() in cand_name),
                                None,
                            )
                            if matched:
                                n_info = matched
                                break
                            alias_map = {"1st": "primary-node", "node1": "primary-node", "pve-node1": "primary-node", "2nd": "secondary-node", "node2": "secondary-node", "pve-node2": "secondary-node", "quorum": "quorum-node", "pve-quorum": "quorum-node", "ai": "home-ai", "pve-ai": "home-ai"}
                            for k, target_n in alias_map.items():
                                if k in cand_name:
                                    matched_alias = next((d for d in data_nodes if str(d.get("node") or "").lower() == target_n), None)
                                    if matched_alias:
                                        n_info = matched_alias
                                        break
                            if n_info is not None:
                                break
                except Exception:
                    pass
            if n_info is None:
                n_info = data_nodes[0]
            pve_node = n_info.get("node")
            if not pve_node:
                entry["error"] = "Missing node name"
                nodes_out[host] = entry
                continue

            entry["node_name"] = pve_node
            entry["ok"] = True

            # Status (CPU & RAM)
            r_st = _pmx_req.get(f"{base}/api2/json/nodes/{pve_node}/status", headers=headers, timeout=5.0, verify=False)
            if r_st.status_code == 200:
                st = r_st.json().get("data") or {}
                cpu_val = st.get("cpu")
                if cpu_val is not None:
                    entry["cpu_pct"] = round(float(cpu_val) * 100.0, 1)
                mem_obj = st.get("memory") or {}
                mem_used = mem_obj.get("used")
                mem_total = mem_obj.get("total")
                if mem_used is not None and mem_total:
                    entry["mem_pct"] = round((float(mem_used) / float(mem_total)) * 100.0, 1)

            # Running VMs (qemu)
            r_qemu = _pmx_req.get(f"{base}/api2/json/nodes/{pve_node}/qemu", headers=headers, timeout=5.0, verify=False)
            if r_qemu.status_code == 200:
                q_list = r_qemu.json().get("data") or []
                entry["vms_running"] = sum(1 for item in q_list if item.get("status") == "running")

            # Running LXCs
            r_lxc = _pmx_req.get(f"{base}/api2/json/nodes/{pve_node}/lxc", headers=headers, timeout=5.0, verify=False)
            if r_lxc.status_code == 200:
                l_list = r_lxc.json().get("data") or []
                entry["lxcs_running"] = sum(1 for item in l_list if item.get("status") == "running")

        except Exception as exc:
            entry["error"] = str(exc)

        nodes_out[host] = entry

    _PMX_NODES_CACHE["ts"] = now
    _PMX_NODES_CACHE["nodes"] = nodes_out
    return nodes_out



@app.route("/api/remote/ssh", methods=["POST"])

@app.route("/api/remote/embed-check", methods=["POST"])
def api_remote_embed_check():
    from urllib.parse import urlparse
    import socket
    from flask import request, jsonify

    data = request.get_json(silent=True) or {}
    raw_url = (data.get("url") or "").strip()
    if not raw_url:
        return jsonify({"ok": False, "error": "Missing embed URL"}), 400
    parsed = urlparse(raw_url if "://" in raw_url else "http://" + raw_url)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if not host:
        return jsonify({"ok": False, "error": "Invalid URL host"}), 400
    try:
        with socket.create_connection((host, port), timeout=3):
            return jsonify({"ok": True, "url": raw_url, "host": host, "port": port})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc), "url": raw_url}), 200

@app.route("/api/remote/ssh", methods=["POST"])
def api_remote_ssh():
    import os
    import socket
    import paramiko
    from flask import request, jsonify

    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "test").strip()
    host = (data.get("host") or "").strip()
    port = int(data.get("port") or 22)
    username = (data.get("username") or "root").strip()
    auth_mode = (data.get("auth_mode") or "password").strip()
    password = data.get("password") or ""
    key_path = (data.get("key_path") or "~/.ssh/id_ed25519").strip()
    command = data.get("command") or "uname -a && uptime -p"
    pubkey = (data.get("pubkey") or "").strip()

    if not host:
        return jsonify({"ok": False, "error": "Missing host"}), 400

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        connect_kwargs = {
            "hostname": host,
            "port": port,
            "username": username,
            "timeout": 6,
            "banner_timeout": 6,
            "auth_timeout": 6,
            "look_for_keys": False,
            "allow_agent": False,
        }
        if auth_mode == "key":
            expanded_key = os.path.expanduser(key_path)
            if not os.path.isfile(expanded_key):
                return jsonify({"ok": False, "error": f"Key not found: {expanded_key}"}), 400
            connect_kwargs["pkey"] = (
                paramiko.Ed25519Key.from_private_key_file(expanded_key)
                if "ed25519" in expanded_key
                else paramiko.RSAKey.from_private_key_file(expanded_key)
            )
        else:
            connect_kwargs["password"] = password

        client.connect(**connect_kwargs)

        if action == "test":
            return jsonify({"ok": True, "message": f"Connected to {username}@{host}:{port} ({auth_mode})"})

        if action == "install_key":
            if not pubkey:
                ed_pub = os.path.expanduser("~/.ssh/id_ed25519.pub")
                if not os.path.isfile(ed_pub):
                    os.makedirs(os.path.expanduser("~/.ssh"), exist_ok=True)
                    os.system('ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 >/dev/null 2>&1')
                if os.path.isfile(ed_pub):
                    pubkey = Path(ed_pub).read_text(encoding="utf-8").strip()
            if not pubkey:
                return jsonify({"ok": False, "error": "No public key available"}), 400
            safe_key = pubkey.replace('"', '\"')
            setup_cmd = (
                f'mkdir -p ~/.ssh && chmod 700 ~/.ssh && '
                f'(grep -qxF "{safe_key}" ~/.ssh/authorized_keys 2>/dev/null || echo "{safe_key}" >> ~/.ssh/authorized_keys) && '
                f'chmod 600 ~/.ssh/authorized_keys && echo "KEY_INSTALLED"'
            )
            _, stdout, stderr = client.exec_command(setup_cmd, timeout=10)
            out = stdout.read().decode("utf-8", errors="replace").strip()
            err = stderr.read().decode("utf-8", errors="replace").strip()
            return jsonify({"ok": True, "stdout": out, "stderr": err, "pubkey": pubkey})

        _, stdout, stderr = client.exec_command(command, timeout=15)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        rc = stdout.channel.recv_exit_status()
        return jsonify({"ok": rc == 0, "exit_code": rc, "stdout": out, "stderr": err})
    except (paramiko.SSHException, socket.error, OSError, Exception) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        try:
            client.close()
        except Exception:
            pass

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)




import os
from functools import wraps
from flask import session, request, redirect, url_for, render_template_string

ADMIN_PASSWORD = os.environ.get("CALLIES_ADMIN_PASS", "")

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("is_admin"):
            return jsonify({"error": "Admin login required"}), 401
        return f(*args, **kwargs)
    return decorated_function

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        pwd = request.form.get("password", "")
        if pwd == ADMIN_PASSWORD:
            session["is_admin"] = True
            return redirect(url_for("home"))
        else:
            error = "Maling password!"
    
    login_html = """
    <!DOCTYPE html>
    <html>
    <head>
      <title>Callie's Servers - Admin Login</title>
      <style>
        body { background: #0b0f19; color: #e2e8f0; font-family: system-ui, sans-serif; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }
        .card { background: #151d30; padding: 2rem; border-radius: 8px; border: 1px solid #1e293b; width: 320px; box-shadow: 0 4px 12px rgba(0,0,0,0.5); }
        h2 { margin-top: 0; color: #38bdf8; font-size: 1.25rem; }
        input[type="password"] { width: 100%; padding: 0.6rem; margin: 1rem 0; background: #0b0f19; border: 1px solid #334155; color: #fff; border-radius: 4px; box-sizing: border-box; }
        button { width: 100%; padding: 0.6rem; background: #0284c7; border: none; color: white; border-radius: 4px; font-weight: bold; cursor: pointer; }
        button:hover { background: #0369a1; }
        .error { color: #f87171; font-size: 0.875rem; }
        .back { display: block; text-align: center; margin-top: 1rem; color: #94a3b8; text-decoration: none; font-size: 0.85rem; }
      </style>
    </head>
    <body>
      <div class="card">
        <h2>Admin Authentication</h2>
        {% if error %}<div class="error">{{ error }}</div>{% endif %}
        <form method="POST">
          <input type="password" name="password" placeholder="Enter Admin Password" required autofocus>
          <button type="submit">Unlock CRUD Operations</button>
        </form>
        <a href="/" class="back">&larr; Return to View-Only Dashboard</a>
      </div>
    </body>
    </html>
    """
    return render_template_string(login_html, error=error)

@app.route("/logout")
def logout():
    session.pop("is_admin", None)
    return redirect(url_for("home"))


def get_mikrotik_stats():
    # Placeholder/Mock or RouterOS API call logic
    # In real deployment: fetch via RouterOS API / REST / SNMP
    try:
        import os, requests
        mt_host = os.getenv("MIKROTIK_HOST", "192.0.2.1")
        mt_user = os.getenv("MIKROTIK_USER", "admin")
        mt_pass = os.getenv("MIKROTIK_PASS", "")
        # Return structured stats
        return {
            "ok": True,
            "cpu_pct": 3,
            "mem_pct": 24.5,
            "uptime": "12d 4h"
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


# === MIKROTIK_TELEMETRY_START ===
import os as _mt_os
import time as _mt_time
import requests as _mt_req

_MT_CACHE = {"ts": 0.0, "data": None}

def _fetch_mikrotik_stats(ttl: float = 2.5):
    now = _mt_time.time()
    if _MT_CACHE["data"] is not None and (now - _MT_CACHE["ts"]) < ttl:
        return _MT_CACHE["data"]

    host = (_mt_os.environ.get("MIKROTIK_HOST") or _mt_os.environ.get("MIKROTIK_URL") or "192.0.2.1").strip()
    if not host.startswith(("http://", "https://")):
        base_url = f"http://{host}"
    else:
        base_url = host.rstrip("/")

    user = _mt_os.environ.get("MIKROTIK_USER", "").strip()
    pwd = _mt_os.environ.get("MIKROTIK_PASS", "").strip()
    auth = (user, pwd) if (user or pwd) else None

    result = {"ok": False}
    if auth:
        try:
            r = _mt_req.get(f"{base_url}/rest/system/resource", auth=auth, timeout=2.0, verify=False)
            if r.status_code == 200:
                d = r.json()
                if isinstance(d, list) and d:
                    d = d[0]
                if isinstance(d, dict):
                    cpu = d.get("cpu-load")
                    total_mem = float(d.get("total-memory") or 0)
                    free_mem = float(d.get("free-memory") or 0)
                    mem_pct = round(((total_mem - free_mem) / total_mem) * 100.0, 1) if total_mem > 0 else None
                    result = {
                        "ok": True,
                        "cpu_pct": int(float(cpu)) if cpu is not None else None,
                        "mem_pct": mem_pct,
                        "uptime": str(d.get("uptime") or "").strip() or None,
                    }
        except Exception:
            result = {"ok": False}

    _MT_CACHE["ts"] = now
    _MT_CACHE["data"] = result
    return result
# === MIKROTIK_TELEMETRY_END ===
