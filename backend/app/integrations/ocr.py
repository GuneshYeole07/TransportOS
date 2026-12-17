"""OCR + extraction pipeline. Output is always a *suggestion* that a human must approve."""
import io
import re
from dataclasses import dataclass, field

VEHICLE_RE = re.compile(r"\b([A-Z]{2})[\s-]?(\d{1,2})[\s-]?([A-Z]{1,3})[\s-]?(\d{4})\b")
DATE_RE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")
AMOUNT_RE = re.compile(r"(?:₹|rs\.?|inr|amount|total|amt)[^\d]{0,12}(\d[\d,.]*\d)", re.I)
INVOICE_RE = re.compile(r"(?:invoice|bill|receipt|slip|txn|transaction)\s*(?:n[oa]\.?|number|#|id)?\W{0,3}\s*([A-Z]{0,4}\d[A-Z0-9/\-]{2,})", re.I)
WEIGHT_RE = re.compile(r"(?:net|gross|tare)?\s*(?:wt|weight)\.?\s*[:\-]?\s*([\d,]+(?:\.\d+)?)\s*(kg|kgs|mt|ton|tonnes)?", re.I)
LITRES_RE = re.compile(r"([\d]+(?:\.\d+)?)\s*(?:l|ltr|ltrs|lir|litres|liters)\b", re.I)
QTY_RE = re.compile(r"(?:qty|quantity|packages|bags|nos)\.?\s*[:\-]?\s*(\d+)", re.I)
GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")

CLASS_KEYWORDS = {
    "FUEL_RECEIPT": ["diesel", "hsd", "petrol", "fuel", "litre", "ltr", "pump"],
    "TOLL_RECEIPT": ["toll", "fastag", "nhai", "plaza"],
    "WEIGHBRIDGE": ["weighbridge", "weigh bridge", "gross", "tare", "net wt"],
    "POD": ["proof of delivery", "received in good condition", "receiver", "consignee signature"],
    "LR": ["lorry receipt", "consignment note", "consignor", "consignee"],
    "INVOICE": ["tax invoice", "gstin", "invoice no"],
}


@dataclass
class OcrResult:
    provider: str
    text: str
    fields: dict = field(default_factory=dict)
    classified_type: str | None = None
    confidence: float = 0.0
    error: str | None = None


def _num(s: str) -> float:
    """Normalise OCR'd numbers: '13,998.00', '13.998.00' and '1,23,456' all parse sensibly."""
    s = s.strip(".,")
    m = re.match(r"^(.*?)[.,](\d{2})$", s)
    whole, frac = (m.group(1), m.group(2)) if m else (s, "0")
    whole = re.sub(r"[.,]", "", whole)
    return float(f"{whole or 0}.{frac}")


def extract_fields(text: str) -> tuple[dict, str | None, float]:
    t = text or ""
    out: dict = {}
    if m := VEHICLE_RE.search(t.upper()):
        out["vehicle_no"] = {"value": "".join(m.groups()), "confidence": 0.85}
    if m := DATE_RE.search(t):
        d, mth, y = m.groups()
        y = ("20" + y) if len(y) == 2 else y
        out["date"] = {"value": f"{int(d):02d}/{int(mth):02d}/{y}", "confidence": 0.7}
    amounts = [_num(a) for a in AMOUNT_RE.findall(t)]
    if amounts:
        out["amount"] = {"value": max(amounts), "confidence": 0.6, "candidates": amounts[:5]}
    if m := INVOICE_RE.search(t):
        out["document_no"] = {"value": m.group(1), "confidence": 0.6}
    if m := WEIGHT_RE.search(t):
        out["weight"] = {"value": _num(m.group(1)), "unit": (m.group(2) or "kg").lower(), "confidence": 0.55}
    if m := LITRES_RE.search(t):
        out["litres"] = {"value": _num(m.group(1)), "confidence": 0.6}
    if m := QTY_RE.search(t):
        out["quantity"] = {"value": int(m.group(1)), "confidence": 0.55}
    if m := GSTIN_RE.search(t.upper()):
        out["supplier_gstin"] = {"value": m.group(1), "confidence": 0.8}
    first = next((ln.strip() for ln in t.splitlines() if len(ln.strip()) > 3), None)
    if first:
        out["supplier"] = {"value": first[:120], "confidence": 0.4}
    low = t.lower()
    scores = {k: sum(w in low for w in kws) for k, kws in CLASS_KEYWORDS.items()}
    best = max(scores, key=scores.get) if scores else None
    cls = best if best and scores[best] > 0 else None
    conf = round(sum(f.get("confidence", 0) for f in out.values()) / max(len(out), 1), 3) if out else 0.0
    return out, cls, conf


class TesseractProvider:
    name = "tesseract"

    def run(self, data: bytes, content_type: str) -> OcrResult:
        try:
            text = ""
            if content_type == "application/pdf":
                from pypdf import PdfReader
                reader = PdfReader(io.BytesIO(data))
                text = "\n".join((p.extract_text() or "") for p in reader.pages[:5])
            else:
                import pytesseract
                from PIL import Image
                img = Image.open(io.BytesIO(data))
                text = pytesseract.image_to_string(img, lang="eng", timeout=30)
            fields, cls, conf = extract_fields(text)
            return OcrResult(self.name, text, fields, cls, conf)
        except Exception as e:  # OCR failure is never fatal: the user enters data manually
            return OcrResult(self.name, "", {}, None, 0.0, error=str(e)[:300])


def get_provider():
    # Extension point: cloud OCR / LLM-vision providers plug in here per IntegrationConfig(kind="OCR").
    return TesseractProvider()
