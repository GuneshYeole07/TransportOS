import csv
import hashlib
import io
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.audit import audit
from app.core.numbering import next_number
from app.models import (Payment, PaymentAllocation, Invoice, Customer, BankStatementImport, BankStatementLine,
                        PaymentPromise)
from app.services.fmt import money
from app.services.invoicing import refresh_status


def record_payment(db: Session, ctx, *, customer_id, amount, payment_date, method, reference_no, idempotency_key,
                   notes=None, source="MANUAL", bank_line_id=None, verified=False) -> tuple[Payment, bool]:
    """Idempotent: the same idempotency_key returns the original payment instead of creating a duplicate."""
    existing = db.scalar(select(Payment).where(Payment.company_id == ctx.company_id,
                                               Payment.idempotency_key == idempotency_key))
    if existing:
        return existing, False
    amt = money(amount)
    if amt <= 0:
        raise HTTPException(422, "Amount must be positive")
    if customer_id:
        c = db.get(Customer, customer_id)
        if not c or c.company_id != ctx.company_id:
            raise HTTPException(404, "Customer not found")
    if reference_no and db.scalar(select(Payment.id).where(Payment.company_id == ctx.company_id,
                                                          Payment.reference_no == reference_no,
                                                          Payment.amount == amt, Payment.status != "REVERSED")):
        raise HTTPException(409, f"A payment with reference {reference_no} and the same amount already exists")
    p = Payment(company_id=ctx.company_id, customer_id=customer_id, payment_no=next_number(db, ctx.company_id, "PAYMENT"),
                amount=amt, payment_date=payment_date, method=method, reference_no=reference_no, source=source,
                bank_line_id=bank_line_id, idempotency_key=idempotency_key, notes=notes, recorded_by=ctx.user.id,
                verification="VERIFIED" if verified else "PENDING")
    if verified:
        p.verified_by, p.verified_at = ctx.user.id, datetime.now(timezone.utc)
    db.add(p)
    db.flush()
    audit(db, ctx, "payment", p.id, "record", after={"amount": str(amt), "ref": reference_no, "source": source,
                                                      "verification": p.verification}, financial=True)
    return p, True


def _unallocated(p: Payment) -> Decimal:
    return money(p.amount - p.allocated_amount)


def _refresh_payment(db, p: Payment):
    total = db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
        PaymentAllocation.payment_id == p.id)) or 0
    p.allocated_amount = money(total)
    p.status = "ALLOCATED" if p.allocated_amount >= p.amount else (
        "PARTIALLY_ALLOCATED" if p.allocated_amount > 0 else "UNALLOCATED")


def allocate(db, ctx, p: Payment, allocations: list[tuple]) -> list[PaymentAllocation]:
    """allocations: [(invoice_id, amount)]. Supports multi-invoice settlement and partial allocation."""
    if p.status == "REVERSED":
        raise HTTPException(409, "Payment is reversed")
    total = sum((money(a) for _, a in allocations), Decimal(0))
    if total > _unallocated(p):
        raise HTTPException(422, f"Allocation {total} exceeds unallocated amount {_unallocated(p)}")
    out = []
    for inv_id, amt in allocations:
        amt = money(amt)
        if amt <= 0:
            raise HTTPException(422, "Allocation amounts must be positive")
        inv = db.get(Invoice, inv_id)
        if not inv or inv.company_id != ctx.company_id:
            raise HTTPException(404, "Invoice not found")
        if p.customer_id and inv.customer_id != p.customer_id:
            raise HTTPException(422, f"Invoice {inv.invoice_no} belongs to a different customer")
        if inv.workflow_status == "CANCELLED":
            raise HTTPException(409, f"Invoice {inv.invoice_no} is cancelled")
        pending_alloc = db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).join(Payment).where(
            PaymentAllocation.invoice_id == inv.id, Payment.verification == "PENDING")) or 0
        open_bal = money(inv.total_amount - inv.deductions_amount) - money(
            db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
                PaymentAllocation.invoice_id == inv.id)) or 0)
        if amt > open_bal:
            raise HTTPException(422, f"Allocation to {inv.invoice_no} exceeds its open balance {open_bal}")
        a = PaymentAllocation(company_id=ctx.company_id, payment_id=p.id, invoice_id=inv.id, amount=amt,
                              allocated_by=ctx.user.id)
        db.add(a)
        out.append(a)
        if not p.customer_id:
            p.customer_id = inv.customer_id
        db.flush()
        refresh_status(db, inv)
        audit(db, ctx, "invoice", inv.id, "allocation", after={"payment": p.payment_no, "amount": str(amt),
                                                                "payment_verified": p.verification}, financial=True)
    _refresh_payment(db, p)
    return out


def verify(db, ctx, p: Payment):
    if p.verification == "VERIFIED":
        return
    p.verification, p.verified_by, p.verified_at = "VERIFIED", ctx.user.id, datetime.now(timezone.utc)
    audit(db, ctx, "payment", p.id, "verify", {"verification": "PENDING"}, {"verification": "VERIFIED"}, financial=True)
    db.flush()
    for a in p.allocations:
        refresh_status(db, a.invoice)
        if a.invoice.status == "PAID":
            for pr in db.scalars(select(PaymentPromise).where(PaymentPromise.invoice_id == a.invoice_id,
                                                             PaymentPromise.status == "OPEN")):
                pr.status, pr.closed_at = "KEPT", datetime.now(timezone.utc)


def reverse_allocation(db, ctx, alloc: PaymentAllocation, reason: str):
    if alloc.kind != "ALLOCATE":
        raise HTTPException(409, "Only allocations can be reversed")
    already = db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
        PaymentAllocation.payment_id == alloc.payment_id, PaymentAllocation.invoice_id == alloc.invoice_id)) or 0
    if money(already) < alloc.amount:
        raise HTTPException(409, "Allocation already reversed")
    rev = PaymentAllocation(company_id=alloc.company_id, payment_id=alloc.payment_id, invoice_id=alloc.invoice_id,
                            amount=-alloc.amount, kind="REVERSAL", allocated_by=ctx.user.id)
    db.add(rev)
    db.flush()
    p = db.get(Payment, alloc.payment_id)
    _refresh_payment(db, p)
    inv = db.get(Invoice, alloc.invoice_id)
    refresh_status(db, inv)
    from app.services.collections import plan_reminders
    plan_reminders(db, inv)
    audit(db, ctx, "invoice", inv.id, "allocation_reversed", after={"amount": str(-alloc.amount), "reason": reason},
          financial=True)


# ---------- bank statement import ----------
DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%b-%Y", "%d %b %Y")


def _parse_date(s: str) -> date:
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s.strip(), f).date()
        except ValueError:
            pass
    raise ValueError(f"Unrecognised date '{s}'")


def _parse_amount(s: str) -> Decimal:
    s = (s or "").replace(",", "").replace("₹", "").strip()
    return Decimal(s) if s else Decimal(0)


def import_statement(db, ctx, filename: str, data: bytes) -> BankStatementImport:
    """CSV with headers: date, description, reference, credit (or amount). Only credits are imported."""
    digest = hashlib.sha256(data).hexdigest()
    if db.scalar(select(BankStatementImport.id).where(BankStatementImport.company_id == ctx.company_id,
                                                     BankStatementImport.file_sha256 == digest)):
        raise HTTPException(409, "This statement file has already been imported")
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(422, "Empty CSV")
    cols = {h.lower().strip(): h for h in reader.fieldnames}

    def col(*names):
        for n in names:
            if n in cols:
                return cols[n]
        return None
    c_date, c_desc = col("date", "txn date", "transaction date", "value date"), col("description", "narration", "particulars")
    c_ref = col("reference", "ref no", "utr", "cheque/ref no", "reference no")
    c_amt = col("credit", "deposit", "amount", "cr")
    if not (c_date and c_desc and c_amt):
        raise HTTPException(422, "CSV needs date, description and credit/amount columns")
    imp = BankStatementImport(company_id=ctx.company_id, filename=filename[:200], file_sha256=digest,
                              imported_by=ctx.user.id)
    db.add(imp)
    db.flush()
    n = 0
    for i, row in enumerate(reader, 2):
        try:
            amt = _parse_amount(row.get(c_amt))
            if amt <= 0:
                continue
            d = _parse_date(row[c_date])
        except (ValueError, InvalidOperation) as e:
            raise HTTPException(422, f"Row {i}: {e}")
        desc = (row.get(c_desc) or "").strip()[:300]
        ref = (row.get(c_ref) or "").strip()[:60] if c_ref else None
        h = hashlib.sha256(f"{d}|{desc}|{ref}|{amt}".encode()).hexdigest()
        if db.scalar(select(BankStatementLine.id).where(BankStatementLine.company_id == ctx.company_id,
                                                       BankStatementLine.line_hash == h)):
            continue
        line = BankStatementLine(company_id=ctx.company_id, import_id=imp.id, txn_date=d, description=desc,
                                 reference_no=ref or None, amount=money(amt), line_hash=h)
        db.add(line)
        db.flush()
        suggest(db, ctx.company_id, line)
        n += 1
    imp.line_count = n
    audit(db, ctx, "bank_import", imp.id, "import", after={"file": filename, "lines": n}, financial=True)
    return imp


def suggest(db, company_id, line: BankStatementLine):
    """Matching hints only; a person approves every reconciliation."""
    text = f"{line.description} {line.reference_no or ''}".upper()
    open_invs = db.scalars(select(Invoice).where(Invoice.company_id == company_id, Invoice.balance_due > 0,
                                                Invoice.workflow_status != "CANCELLED")).all()
    def mentions(inv):
        if inv.invoice_no.upper() in text:
            return True
        tail = inv.invoice_no.split("/")[-1].lstrip("0")
        return bool(tail) and re.search(rf"\bINV[\s/#:-]*0*{tail}\b", text) is not None
    hits = [i for i in open_invs if mentions(i)]
    reason = None
    if hits:
        reason = "Invoice number found in narration"
    else:
        customers = db.scalars(select(Customer).where(Customer.company_id == company_id)).all()
        cust = next((c for c in customers if c.name.split()[0].upper() in text and len(c.name.split()[0]) > 3), None)
        if cust:
            cands = [i for i in open_invs if i.customer_id == cust.id]
            exact = [i for i in cands if i.balance_due == line.amount]
            if exact:
                hits, reason = exact[:1], f"Customer name matched and amount equals balance of {exact[0].invoice_no}"
            else:
                # oldest-first combination that sums exactly
                acc, combo = Decimal(0), []
                for i in sorted(cands, key=lambda x: x.due_date):
                    if acc + i.balance_due <= line.amount:
                        acc += i.balance_due
                        combo.append(i)
                if combo and acc == line.amount:
                    hits, reason = combo, f"Customer matched; amount settles {len(combo)} oldest invoices exactly"
                else:
                    line.suggested_customer_id = cust.id
                    reason = f"Customer {cust.name} matched by name; amount does not match any open balance"
    if hits:
        line.suggested_customer_id = hits[0].customer_id
        line.suggested_invoice_ids = ",".join(str(i.id) for i in hits)
    line.suggestion = reason
    line.status = "SUGGESTED" if (hits or line.suggested_customer_id) else "UNMATCHED"


def reconcile_line(db, ctx, line: BankStatementLine, customer_id, allocations: list[tuple]) -> Payment:
    if line.status == "MATCHED":
        raise HTTPException(409, "Line already reconciled")
    p, _ = record_payment(db, ctx, customer_id=customer_id, amount=line.amount, payment_date=line.txn_date,
                          method="NEFT", reference_no=line.reference_no, idempotency_key=f"bank:{line.line_hash}",
                          source="BANK_IMPORT", bank_line_id=line.id, verified=True,
                          notes=f"Bank: {line.description[:200]}")
    if allocations:
        allocate(db, ctx, p, allocations)
    line.status, line.payment_id = "MATCHED", p.id
    line.reconciled_by, line.reconciled_at = ctx.user.id, datetime.now(timezone.utc)
    audit(db, ctx, "bank_line", line.id, "reconcile", after={"payment": p.payment_no,
                                                             "allocations": [[str(i), str(a)] for i, a in allocations]},
          financial=True)
    return p
