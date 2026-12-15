# callies-dash

A lightweight, self-hosted homelab dashboard built with Flask and Gunicorn, designed around predictable service definitions, internal naming conventions, live card telemetry, and optional Zabbix/integration helpers. Built to give homelab operators a fast, low-overhead single pane of glass without heavy frontend frameworks or bloated telemetry stacks, it keeps service links, status checks, and infrastructure metrics organized and easy to maintain.

## Features

- **Service Directory & Quick Access:** JSON-driven service definitions (`services.json`) with sections, URLs, IP/host metadata, configured `.internal` domains, and SSH quick-reference strings so every node and service stays easy to find, launch, and reference in one place.
- **Live Telemetry & Card Badges:** Optional telemetry endpoints and card helpers for Proxmox nodes, AdGuard Home, and MikroTik alongside service reachability checks, surfacing key CPU, memory, workload, DNS, or router stats directly on cards while keeping unrelated service cards isolated from mismatched node metrics.
- **Zabbix Integration & Helpers:** Includes `zabbix_graph_helper.py` plus utility scripts (`list_zabbix_items.py`, `check_all_mapped.py`, and `set_zabbix_itemid.py`) for mapping and querying Zabbix item series, helping you inspect available metrics, verify mapped items, and query historical series without manually digging through raw item IDs.
- **Clean Separation of Concerns:** Designed for HTTP/HTTPS service links and status/telemetry views while keeping dedicated remote-console tools (such as SSH/VNC/RDP managers) in their own workflows so the dashboard stays responsive, focused, and easy to reason about.
- **Environment & Config Templates:** Uses `.env` and `services.json` locally while keeping `.env.example` and `services.example.json` sanitized in version control, making it straightforward to spin up a new instance or share the codebase safely without leaking private network layouts, tokens, or credentials.

## Project Structure

- `app.py` — Main Flask application, service reading/management logic, and telemetry/API routes
- `zabbix_graph_helper.py` — Zabbix item lookup, resolution, and historical series helpers
- `list_zabbix_items.py` — CLI helper to inspect available Zabbix items and IDs
- `check_all_mapped.py` — CLI helper to verify service-to-item mappings across configured services
- `set_zabbix_itemid.py` — CLI helper to update or assign Zabbix item IDs in `services.json`
- `templates/index.html` — Dashboard UI template, card layout, and client-side rendering/telemetry logic
- `static/` — Static assets, stylesheets, and service/node icons
- `services.example.json` — Sample sanitized service definitions illustrating expected fields and structure
- `.env.example` — Example environment variables template for endpoints, credentials, and API tokens
- `.gitignore` — Ignores secrets, local configs (`services.json`, `.env`), virtual environments (`venv/`), backups, and cache files
- `requirements.txt` — Python dependencies required to run the application and helpers

## Quick Start

1. Clone the repository and enter the directory:

   **Bash**

   `git clone https://github.com/enricagra/diy-dashboard.git`  
   `cd diy-dashboard`

2. Create and activate a virtual environment, then install dependencies:

   **Bash**

   `python3 -m venv venv`  
   `source venv/bin/activate`  
   `pip install -r requirements.txt`

3. Create your local environment and service configuration files from the provided templates so your personal endpoints and definitions stay separated from tracked files:

   **Bash**

   `cp .env.example .env`  
   `cp services.example.json services.json`

4. Edit `.env` and `services.json` with your own endpoints, tokens, `.internal` domains, and homelab services, and optionally run the Zabbix helper scripts to map item IDs. Do not commit `.env` or `services.json` with real credentials or private network details.

5. Run with Gunicorn bound to a local interface (ideal behind a reverse proxy or local tunnel):

   **Bash**

   `gunicorn -w 2 -b 127.0.0.1:5000 --timeout 15 app:app`

6. For persistent background execution on Linux, wrap the Gunicorn command in a `systemd` service unit pointing to your project path and virtual environment so it starts automatically on boot and recovers cleanly if restarted.

## Notes

- This project reflects a personal homelab workflow and may require adjustments to match your own network layout, reverse proxy, firewall rules, or authentication setup.
- Optional integrations (such as Proxmox, AdGuard Home, MikroTik, and Zabbix) degrade gracefully or can be left unconfigured if you only want a lightweight service directory.
- Always review configurations, environment files, and `git diff` output before publishing changes to ensure no tokens, passwords, or sensitive environment values are included.
