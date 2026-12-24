"""Plain-English exception explanations behind a provider interface.

* TemplateExplainer (default) - deterministic, offline, fully tested.
* AnthropicExplainer - optional adapter for the Claude API. UNTESTED in this repo
  (no API key in CI); enable with AP_EXPLAINER=anthropic and an Anthropic credential.
  Requires `pip install anthropic`.
"""
from __future__ import annotations

import os
from typing import Protocol

ACTIONS = {
    "DUPLICATE_INVOICE": "Hold payment and confirm with the supplier that this is a resubmission; void the copy.",
    "NO_PO": "Ask the requester for a valid PO number or route for non-PO approval.",
    "VENDOR_MISMATCH": "Check the vendor master and remit-to details before any payment; possible misdirected or fraudulent invoice.",
    "MISSING_RECEIPT": "Ask receiving to confirm delivery and post the goods receipt, or dispute the invoice.",
    "QTY_OVER_RECEIPT": "Pay only the received quantity or request a credit note for the shortfall.",
    "QTY_OVER_PO": "Ask the buyer to amend the PO or request a credit note for the excess quantity.",
    "PRICE_VARIANCE": "Ask the buyer to confirm the agreed price; request a credit note or approve a PO change.",
    "UNMATCHED_LINE": "Ask the buyer whether the extra charge was agreed; otherwise short-pay the line.",
    "TAX_MISMATCH": "Ask the tax team to confirm the applicable rate and request a corrected invoice.",
    "TOTAL_MISMATCH": "Return the invoice to the supplier: header total does not add up.",
}

REASON_TEXT = {
    "DUPLICATE_INVOICE": "it appears to duplicate an invoice already received",
    "NO_PO": "the referenced purchase order does not exist",
    "VENDOR_MISMATCH": "the invoicing vendor differs from the vendor on the purchase order",
    "MISSING_RECEIPT": "no goods receipt has been posted for the billed items",
    "QTY_OVER_RECEIPT": "it bills more units than were received",
    "QTY_OVER_PO": "it bills more units than remain open on the purchase order",
    "PRICE_VARIANCE": "unit prices exceed the PO price beyond tolerance",
    "UNMATCHED_LINE": "it contains a line that matches nothing on the purchase order",
    "TAX_MISMATCH": "the tax amount differs from the tax recomputed from PO tax rates",
    "TOTAL_MISMATCH": "the header total does not equal the lines plus tax",
}


class ExplanationProvider(Protocol):
    name: str

    def explain(self, invoice: dict) -> str: ...


class TemplateExplainer:
    """Deterministic explanation built from reason codes and match details."""

    name = "template"

    def explain(self, invoice: dict) -> str:
        if invoice.get("status") != "EXCEPTION":
            return ""
        codes = [c for c in str(invoice.get("reason_codes", "")).split(";") if c]
        primary = invoice.get("primary_reason") or (codes[0] if codes else "")
        reasons = "; ".join(REASON_TEXT.get(c, c) for c in codes)
        text = (f"Invoice {invoice.get('invoice_number')} from {invoice.get('vendor_name') or invoice.get('vendor_id')} "
                f"(${float(invoice.get('total_amount', 0)):,.2f}, {invoice.get('po_number')}) is on hold because {reasons}. "
                f"Amount at risk: ${float(invoice.get('amount_at_risk', 0)):,.2f}.")
        if invoice.get("details"):
            text += f" Evidence: {invoice['details']}."
        if primary in ACTIONS:
            text += f" Next step: {ACTIONS[primary]}"
        return text


class AnthropicExplainer:
    """Optional Claude-backed explainer. UNTESTED here - requires network and credentials."""

    name = "anthropic"

    def __init__(self, model: str | None = None, client=None):
        self.model = model or os.environ.get("AP_LLM_MODEL", "claude-opus-5-5")
        if client is None:
            import anthropic  # optional dependency
            client = anthropic.Anthropic()
        self.client = client
        self._fallback = TemplateExplainer()

    def explain(self, invoice: dict) -> str:
        if invoice.get("status") != "EXCEPTION":
            return ""
        facts = self._fallback.explain(invoice)
        response = self.client.messages.create(
            model=self.model,
            max_tokens=400,
            system=("You are an accounts-payable analyst. Rewrite the facts into a short, plain-English note "
                    "for the approver. Do not add numbers that are not in the facts."),
            messages=[{"role": "user", "content": facts}],
        )
        if getattr(response, "stop_reason", None) == "refusal":
            return facts
        text = "".join(getattr(b, "text", "") for b in response.content if getattr(b, "type", "") == "text")
        return text.strip() or facts


def get_provider(name: str | None = None) -> ExplanationProvider:
    name = (name or os.environ.get("AP_EXPLAINER") or "template").lower()
    if name == "template":
        return TemplateExplainer()
    if name == "anthropic":
        return AnthropicExplainer()
    raise ValueError(f"unknown explainer provider: {name}")
