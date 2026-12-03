# Agent guide

- Orders hold at most `MAX_ITEMS` (50) items.
- Never mutate an order dict in place; return a new one.
- Never use `print(` in `src/`.
- Refund logic replays historical orders, so changing the item format breaks refunds — ask before touching it.
