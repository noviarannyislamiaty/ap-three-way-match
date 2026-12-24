"""FastAPI service: POST a batch of POs, receipts and invoices, get match results back.

Run: uvicorn apmatch.api:app --port 8000
"""
from __future__ import annotations

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import __version__
from .config import ConfigError, load_config
from .explain import TemplateExplainer
from .matcher import run_match
from .report import summarize


class POLine(BaseModel):
    po_number: str
    vendor_id: str
    line_no: int
    item_code: str = ""
    description: str
    qty_ordered: float = Field(ge=0)
    unit_price: float = Field(ge=0)
    tax_rate: float = Field(ge=0, lt=1)


class Receipt(BaseModel):
    gr_number: str
    po_number: str
    line_no: int
    qty_received: float = Field(ge=0)


class InvoiceLine(BaseModel):
    line_no: int
    description: str
    qty: float = Field(ge=0)
    unit_price: float = Field(ge=0)
    vendor_part: str = ""


class Invoice(BaseModel):
    invoice_id: str
    invoice_number: str
    vendor_id: str
    po_number: str
    invoice_date: str
    tax_amount: float
    total_amount: float
    lines: list[InvoiceLine]


class Vendor(BaseModel):
    vendor_id: str
    vendor_name: str


class MatchRequest(BaseModel):
    purchase_orders: list[POLine]
    goods_receipts: list[Receipt] = []
    invoices: list[Invoice]
    vendors: list[Vendor] = []
    config_overrides: dict = {}


app = FastAPI(title="AP 3-way match engine", version=__version__)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.post("/match")
def match(req: MatchRequest) -> dict:
    try:
        cfg = load_config(overrides=req.config_overrides or None)
    except ConfigError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not req.invoices:
        raise HTTPException(status_code=422, detail="no invoices supplied")
    headers = [i.model_dump(exclude={"lines"}) for i in req.invoices]
    lines = [{"invoice_id": i.invoice_id, **ln.model_dump()} for i in req.invoices for ln in i.lines]
    gr_cols = ["gr_number", "po_number", "line_no", "qty_received"]
    frames = {
        "purchase_orders": pd.DataFrame([p.model_dump() for p in req.purchase_orders],
                                        columns=list(POLine.model_fields)),
        "goods_receipts": pd.DataFrame([g.model_dump() for g in req.goods_receipts], columns=gr_cols),
        "invoice_headers": pd.DataFrame(headers),
        "invoice_lines": pd.DataFrame(lines, columns=["invoice_id", "line_no", "description", "qty", "unit_price",
                                                      "vendor_part"]),
        "vendors": pd.DataFrame([v.model_dump() for v in req.vendors], columns=["vendor_id", "vendor_name"]),
    }
    result = run_match(frames, cfg)
    explainer = TemplateExplainer()
    invoices = result.invoices.copy()
    invoices["explanation"] = [explainer.explain(r) for r in invoices.to_dict("records")]
    summary = summarize(invoices, result.lines, cfg)
    clean = lambda df: df.astype(object).where(pd.notna(df), None).to_dict("records")  # noqa: E731
    return {"summary": {k: summary[k] for k in ("invoices", "match_rate", "exceptions", "amount_at_risk_caught",
                                                "status_counts", "roi")},
            "invoices": clean(invoices), "lines": clean(result.lines)}
