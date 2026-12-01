"""MCP server for the service platform: assets, work orders and parts.

This is the integration boundary between the assistant and the company's systems of record
(CMMS / work-order system, asset register, parts inventory). The agent never reads those
systems directly; it goes through the tools below over the Model Context Protocol.

The backend here is a MOCK: the "systems" are the JSON files in data/ (fictional
NorthwindOps). Swapping in a real CMMS (Maximo, ServiceNow, SAP PM, ...) means changing the
_backend functions in this file only; the agent and UIs do not change.

Run standalone (stdio transport, what the agent uses):
    .venv\\Scripts\\python mcp_server\\service_platform.py
Inspect it with any MCP client, e.g. `npx @modelcontextprotocol/inspector`, pointing at that command.

Tools
    lookup_asset            read-only   find installed assets by id / tag / serial / QR, or by site + model
    get_asset               read-only   one asset by asset_id (used to validate drafts)
    get_work_order_history  read-only   past work orders for an asset or model
    check_parts             read-only   price, stock and fit for part numbers
    create_work_order       WRITE       submit an APPROVED draft; requires a known technician as approver

The write tool is deliberately NOT given to the LLM agent. Only application code calls it, after a
technician presses Approve (human-in-the-loop). The server enforces the approver check too, so a
misbehaving client cannot submit without one.
"""
import json
import threading
import time
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SUBMITTED = DATA / "submitted_work_orders.json"
_write_lock = threading.Lock()

mcp = MCPServer(
    "northwind-service-platform",
    instructions="Service platform for Northwind Field Services (mock CMMS): asset register, work-order history, "
                 "parts inventory, and work-order submission (approved drafts only).",
)
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


# ------------------------------------------------------------------ mock backend (JSON files)
def _load(name):
    # Read on every call so items added through the UI (new equipment) are visible without a restart.
    return json.loads((DATA / name).read_text(encoding="utf-8"))


ASSET_KEYS = ("asset_id", "asset_tag", "model_id", "site_id", "location", "status", "criticality", "last_pm_date")
WO_KEYS = ("wo_id", "asset_id", "title", "issue_category", "priority", "status", "root_cause", "resolution",
           "parts_used", "opened_at", "voice_notes")


def _ids(a):
    return {a["asset_id"].upper(), a["asset_tag"].upper(), a["serial_number"].upper(), a["qr_code"].upper()}


# ------------------------------------------------------------------ tools
@mcp.tool(annotations=READ_ONLY)
def lookup_asset(asset_ref: str | None = None, site_id: str | None = None, model_id: str | None = None) -> dict[str, Any]:
    """Find installed assets by asset id, asset tag, serial number or QR code (asset_ref), or by site and/or model.
    site_id also accepts a site, customer or city name. exact_match is the asset_id when asset_ref identified
    exactly one asset."""
    assets, sites = _load("assets.json"), _load("sites.json")
    if site_id and site_id not in {x["site_id"] for x in sites}:
        name = site_id.lower()
        match = [x["site_id"] for x in sites if name in f"{x['name']} {x['customer']} {x['city']}".lower()]
        site_id = match[0] if match else site_id
    ref = (asset_ref or "").strip().upper()
    hits = [a for a in assets if ref and ref in _ids(a)]
    exact = hits[0]["asset_id"] if len(hits) == 1 else None
    if not hits and (site_id or model_id):
        hits = [a for a in assets if (not site_id or a["site_id"] == site_id) and (not model_id or a["model_id"] == model_id)]
    return {"assets": [{k: a[k] for k in ASSET_KEYS} for a in hits[:10]], "exact_match": exact}


@mcp.tool(annotations=READ_ONLY)
def get_asset(asset_id: str) -> dict[str, Any]:
    """One asset by its asset_id. found=false if there is no such asset."""
    a = next((a for a in _load("assets.json") if a["asset_id"] == asset_id), None)
    return {"found": bool(a), "asset": {k: a[k] for k in ASSET_KEYS} if a else None}


@mcp.tool(annotations=READ_ONLY)
def get_work_order_history(asset_id: str | None = None, model_id: str | None = None, limit: int = 5) -> dict[str, Any]:
    """Past work orders for an asset (or, if no asset is given, for an equipment model), newest first."""
    wos = [w for w in _load("work_orders.json")
           if (asset_id and w["asset_id"] == asset_id) or (not asset_id and model_id and w["model_id"] == model_id)]
    wos = sorted(wos, key=lambda w: w["opened_at"], reverse=True)[:max(1, min(int(limit), 20))]
    return {"work_orders": [{k: w.get(k) for k in WO_KEYS} for w in wos]}


@mcp.tool(annotations=READ_ONLY)
def check_parts(part_numbers: list[str]) -> dict[str, Any]:
    """Description, price, stock on hand, warehouse and compatible models for each part number."""
    parts = {p["part_number"]: p for p in _load("parts.json")}
    out = []
    for pn in part_numbers[:20]:
        p = parts.get(str(pn).strip().upper())
        out.append({"part_number": pn, "found": bool(p),
                    **({k: p[k] for k in ("description", "fits_models", "unit_price_usd", "stock_on_hand", "warehouse")}
                       if p else {})})
    return {"parts": out}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def create_work_order(draft: dict[str, Any], approved_by: str, idempotency_key: str | None = None) -> dict[str, Any]:
    """Submit a technician-APPROVED work-order draft to the work-order system. approved_by must be a known
    technician id. Re-sending the same idempotency_key returns the work order created the first time."""
    techs = {t["tech_id"] for t in _load("technicians.json")}
    if approved_by not in techs:
        raise ToolError("approval required: approved_by must be a known technician id")
    if draft.get("status") != "pending_technician_approval":
        raise ToolError("only a pending work-order draft can be submitted")
    with _write_lock:
        existing = json.loads(SUBMITTED.read_text(encoding="utf-8")) if SUBMITTED.exists() else []
        if idempotency_key:
            prev = next((w for w in existing if w.get("idempotency_key") == idempotency_key), None)
            if prev:
                return prev
        wo = {**draft, "status": "submitted", "approved_by": approved_by, "wo_id": f"WO-NEW-{len(existing) + 1:04d}",
              "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "idempotency_key": idempotency_key,
              "submitted_via": "mcp:northwind-service-platform"}
        existing.append(wo)
        SUBMITTED.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return wo


if __name__ == "__main__":
    mcp.run()  # stdio transport
