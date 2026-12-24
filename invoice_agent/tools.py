"""What the model is allowed to do. Four lookups, and one way to finish.

There is no "pay" tool on purpose: the agent can only propose a decision.
"""

from .ledger import add_up

REASONS = [
    "total_mismatch",   # the lines do not add up to the total
    "over_order",       # more than what is left on the purchase order
    "unknown_order",    # no such purchase order, or it is closed
    "vendor_mismatch",  # the order belongs to someone else, or the vendor is unknown
    "duplicate",        # this invoice was already paid
    "bank_changed",     # the bank account is not the one on file
    "over_limit",       # above the amount that may be approved without a person
]

_text = {"type": "string"}
_amounts = {"type": "array", "items": {"type": "number"}}


def _tool(name, description, /, **properties):  # "/" lets a tool have its own "name" property
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


SCHEMAS = [
    _tool("look_up_order", "Find a purchase order: who it is for, its amount, and how much is left.", po_number=_text),
    _tool("look_up_vendor", "Find a vendor's record, including the last 4 digits of the bank account on file.", name=_text),
    _tool("find_payment", "Check whether this vendor's invoice number was already paid.", vendor=_text, invoice_number=_text),
    _tool("add_up", "Add up amounts exactly. Use it instead of doing arithmetic yourself.", amounts=_amounts),
    _tool(
        "submit_decision",
        "Finish the review. Approve only if every check passed; otherwise hold and list every reason.",
        decision={"type": "string", "enum": ["approve", "hold"]},
        reasons={"type": "array", "items": {"type": "string", "enum": REASONS}},
        vendor=_text,
        invoice_number=_text,
        po_number=_text,
        line_amounts=_amounts,
        total={"type": "number"},
        summary={"type": "string", "description": "One sentence a busy finance person can act on."},
    ),
]


def run_tool(ledger, name, args):
    """Run one lookup. Raises ValueError for anything the agent may not call."""
    lookups = {
        "look_up_order": ledger.look_up_order,
        "look_up_vendor": ledger.look_up_vendor,
        "find_payment": ledger.find_payment,
        "add_up": add_up,
    }
    if name not in lookups:
        raise ValueError(f"unknown tool: {name}")
    try:
        return lookups[name](**args)
    except TypeError as error:  # wrong or missing arguments
        raise ValueError(f"bad arguments for {name}: {error}") from error
