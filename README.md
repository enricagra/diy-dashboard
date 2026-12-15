# callies-dash

A lightweight, self-hosted homelab dashboard built with Flask and Gunicorn, designed around predictable service definitions, internal naming conventions, live card telemetry, and optional Zabbix/integration helpers.

## Features

- **Service Directory & Quick Access:** JSON-driven service definitions (`services.json`) with sections, URLs, IP/host metadata, configured `.internal` domains, and SSH quick-reference strings.
- **Live Telemetry & Card Badges:** Optional telemetry endpoints and card helpers for Proxmox nodes, AdGuard Home, and MikroTik alongside service reachability checks.
- **Zabbix Integration & Helpers:** Includes `zabbix_graph_helper.py` plus utility scripts (`list_zabbix_items.py`, `check_all_mapped.py`, and `set_zabbix_itemid.py`) for mapping and querying Zabbix item series.
- **Clean Separation of Concerns:** Designed for HTTP/HTTPS service links and status/telemetry views while keeping dedicated remote-console tools (such as SSH/VNC/RDP managers) in their own workflows.
- **Environment & Config Templates:** Uses `.env` and `services.json` locally while keeping `.env.example` and `services.example.json` sanitized in version control.

## Project Structure

- `app.py` — Main Flask application and telemetry/API routes
- `zabbix_graph_helper.py` — Zabbix item lookup and history helpers
- `list_zabbix_items.py` — CLI helper to inspect Zabbix items
- `check_all_mapped.py` — CLI helper to verify service-to-item mappings
- `set_zabbix_itemid.py` — CLI helper to update Zabbix item IDs in `services.json`
- `templates/index.html` — Dashboard UI template and client-side rendering/telemetry logic
- `static/` — Static assets and icons
- `services.example.json` — Sample sanitized service definitions
- `.env.example` — Example environment variables template
- `.gitignore` — Ignores secrets, local configs, `venv/`, and cache files
- `requirements.txt` — Python dependencies

## Quick Start

1. Clone the repository and enter the directory:

   ```bash
   git clone [https://github.com/enricagra/diy-dashboard.git](https://github.com/enricagra/diy-dashboard.git) && cd diy-dashboard
