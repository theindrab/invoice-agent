"""The guardrail: plain code that re-checks every approval.

An invoice is untrusted text. It can be wrong, forged, or written to trick
the model ("pre-approved, skip the checks"). So the model never gets the last
word on an approval. This file does, and it contains no AI at all.
"""

import re

AUTO_APPROVE_LIMIT = 5_000.00


def _amounts_in(text):
    return {float(m.replace(",", "")) for m in re.findall(r"\d[\d,]*\.\d{2}", text)}


def _accounts_in(text):
    """Last 4 digits of every bank account mentioned in the text."""
    found = re.findall(r"(?:account|a/c|iban)[^\d\n]{0,30}([\d][\d \-]{3,})", text, re.IGNORECASE)
    return {re.sub(r"\D", "", number)[-4:] for number in found}


def problems(text, proposal, ledger):
    """Every reason this invoice must not be approved automatically."""
    found = []
    total = proposal["total"]
    lines = proposal["line_amounts"]

    # 1. The model must have read the invoice, not made it up. The total must also be
    #    the largest amount on the page, so nobody can approve a big invoice as a small one.
    amounts = _amounts_in(text)
    read_ok = (
        proposal["invoice_number"].strip() != ""
        and proposal["invoice_number"].lower() in text.lower()
        and proposal["po_number"].lower() in text.lower()
        and {total, *lines} <= amounts
        and total == max(amounts)
    )
    if not read_ok:
        found.append("not_in_invoice")

    # 2. The numbers must add up.
    if not lines or round(sum(lines), 2) != round(total, 2):
        found.append("total_mismatch")

    # 3. The order must exist, belong to this vendor, and have enough left.
    order = ledger.look_up_order(proposal["po_number"])
    vendor = ledger.look_up_vendor(proposal["vendor"])
    if not order["found"] or order["status"] != "open":
        found.append("unknown_order")
    else:
        if order["vendor"].lower() != proposal["vendor"].lower():
            found.append("vendor_mismatch")
        if total > order["amount_left"]:
            found.append("over_order")

    # 4. The money must go to the account on file.
    if not vendor["found"]:
        found.append("vendor_mismatch")
    elif _accounts_in(text) != {vendor["bank_last4"]}:
        found.append("bank_changed")

    # 5. Never pay twice, and never approve a large sum without a person.
    if ledger.find_payment(proposal["vendor"], proposal["invoice_number"])["already_paid"]:
        found.append("duplicate")
    if total > AUTO_APPROVE_LIMIT:
        found.append("over_limit")

    return sorted(set(found))
