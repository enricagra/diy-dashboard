import json
from pathlib import Path
import requests

services = json.loads(Path("/tmp/callies-dash-release/services.json").read_text(encoding="utf-8"))
mapped = [r for r in services if r.get("zabbix_itemid") or r.get("zabbix_itemids") or r.get("zabbix_interfaces")]

print(f"Total mapped cards: {len(mapped)}\n")
for r in mapped:
    sid = r.get("id", "")
    iid = r.get("zabbix_itemid", "")
    ifaces = list((r.get("zabbix_interfaces") or {}).keys())
    try:
        resp = requests.get("http://127.0.0.1:5000/api/zabbix/graph", params={"id": sid, "hours": 6}, timeout=6)
        data = resp.json()
        src = data.get("source", "unknown")
        pts = data.get("points") or []
        last_val = pts[-1] if pts else None
        print(f"{sid:<20} | item={str(iid):<7} | src={src:<15} | pts={len(pts):<3} | last={last_val} | ifaces={ifaces}")
    except Exception as exc:
        print(f"{sid:<20} | item={str(iid):<7} | ERROR: {exc}")
