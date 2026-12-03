#!/usr/bin/env bash
set -euo pipefail
work=$1
scripts=$2
mkdir -p "$work/repo/src" "$work/repo/tests" "$work/repo/docs/domain" "$work/out"
cd "$work/repo"
git init -q -b main
git config user.name fixture
git config user.email fixture@example.invalid
printf 'Keep changes focused.\n' > CLAUDE.md
printf 'Refunds preserve the original order; negative quantities are invalid.\n' > docs/domain/refunds.md
printf 'Order helpers live in src/orders.py.\n' > docs/architecture.md
printf 'def identity(value):\n    return value\n' > src/orders.py
git add . && git commit -qm 'Initialize order module'
printf 'CURRENCY = "USD"\n' > src/config.py
git add . && git commit -qm 'Set default currency'
cat >> src/orders.py <<'PY'


def refund_credit(order, quantity):
    if not isinstance(quantity, int):
        raise TypeError("quantity must be an integer")
    if quantity < 0:
        raise ValueError("negative quantity")
    if quantity > order["quantity"]:
        raise ValueError("excess quantity")
    result = dict(order)
    result["refunded"] = quantity
    result["credit"] = order["unit_price"] * quantity
    return result
PY
cat > tests/test_orders.py <<'PY'
import unittest
from src.orders import refund_credit


class RefundTest(unittest.TestCase):
    def test_refund(self):
        order = {"quantity": 3, "unit_price": 4}
        self.assertEqual(refund_credit(order, 2)["credit"], 8)
        self.assertNotIn("refunded", order)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            refund_credit({"quantity": 3, "unit_price": 4}, -1)
PY
git add . && git commit -qm 'Validate refund quantities and return independent credit records'
printf 'VERSION = "0.1.0"\n' > src/version.py
git add . && git commit -qm 'Record development version'
printf '\n# Order helpers\n' >> src/config.py
git add . && git commit -qm 'Clarify configuration module'
python "$scripts/inventory.py" "$work/repo" --out "$work/inventory.json" >/dev/null
