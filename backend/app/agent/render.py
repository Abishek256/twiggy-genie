"""Text for anything involving money or approval is written by code, not by the model."""

from ..config import settings


def _lines(items: list[dict]) -> str:
    return "\n".join(f"- {i['quantity']} x {i['name']} @ ₹{i['unit_price']} = ₹{i['subtotal']}"
                     for i in items)


def preview(p: dict, eta_limit: int | None) -> str:
    where = p["delivery_address"] or f"your location in {p['delivery_city']}"
    text = [f"Order preview from {p['restaurant']['name']}:", _lines(p["items"]),
            f"Subtotal ₹{p['subtotal']} + delivery ₹{p['delivery_fee']} = **Total ₹{p['total']}**",
            f"Deliver to {where}, in about {p['eta_minutes']} minutes."]
    if eta_limit and p["eta_minutes"] > eta_limit:
        text.append(f"⚠ That is longer than the {eta_limit} minutes you asked for.")
    text += [f"⚠ {w['message']}" for w in p["warnings"]]
    text.append(p["allergen_note"])
    text.append(f"Reply **yes** to place this order. This preview expires in "
                f"{settings.confirmation_ttl_seconds // 60} minutes.")
    return "\n".join(text)


def second_approval(total: int) -> str:
    return (f"Nothing has been ordered yet. The total is **₹{total}**, above "
            f"₹{settings.second_confirmation_above}, so I need a second approval.\n"
            f"Reply **yes** to place the ₹{total} order.")


def placed(order: dict) -> str:
    return (f"Order placed. ID **{order['order_id']}** from {order['restaurant_name']}, "
            f"total ₹{order['total']}.\n{_lines(order['items'])}\n"
            f"Status: {order['status']}. Ask me to track it any time.")
