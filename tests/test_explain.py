import pytest

from apmatch.explain import AnthropicExplainer, TemplateExplainer, get_provider

EXC = {"status": "EXCEPTION", "invoice_number": "KF-1", "vendor_name": "Kestrel (fictional)", "total_amount": 108.0,
       "po_number": "PO-1", "reason_codes": "PRICE_VARIANCE", "primary_reason": "PRICE_VARIANCE",
       "amount_at_risk": 10.0, "details": "line 1: unit price 1.10 vs PO 1.00"}


def test_template_is_deterministic_and_mentions_facts():
    t = TemplateExplainer()
    a, b = t.explain(EXC), t.explain(dict(EXC))
    assert a == b
    assert "KF-1" in a and "$10.00" in a and "credit note" in a


def test_template_empty_for_matched():
    assert TemplateExplainer().explain({"status": "MATCHED"}) == ""


def test_get_provider_default_and_unknown(monkeypatch):
    monkeypatch.delenv("AP_EXPLAINER", raising=False)
    assert get_provider().name == "template"
    with pytest.raises(ValueError):
        get_provider("nope")


class _Block:
    type = "text"

    def __init__(self, text):
        self.text = text


class _Resp:
    def __init__(self, text, stop="end_turn"):
        self.content = [_Block(text)]
        self.stop_reason = stop


class _FakeClient:
    def __init__(self, resp):
        self.resp = resp
        self.calls = []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        return self.resp


def test_anthropic_adapter_with_fake_client_uses_facts_prompt():
    fake = _FakeClient(_Resp("Rewritten note."))
    out = AnthropicExplainer(model="test-model", client=fake).explain(EXC)
    assert out == "Rewritten note."
    assert fake.calls[0]["model"] == "test-model"
    assert "KF-1" in fake.calls[0]["messages"][0]["content"]


def test_anthropic_adapter_falls_back_on_refusal():
    fake = _FakeClient(_Resp("", stop="refusal"))
    out = AnthropicExplainer(model="m", client=fake).explain(EXC)
    assert out == TemplateExplainer().explain(EXC)
