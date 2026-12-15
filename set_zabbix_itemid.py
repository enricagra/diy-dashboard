import json
from pathlib import Path

path = Path("/tmp/callies-dash-release/services.json")
items = json.loads(path.read_text(encoding="utf-8"))

# Ilagay dito: "service-id": "numeric_zabbix_itemid"
updates = {
    "pve-node1": "",
    "pve-node2": "",
    "pve-quorum": "",
    "pve-ai": "",
    "dns-primary": "",
    "dns-secondary": "",
    "mikrotik-router": "",
    "zabbix-monitoring": "",
}

active_updates = {k: str(v).strip() for k, v in updates.items() if str(v).strip()}
changed = []

for row in items:
    sid = row.get("id")
    if sid in active_updates:
        row["zabbix_itemid"] = active_updates[sid]
        changed.append(f"{sid}={active_updates[sid]}")

tmp = path.with_suffix(".json.tmp")
tmp.write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
tmp.replace(path)

print("Updated:", ", ".join(changed) if changed else "None (lagyan muna ng itemid sa updates)")
