"""Preview, confirmation, placement, tracking, cancellation and the status simulator."""

import hashlib
import json
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..database import utcnow
from ..errors import DomainError
from ..models import (Cart, Confirmation, Order, OrderItem, OrderStatusHistory, User)
from .cart import evaluate, lock_cart

FLOW = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
CANCELLABLE = ("PLACED", "ACCEPTED")  # once cooking starts the food is committed
CANCELLED = "CANCELLED"


def _snapshot(user: User, cart: Cart, priced: dict) -> tuple[dict, str]:
    """Everything the user approves. Any difference later voids the approval."""
    p = user.profile
    data = {
        "cart_version": cart.version,
        "restaurant_id": cart.restaurant_id,
        "items": [[i["dish_id"], i["quantity"], i["unit_price"]] for i in priced["items"]],
        "delivery_fee": priced["delivery_fee"], "total": priced["total"],
        "deliver_to": [p.city, p.address, p.lat, p.lng],
        "diet": p.diet, "allergens": sorted(p.allergens),
    }
    return data, hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _new_confirmation(db: Session, user: User, cart: Cart, priced: dict,
                      step: int) -> Confirmation:
    # Only the newest approval request for a user can be used.
    db.execute(update(Confirmation)
               .where(Confirmation.user_id == user.id, Confirmation.status == "PENDING")
               .values(status="SUPERSEDED"))
    data, digest = _snapshot(user, cart, priced)
    confirmation = Confirmation(
        id="CONF_" + secrets.token_urlsafe(18), user_id=user.id, cart_id=cart.id,
        snapshot=data, snapshot_hash=digest, total=priced["total"], step=step,
        expires_at=utcnow() + timedelta(seconds=settings.confirmation_ttl_seconds))
    db.add(confirmation)
    return confirmation


def _require_orderable(priced: dict) -> None:
    if not priced["items"]:
        raise DomainError("EMPTY_CART", "Your cart is empty.")
    if priced["problems"]:
        first = priced["problems"][0]
        raise DomainError(first["code"], " ".join(p["message"] for p in priced["problems"]),
                          details=priced["problems"])


def preview_order(db: Session, user: User, max_total: int | None = None) -> dict:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    priced = evaluate(db, user, cart)
    _require_orderable(priced)
    if max_total is not None and priced["total"] > max_total:
        raise DomainError("OVER_REQUEST_BUDGET",
                          f"Total Rs {priced['total']} (including delivery) is above the "
                          f"limit of Rs {max_total}.")
    confirmation = _new_confirmation(db, user, cart, priced, step=1)
    db.commit()
    return {**priced, "confirmation_id": confirmation.id, "status": "PENDING",
            "expires_at": confirmation.expires_at, "delivery_city": user.profile.city,
            "delivery_address": user.profile.address,
            "requires_second_confirmation": priced["total"] > settings.second_confirmation_above}


def _reject_confirmation(db: Session, user_id: int, confirmation_id: str) -> DomainError:
    row = db.get(Confirmation, confirmation_id)
    # Another user's ID gets the same answer as a made-up one.
    if row is None or row.user_id != user_id:
        return DomainError("INVALID_CONFIRMATION", "Unknown confirmation ID. Preview the order "
                           "first.", 404)
    if row.status == "CONSUMED":
        return DomainError("CONFIRMATION_USED", "This confirmation was already used.")
    if row.status == "SUPERSEDED":
        return DomainError("CONFIRMATION_SUPERSEDED", "A newer preview replaced this one, or "
                           "the order changed. Preview again.")
    return DomainError("CONFIRMATION_EXPIRED", "This confirmation expired. Preview again.")


def place_order(db: Session, user: User, confirmation_id: str) -> dict:
    """The only code path that creates an order."""
    user_id = user.id
    db.rollback()  # start a fresh transaction
    try:
        # Atomic claim: of any number of concurrent calls, exactly one updates the row.
        claimed = db.execute(
            update(Confirmation)
            .where(Confirmation.id == confirmation_id, Confirmation.user_id == user_id,
                   Confirmation.status == "PENDING", Confirmation.expires_at > utcnow())
            .values(status="CONSUMED", consumed_at=utcnow())
        ).rowcount
        if claimed != 1:
            raise _reject_confirmation(db, user_id, confirmation_id)

        db.expire_all()  # revalidate against committed data, not cached objects
        confirmation = db.get(Confirmation, confirmation_id)
        user = db.get(User, user_id)
        cart = lock_cart(db, user_id)
        cart.version -= 1  # locking must not itself count as a change
        db.flush()
        priced = evaluate(db, user, cart)
        stale = (cart.id != confirmation.cart_id
                 or _snapshot(user, cart, priced)[1] != confirmation.snapshot_hash)
        if stale or priced["problems"]:
            db.rollback()
            # Burn the approval so it cannot come back to life if conditions revert.
            db.execute(update(Confirmation)
                       .where(Confirmation.id == confirmation_id,
                              Confirmation.status == "PENDING")
                       .values(status="SUPERSEDED"))
            db.commit()
            _require_orderable(evaluate(db, user, db.scalar(
                select(Cart).where(Cart.user_id == user_id))))
            raise DomainError("ORDER_CHANGED", "The cart, prices or delivery details changed "
                              "since the preview. Preview again.")

        if confirmation.total > settings.second_confirmation_above and confirmation.step == 1:
            second = _new_confirmation(db, user, cart, priced, step=2)
            db.commit()
            return {"result": "SECOND_CONFIRMATION_REQUIRED", "total": second.total,
                    "confirmation_id": second.id, "expires_at": second.expires_at,
                    "message": f"NOT placed. The total Rs {second.total} is above Rs "
                               f"{settings.second_confirmation_above}. Ask the user to "
                               "approve this amount again, then call place_order with the "
                               "new confirmation_id."}

        now = utcnow()
        order = Order(
            id="ORD_" + secrets.token_hex(8), user_id=user_id,
            restaurant_id=cart.restaurant_id, confirmation_id=confirmation_id, status=FLOW[0],
            subtotal=priced["subtotal"], delivery_fee=priced["delivery_fee"],
            total=priced["total"], city=user.profile.city,
            delivery_address=user.profile.address, eta_minutes=priced["eta_minutes"],
            estimated_delivery_at=now + timedelta(minutes=priced["eta_minutes"]),
            created_at=now,
            items=[OrderItem(dish_id=i["dish_id"], dish_name=i["name"], quantity=i["quantity"],
                             unit_price=i["unit_price"], subtotal=i["subtotal"])
                   for i in priced["items"]],
            history=[OrderStatusHistory(status=FLOW[0], at=now)])
        db.add(order)
        cart.items.clear()
        cart.restaurant_id = None
        cart.version += 1
        db.commit()
        return {"result": "PLACED", "total": order.total, "message": "Order placed.",
                "order": order_view(order)}
    except Exception:
        db.rollback()
        raise


def order_view(order: Order) -> dict:
    return {
        "order_id": order.id, "status": order.status,
        "restaurant_id": order.restaurant_id, "restaurant_name": order.restaurant.name,
        "items": [{"dish_id": i.dish_id, "name": i.dish_name, "quantity": i.quantity,
                   "unit_price": i.unit_price, "subtotal": i.subtotal} for i in order.items],
        "subtotal": order.subtotal, "delivery_fee": order.delivery_fee, "total": order.total,
        "delivery_city": order.city, "delivery_address": order.delivery_address,
        "estimated_delivery_at": order.estimated_delivery_at, "created_at": order.created_at,
        "can_cancel": order.status in CANCELLABLE,
        "history": [{"status": h.status, "at": h.at} for h in order.history],
    }


def _transition(db: Session, order_id: str, old: str, new: str, at: datetime) -> bool:
    """Compare-and-set, so the simulator and a cancellation cannot overwrite each other."""
    changed = db.execute(update(Order).where(Order.id == order_id, Order.status == old)
                         .values(status=new)).rowcount == 1
    if changed:
        db.add(OrderStatusHistory(order_id=order_id, status=new, at=at))
    return changed


def advance(db: Session, order: Order, now: datetime | None = None) -> None:
    """Move an order forward one status per elapsed step, never skipping a status."""
    now = now or utcnow()
    moved = False
    while order.status in FLOW[:-1]:
        index = FLOW.index(order.status)
        due = order.created_at + timedelta(seconds=settings.order_step_seconds * (index + 1))
        if now < due or not _transition(db, order.id, order.status, FLOW[index + 1], due):
            break
        moved = True
        db.refresh(order)
    if moved:
        db.commit()
        db.refresh(order)


def advance_all(db: Session, now: datetime | None = None) -> None:
    for order in db.scalars(select(Order).where(Order.status.in_(FLOW[:-1]))).all():
        advance(db, order, now)


def _owned_order(db: Session, user: User, order_id: str) -> Order:
    order = db.get(Order, order_id.strip())
    if order is None or order.user_id != user.id:
        raise DomainError("ORDER_NOT_FOUND", "No such order.", 404)
    return order


def track_order(db: Session, user: User, order_id: str) -> dict:
    order = _owned_order(db, user, order_id)
    advance(db, order)
    return order_view(order)


def list_orders(db: Session, user: User) -> list[dict]:
    orders = db.scalars(select(Order).where(Order.user_id == user.id)
                        .order_by(Order.created_at.desc())).all()
    for order in orders:
        advance(db, order)
    return [order_view(o) for o in orders]


def cancel_order(db: Session, user: User, order_id: str) -> dict:
    order = _owned_order(db, user, order_id)
    advance(db, order)
    if order.status == CANCELLED:
        raise DomainError("ALREADY_CANCELLED", "This order is already cancelled.")
    if order.status not in CANCELLABLE or not _transition(
            db, order.id, order.status, CANCELLED, utcnow()):
        db.rollback()
        db.refresh(order)
        raise DomainError("CANCEL_NOT_ALLOWED",
                          f"An order that is {order.status} cannot be cancelled.")
    db.commit()
    db.refresh(order)
    return order_view(order)
