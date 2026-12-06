"""ITSM and notification adapters (FR-22). Vendor-neutral: one interface, one adapter per product.

SSC selected BMC for enterprise ITSM in 2020 and ServiceNow also holds a framework agreement,
so the platform must not depend on one product. The local adapter keeps tickets inside the
platform; the REST adapters are ready to configure against a test instance during the pilot.
"""
from __future__ import annotations

import os
from typing import Protocol

import httpx


class TicketAdapter(Protocol):
    name: str

    def create(self, title: str, body: str, severity: str, assignee: str) -> str: ...
    def update(self, external_id: str, status: str, note: str) -> None: ...


class LocalAdapter:
    name = "local"

    def create(self, title, body, severity, assignee) -> str:
        return ""

    def update(self, external_id, status, note) -> None:
        return None


class ServiceNowAdapter:
    """Uses the Table API (incident). Configure AIGOV_SNOW_URL, AIGOV_SNOW_USER, AIGOV_SNOW_PASSWORD."""
    name = "servicenow"

    def __init__(self):
        self.url = os.environ["AIGOV_SNOW_URL"].rstrip("/")
        self.auth = (os.environ["AIGOV_SNOW_USER"], os.environ["AIGOV_SNOW_PASSWORD"])

    def create(self, title, body, severity, assignee) -> str:
        r = httpx.post(f"{self.url}/api/now/table/incident", auth=self.auth, timeout=20,
                       json={"short_description": title, "description": body, "urgency": "1" if severity == "High" else "2"})
        r.raise_for_status()
        return r.json()["result"]["sys_id"]

    def update(self, external_id, status, note) -> None:
        state = {"open": "2", "on_hold": "3", "resolved": "6", "closed": "7"}[status]
        httpx.patch(f"{self.url}/api/now/table/incident/{external_id}", auth=self.auth, timeout=20,
                    json={"state": state, "work_notes": note}).raise_for_status()


class BMCHelixAdapter:
    """Uses the Helix ITSM REST API. Configure AIGOV_BMC_URL and AIGOV_BMC_TOKEN."""
    name = "bmc"

    def __init__(self):
        self.url = os.environ["AIGOV_BMC_URL"].rstrip("/")
        self.headers = {"Authorization": f"AR-JWT {os.environ['AIGOV_BMC_TOKEN']}"}

    def create(self, title, body, severity, assignee) -> str:
        r = httpx.post(f"{self.url}/api/arsys/v1/entry/HPD:IncidentInterface_Create", headers=self.headers, timeout=20,
                       json={"values": {"Description": title, "Detailed_Decription": body,
                                        "Impact": "2-Significant/Large" if severity == "High" else "3-Moderate/Limited",
                                        "Urgency": "2-High" if severity == "High" else "3-Medium", "Status": "Assigned"}})
        r.raise_for_status()
        return r.headers.get("Location", "").rsplit("/", 1)[-1]

    def update(self, external_id, status, note) -> None:
        bmc = {"open": "Assigned", "on_hold": "Pending", "resolved": "Resolved", "closed": "Closed"}[status]
        httpx.put(f"{self.url}/api/arsys/v1/entry/HPD:IncidentInterface/{external_id}", headers=self.headers, timeout=20,
                  json={"values": {"Status": bmc, "Resolution": note}}).raise_for_status()


def get_adapter() -> TicketAdapter:
    kind = os.environ.get("AIGOV_ITSM", "local")
    return {"servicenow": ServiceNowAdapter, "bmc": BMCHelixAdapter}.get(kind, LocalAdapter)()


def send_notification(channel: str, text: str) -> bool:
    """Teams incoming webhook if AIGOV_TEAMS_WEBHOOK is set; otherwise the alert stays in the platform."""
    hook = os.environ.get("AIGOV_TEAMS_WEBHOOK")
    if hook and "teams" in channel.lower():
        try:
            httpx.post(hook, json={"text": text}, timeout=10).raise_for_status()
            return True
        except httpx.HTTPError:
            return False
    return False
