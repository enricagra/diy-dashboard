import json
import os
import time
from pathlib import Path
import requests

SERVICES_FILE = Path("/tmp/callies-dash-release/services.json")


def get_itemid_for_service(service_id: str) -> str:
    if not service_id or not SERVICES_FILE.exists():
        return ""
    data = json.loads(SERVICES_FILE.read_text(encoding="utf-8"))
    for row in data:
        if row.get("id") == service_id:
            if row.get("zabbix_itemid"):
                return str(row.get("zabbix_itemid") or "").strip()
            zlist = row.get("zabbix_itemids")
            if isinstance(zlist, list) and zlist:
                first = zlist[0]
                return str(first.get("itemid") if isinstance(first, dict) else first).strip()
    return ""


def get_series_items_for_service(service_id: str):
    if not service_id or not SERVICES_FILE.exists():
        return []
    data = json.loads(SERVICES_FILE.read_text(encoding="utf-8"))
    for row in data:
        if row.get("id") == service_id:
            zlist = row.get("zabbix_itemids")
            if isinstance(zlist, list) and zlist:
                out = []
                for idx, entry in enumerate(zlist):
                    if isinstance(entry, dict) and entry.get("itemid"):
                        out.append({
                            "itemid": str(entry["itemid"]).strip(),
                            "label": str(entry.get("label") or f"Series {idx+1}").strip(),
                            "color": str(entry.get("color") or "").strip(),
                            "units": str(entry.get("units") or "").strip(),
                        })
                    elif str(entry).strip():
                        out.append({
                            "itemid": str(entry).strip(),
                            "label": f"Item {entry}",
                            "color": "",
                            "units": "",
                        })
                return out
            single = str(row.get("zabbix_itemid") or "").strip()
            if single:
                return [{"itemid": single, "label": row.get("title") or service_id, "color": "", "units": ""}]
    return []


def _post_rpc(zabbix_url: str, token: str, method: str, params: dict):
    headers = {"Content-Type": "application/json-rpc", "Authorization": f"Bearer {token}"}
    payload = {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
    r = requests.post(f"{zabbix_url}/api_jsonrpc.php", json=payload, headers=headers, timeout=5)
    r.raise_for_status()
    data = r.json()
    if "error" in data and "session" in str(data["error"]).lower():
        payload["auth"] = token
        r = requests.post(
            f"{zabbix_url}/api_jsonrpc.php",
            json=payload,
            headers={"Content-Type": "application/json-rpc"},
            timeout=5,
        )
        r.raise_for_status()
        data = r.json()
    if "error" in data:
        raise RuntimeError(str(data["error"]))
    return data.get("result") or []


def fetch_zabbix_history(itemid: str, hours: int = 6):
    zabbix_url = (os.environ.get("ZABBIX_URL") or "").rstrip("/")
    token = os.environ.get("ZABBIX_TOKEN") or ""
    if not zabbix_url or not token or not itemid:
        return {"error": "Missing ZABBIX_URL, ZABBIX_TOKEN, or itemid", "points": []}

    now = int(time.time())
    windows = [max(1, int(hours)) * 3600, 24 * 3600, 7 * 86400]

    for win_sec in windows:
        time_from = now - win_sec
        for hist_type in (0, 3):
            params = {
                "output": ["clock", "value"],
                "history": hist_type,
                "itemids": [str(itemid)],
                "time_from": time_from,
                "time_till": now,
                "sortfield": "clock",
                "sortorder": "ASC",
                "limit": 300,
            }
            try:
                res = _post_rpc(zabbix_url, token, "history.get", params)
                if res:
                    pts = [{"ts": int(row["clock"]), "value": float(row["value"])} for row in res]
                    vals = [p["value"] for p in pts]
                    return {
                        "itemid": str(itemid),
                        "source_type": f"history_{hist_type}",
                        "last": vals[-1],
                        "min": min(vals),
                        "points": pts,
                    }
            except Exception as exc:
                return {"itemid": str(itemid), "error": str(exc), "points": []}

    for win_sec in windows:
        time_from = now - win_sec
        t_params = {
            "output": ["clock", "value_avg"],
            "itemids": [str(itemid)],
            "time_from": time_from,
            "time_till": now,
            "sortfield": "clock",
            "sortorder": "ASC",
            "limit": 300,
        }
        try:
            tres = _post_rpc(zabbix_url, token, "trend.get", t_params)
            if tres:
                pts = [{"ts": int(row["clock"]), "value": float(row["value_avg"])} for row in tres]
                vals = [p["value"] for p in pts]
                return {
                    "itemid": str(itemid),
                    "source_type": "trend_avg",
                    "last": vals[-1],
                    "min": min(vals),
                    "points": pts,
                }
        except Exception as exc:
            return {"itemid": str(itemid), "error": str(exc), "points": []}

    return {"itemid": str(itemid), "points": []}
