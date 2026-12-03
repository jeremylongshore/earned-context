MAX_ITEMS = 50


def add_item(order: dict, sku: str) -> dict:
    if len(order["items"]) >= MAX_ITEMS:
        raise ValueError("order full")
    return {**order, "items": [*order["items"], sku]}
