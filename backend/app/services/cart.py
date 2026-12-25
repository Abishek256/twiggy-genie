"""Cart operations and the validation shared by view, preview and placement."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import DomainError
from ..models import Cart, CartItem, Dish, User
from ..schemas import CartItemRequest
from .catalog import restaurant_view
from .delivery import eta_minutes, orderable, user_location
from .safety import dish_violations


def get_cart(db: Session, user_id: int) -> Cart | None:
    return db.scalar(select(Cart).where(Cart.user_id == user_id))


def lock_cart(db: Session, user_id: int) -> Cart:
    """Create the cart if needed and take a write lock, serialising a user's changes."""
    stmt = update(Cart).where(Cart.user_id == user_id).values(version=Cart.version + 1)
    if db.execute(stmt).rowcount == 0:
        db.add(Cart(user_id=user_id, version=1))
        db.flush()
    return db.scalar(select(Cart).where(Cart.user_id == user_id)
                     .execution_options(populate_existing=True))


def evaluate(db: Session, user: User, cart: Cart | None) -> dict:
    """Price the cart from current data and list everything that blocks or warns."""
    profile = user.profile
    problems: list[dict] = []
    warnings: list[dict] = []
    lines: list[dict] = []
    if cart is None or not cart.items:
        return {"restaurant": None, "items": [], "subtotal": 0, "delivery_fee": 0, "total": 0,
                "eta_minutes": None, "problems": problems, "warnings": warnings}

    restaurant = cart.items[0].dish.restaurant
    for item in cart.items:
        dish = item.dish
        lines.append({"dish_id": dish.id, "name": dish.name, "quantity": item.quantity,
                      "unit_price": dish.price, "subtotal": dish.price * item.quantity})
        problems += [{"code": c, "message": m, "dish_id": dish.id}
                     for c, m in dish_violations(dish, profile)]
        if dish.price != item.unit_price:
            warnings.append({"code": "PRICE_CHANGED", "dish_id": dish.id,
                             "message": f"{dish.name} changed from Rs {item.unit_price} "
                                        f"to Rs {dish.price}."})

    if not orderable(restaurant):
        problems.append({"code": "RESTAURANT_CLOSED",
                         "message": f"{restaurant.name} is closed and cannot take orders."})
    eta = None
    if restaurant.city != profile.city:
        problems.append({"code": "OUT_OF_DELIVERY_AREA",
                         "message": f"{restaurant.name} is in {restaurant.city} and cannot "
                                    f"deliver to {profile.city}."})
    else:
        eta = eta_minutes(user_location(db, profile), restaurant,
                          max(i.dish.prep_minutes for i in cart.items))

    subtotal = sum(line["subtotal"] for line in lines)
    total = subtotal + settings.delivery_fee
    if profile.default_budget is not None and total > profile.default_budget:
        warnings.append({"code": "OVER_DEFAULT_BUDGET",
                         "message": f"Total Rs {total} is above your usual budget of "
                                    f"Rs {profile.default_budget}."})
    if total > settings.second_confirmation_above:
        warnings.append({"code": "LARGE_ORDER",
                         "message": f"Total Rs {total} is above Rs "
                                    f"{settings.second_confirmation_above} and needs a "
                                    "second confirmation."})
    return {"restaurant": restaurant_view(restaurant, eta), "items": lines, "subtotal": subtotal,
            "delivery_fee": settings.delivery_fee, "total": total, "eta_minutes": eta,
            "problems": problems, "warnings": warnings}


def view_cart(db: Session, user: User) -> dict:
    return evaluate(db, user, get_cart(db, user.id))


def update_item(db: Session, user: User, req: CartItemRequest) -> dict:
    """Add to, set or remove a line. Unsafe or closed items are refused outright."""
    dish_id = req.dish_id.strip().upper()
    if req.mode == "add" and req.quantity < 1:
        raise DomainError("INVALID_QUANTITY", "Quantity must be at least 1.", 422)
    try:
        cart = lock_cart(db, user.id)
        existing = next((i for i in cart.items if i.dish_id == dish_id), None)
        quantity = req.quantity + (existing.quantity if existing and req.mode == "add" else 0)

        if quantity == 0:
            if existing is None:
                raise DomainError("NOT_IN_CART", f"{dish_id} is not in your cart.", 404)
            cart.items.remove(existing)
        else:
            dish = db.get(Dish, dish_id)
            if dish is None:
                raise DomainError("DISH_NOT_FOUND", f"No dish {req.dish_id}.", 404)
            if violations := dish_violations(dish, user.profile):
                raise DomainError(violations[0][0], " ".join(m for _, m in violations))
            if not orderable(dish.restaurant):
                raise DomainError("RESTAURANT_CLOSED",
                                  f"{dish.restaurant.name} is closed and cannot take orders.")
            if quantity > settings.max_quantity_per_item:
                raise DomainError("INVALID_QUANTITY", "Maximum quantity per item is "
                                  f"{settings.max_quantity_per_item}.", 422)
            others = [i for i in cart.items if i.dish.restaurant_id != dish.restaurant_id]
            if others and not req.replace_cart:
                raise DomainError(
                    "DIFFERENT_RESTAURANT",
                    f"Your cart holds items from {others[0].dish.restaurant.name}. A cart can "
                    "only use one restaurant. Set replace_cart to true to start a new one.")
            for item in others:
                cart.items.remove(item)
            if existing:
                existing.quantity, existing.unit_price = quantity, dish.price
            else:
                cart.items.append(CartItem(dish=dish, dish_id=dish.id, quantity=quantity,
                                           unit_price=dish.price))
        cart.restaurant_id = cart.items[0].dish.restaurant_id if cart.items else None
        result = evaluate(db, user, cart)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def clear_cart(db: Session, user: User) -> dict:
    cart = lock_cart(db, user.id)
    cart.items.clear()
    cart.restaurant_id = None
    db.commit()
    return evaluate(db, user, cart)
