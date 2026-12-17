from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
TWO = Decimal("0.01")


def money(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(TWO, rounding=ROUND_HALF_UP)


def inr(v, symbol=True) -> str:
    """Indian digit grouping: 12,34,567.00"""
    d = money(v)
    neg = d < 0
    s = f"{abs(d):.2f}"
    whole, frac = s.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    out = f"{'Rs. ' if symbol else ''}{whole}.{frac}"
    return f"-{out}" if neg else out


def dmy(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, datetime):
        return v.astimezone(IST).strftime("%d/%m/%Y")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    return str(v)


def today_ist() -> date:
    return datetime.now(IST).date()
