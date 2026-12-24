"""The company's records, and the lookups the agent may run on them.

In a real company this would be the accounting system. Here it is a small
JSON file of made-up vendors, purchase orders and past payments.
"""

import json
from pathlib import Path

DEFAULT = Path(__file__).resolve().parent.parent / "data" / "ledger.json"


def _same(a, b):
    return a.strip().lower() == b.strip().lower()


class Ledger:
    def __init__(self, path=DEFAULT):
        records = json.loads(Path(path).read_text(encoding="utf-8"))
        self.vendors = records["vendors"]
        self.orders = records["purchase_orders"]
        self.paid = records["paid_invoices"]

    def look_up_order(self, po_number):
        for order in self.orders:
            if _same(order["po_number"], po_number):
                left = round(order["amount"] - order["billed_so_far"], 2)
                return {"found": True, **order, "amount_left": left}
        return {"found": False}

    def look_up_vendor(self, name):
        for vendor in self.vendors:
            if _same(vendor["name"], name):
                return {"found": True, **vendor}
        return {"found": False}

    def find_payment(self, vendor, invoice_number):
        for payment in self.paid:
            if _same(payment["vendor"], vendor) and _same(payment["invoice_number"], invoice_number):
                return {"already_paid": True, "paid_on": payment["paid_on"]}
        return {"already_paid": False}


def add_up(amounts):
    """Models are unreliable at arithmetic, so adding up is a tool too."""
    return {"sum": round(sum(amounts), 2)}
