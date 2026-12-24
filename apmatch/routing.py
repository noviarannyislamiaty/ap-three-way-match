"""Approval routing by match status, exception reason and invoice amount."""
from __future__ import annotations


def primary_reason(codes: list[str], cfg: dict) -> str:
    """Pick the most important reason code according to routing.reason_priority."""
    if not codes:
        return ""
    priority = cfg["routing"]["reason_priority"]
    ranked = sorted(codes, key=lambda c: priority.index(c) if c in priority else len(priority))
    return ranked[0]


def route(status: str, codes: list[str], total_amount: float, amount_at_risk: float, cfg: dict) -> dict:
    """Return {route_to, approval_level, escalate} for one invoice."""
    r = cfg["routing"]
    if status == "EXCEPTION":
        reason = primary_reason(codes, cfg)
        queue = r.get("queues", {}).get(reason, "AP Clerk")
        escalate = float(amount_at_risk) > float(r["escalate_at_risk_over"])
        route_to = queue + (f" + {r['above_manager']}" if escalate else "")
        return {"route_to": route_to, "approval_level": "EXCEPTION_REVIEW", "escalate": escalate}
    total = float(total_amount)
    if total <= float(r["auto_approve_max"]):
        return {"route_to": "Auto-approve (scheduled for payment)", "approval_level": "AUTO", "escalate": False}
    if total <= float(r["manager_approve_max"]):
        return {"route_to": r["manager"], "approval_level": "MANAGER", "escalate": False}
    return {"route_to": r["above_manager"], "approval_level": "CONTROLLER", "escalate": False}
