import os
import sys
from pathlib import Path
import requests

env_path = Path("/tmp/callies-dash-release/.env")
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

zabbix_url = (os.environ.get("ZABBIX_URL") or "").rstrip("/")
token = os.environ.get("ZABBIX_TOKEN") or ""
host_filter = (sys.argv[1] if len(sys.argv) > 1 else "").strip().lower()

if not zabbix_url or not token:
    print("Error: Kulang ang ZABBIX_URL o ZABBIX_TOKEN sa /tmp/callies-dash-release/.env")
    sys.exit(1)

headers = {"Content-Type": "application/json-rpc"}

def zbx_call(method, params, req_id=1):
    # Subukan muna Bearer header (Zabbix 6.4+/7.x), fallback sa "auth" field kung kailangan
    h = dict(headers)
    h["Authorization"] = f"Bearer {token}"
    payload = {"jsonrpc": "2.0", "method": method, "params": params, "id": req_id}
    r = requests.post(f"{zabbix_url}/api_jsonrpc.php", json=payload, headers=h, timeout=6)
    r.raise_for_status()
    data = r.json()
    if "error" in data and data["error"].get("data", "").lower().find("session") != -1:
        payload["auth"] = token
        r = requests.post(f"{zabbix_url}/api_jsonrpc.php", json=payload, headers=headers, timeout=6)
        r.raise_for_status()
        data = r.json()
    if "error" in data:
        raise RuntimeError(f"Zabbix API error: {data['error']}")
    return data.get("result") or []

hosts = zbx_call("host.get", {"output": ["hostid", "host", "name"]}, 1)
host_map = {}
for h in hosts:
    label = h.get("name") or h.get("host") or ""
    if not host_filter or host_filter in label.lower() or host_filter in (h.get("host") or "").lower():
        host_map[str(h["hostid"])] = label

if not host_map:
    print("Walang tumugmang host sa Zabbix.")
    sys.exit(0)

items = zbx_call(
    "item.get",
    {
        "output": ["itemid", "hostid", "name", "key_", "value_type"],
        "hostids": list(host_map.keys()),
        "monitored": True,
        "sortfield": "name",
    },
    2,
)

for it in items:
    hname = host_map.get(str(it.get("hostid")), str(it.get("hostid")))
    print(f"HOST={hname} | ITEMID={it.get('itemid')} | KEY={it.get('key_')} | NAME={it.get('name')}")
