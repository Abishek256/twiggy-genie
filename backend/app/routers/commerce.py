"""REST adapters over the services. No business rules here."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import current_user
from ..models import User
from ..schemas import (CartItemRequest, CartResponse, MenuResponse, OrderOut,
                       PlaceOrderRequest, PlaceOrderResponse, PreviewRequest, PreviewResponse,
                       SearchRequest, SearchResponse)
from ..services import cart, catalog, orders

router = APIRouter(prefix="/api")
CurrentUser = Annotated[User, Depends(current_user)]
Db = Annotated[Session, Depends(get_db)]


@router.get("/restaurants", response_model=SearchResponse)
def search(q: Annotated[SearchRequest, Query()], user: CurrentUser, db: Db):
    return catalog.search_restaurants(db, user, q)


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
def menu(restaurant_id: str, user: CurrentUser, db: Db):
    return catalog.get_menu(db, user, restaurant_id)


@router.get("/cart", response_model=CartResponse)
def view_cart(user: CurrentUser, db: Db):
    return cart.view_cart(db, user)


@router.post("/cart/items", response_model=CartResponse)
def update_item(req: CartItemRequest, user: CurrentUser, db: Db):
    return cart.update_item(db, user, req)


@router.delete("/cart", response_model=CartResponse)
def clear_cart(user: CurrentUser, db: Db):
    return cart.clear_cart(db, user)


@router.post("/orders/preview", response_model=PreviewResponse)
def preview(user: CurrentUser, db: Db, req: PreviewRequest | None = None):
    return orders.preview_order(db, user, req.max_total if req else None)


@router.post("/orders", response_model=PlaceOrderResponse)
def place(req: PlaceOrderRequest, user: CurrentUser, db: Db):
    return orders.place_order(db, user, req.confirmation_id)


@router.get("/orders", response_model=list[OrderOut])
def list_orders(user: CurrentUser, db: Db):
    return orders.list_orders(db, user)


@router.get("/orders/{order_id}", response_model=OrderOut)
def track(order_id: str, user: CurrentUser, db: Db):
    return orders.track_order(db, user, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel(order_id: str, user: CurrentUser, db: Db):
    return orders.cancel_order(db, user, order_id)
