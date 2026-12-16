"""
Async query / mutation functions for the Telegram Digital Store Bot (MongoDB).

Order statuses
--------------
DRAFT      payment page opened, user has not tapped "I Have Paid" yet
AWAIT_UTR  waiting for the user's UTR / transaction ID
AWAIT_SS   waiting for the payment screenshot
PENDING    waiting for the OWNER's manual approval
APPROVED   payment accepted (key not delivered yet - e.g. out of stock)
DELIVERED  payment accepted and key delivered
REJECTED   rejected by the owner
CANCELLED  cancelled by the user / replaced by a newer order
"""

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from database import get_db, next_id
from ids import gen_order_code, gen_product_code
import config
import plans as plans_mod

_NO_OID = {"_id": 0}

OPEN_STATUSES = ("DRAFT", "AWAIT_UTR", "AWAIT_SS")
HIDDEN_FROM_USER = ("DRAFT", "CANCELLED")


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _key_doc(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Add a `value` alias for `key_value`."""
    if doc is None:
        return None
    doc["value"] = doc.get("key_value")
    return doc


async def _with_product_names(orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Attach `product_name` to orders that do not carry a name snapshot."""
    missing = [o for o in orders if not o.get("product_name")]
    if not missing:
        return orders
    db = await get_db()
    ids = list({o["product_id"] for o in missing if o.get("product_id") is not None})
    names: Dict[int, str] = {}
    if ids:
        async for p in db.products.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1}):
            names[p["id"]] = p["name"]
    for o in missing:
        o["product_name"] = names.get(o.get("product_id"), "Unknown")
    return orders


# ---------------------------------------------------------------------------
# Settings (UPI id, QR image, ...) — changeable at runtime, no restart needed
# ---------------------------------------------------------------------------

async def get_setting(key: str, default: Any = None) -> Any:
    db = await get_db()
    doc = await db.settings.find_one({"_id": key})
    if doc and "value" in doc:
        return doc["value"]
    return default


async def set_setting(key: str, value: Any) -> None:
    db = await get_db()
    await db.settings.update_one({"_id": key}, {"$set": {"value": value}}, upsert=True)


async def get_upi_id() -> str:
    return await get_setting("upi_id", config.UPI_ID)


async def save_qr(data: bytes, mime: str, source: str) -> None:
    db = await get_db()
    await db.settings.update_one(
        {"_id": "qr_image"},
        {"$set": {"data": data, "mime": mime, "source": source, "updated_at": _now()}},
        upsert=True,
    )


async def get_qr() -> Optional[Dict[str, Any]]:
    db = await get_db()
    doc = await db.settings.find_one({"_id": "qr_image"})
    if not doc or not doc.get("data"):
        return None
    return {"data": bytes(doc["data"]), "mime": doc.get("mime"),
            "source": doc.get("source"), "updated_at": doc.get("updated_at")}


async def delete_qr() -> None:
    db = await get_db()
    await db.settings.delete_one({"_id": "qr_image"})


# ---------------------------------------------------------------------------
# Plans (Single / Double / Triple / 5 / All) and the user's product selection
# ---------------------------------------------------------------------------

async def get_plans() -> List[Dict[str, Any]]:
    """Plans with the owner's price overrides (/Setplanprice) applied."""
    overrides = await get_setting("plan_prices", {}) or {}
    return plans_mod.build_plans(overrides)


async def set_plan_price(key: str, price: float) -> None:
    overrides = dict(await get_setting("plan_prices", {}) or {})
    overrides[key] = float(price)
    await set_setting("plan_prices", overrides)


async def get_selection(user_id: int) -> Optional[Dict[str, Any]]:
    db = await get_db()
    return await db.selections.find_one({"_id": user_id})


async def save_selection(user_id: int, plan_key: str, selected: List[int]) -> None:
    db = await get_db()
    await db.selections.update_one(
        {"_id": user_id},
        {"$set": {"plan": plan_key, "selected": list(selected), "updated_at": _now()}},
        upsert=True,
    )


async def reset_selection(user_id: int, carry=None, with_single: bool = False) -> None:
    """
    Start a fresh multi-buy session. `carry` = product ids that start already selected
    (the product the customer was buying alone); `with_single` = show "Single Buy" in the plan menu.
    """
    db = await get_db()
    await db.selections.update_one(
        {"_id": user_id},
        {"$set": {"plan": None, "selected": [], "carry": list(carry or []),
                  "with_single": bool(with_single), "updated_at": _now()}},
        upsert=True,
    )


async def pop_selection(user_id: int) -> Optional[Dict[str, Any]]:
    """Atomically take (and remove) the user's selection - protects against double-tapping Next."""
    db = await get_db()
    return await db.selections.find_one_and_delete({"_id": user_id})


async def get_available_products() -> List[Dict[str, Any]]:
    """Active products that have at least one unsold key, in display order."""
    products = await get_active_products()
    stock = await get_stock_counts()
    return [p for p in products if stock.get(p["id"], 0) > 0]


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------

async def get_categories() -> List[Dict[str, Any]]:
    db = await get_db()
    cursor = db.categories.find({"is_active": True}, _NO_OID).sort("id", ASCENDING)
    return await cursor.to_list(length=None)


async def get_category(category_id: int) -> Optional[Dict[str, Any]]:
    db = await get_db()
    return await db.categories.find_one({"id": category_id}, _NO_OID)


async def add_category(name: str, description: str, emoji: str) -> int:
    db = await get_db()
    category_id = await next_id("categories")
    await db.categories.insert_one({
        "id": category_id, "name": name, "description": description,
        "emoji": emoji, "is_active": True, "created_at": _now(),
    })
    return category_id


async def _default_category_id() -> int:
    """Category used by /Addproduct (the first active one; created if none exists)."""
    cats = await get_categories()
    if cats:
        return cats[0]["id"]
    return await add_category("🎯 BGMI Mods", "BGMI mod keys", "🎯")


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------

async def get_active_products() -> List[Dict[str, Any]]:
    """All active products, in display order (newest added = top)."""
    db = await get_db()
    cursor = db.products.find({"is_active": True}, _NO_OID).sort(
        [("position", ASCENDING), ("id", ASCENDING)]
    )
    return await cursor.to_list(length=None)


async def get_products_by_category(category_id: int) -> List[Dict[str, Any]]:
    db = await get_db()
    cursor = db.products.find(
        {"category_id": category_id, "is_active": True}, _NO_OID
    ).sort([("position", ASCENDING), ("id", ASCENDING)])
    return await cursor.to_list(length=None)


async def get_product(product_id: int) -> Optional[Dict[str, Any]]:
    db = await get_db()
    return await db.products.find_one({"id": product_id}, _NO_OID)


async def get_product_by_ref(ref: str) -> Optional[Dict[str, Any]]:
    """Find a product by its random product ID (K7M2Q) or by its numeric id."""
    ref = (ref or "").strip().lstrip("#")
    if not ref:
        return None
    db = await get_db()
    if ref.isdigit():
        return await db.products.find_one({"id": int(ref)}, _NO_OID)
    return await db.products.find_one({"code": ref.upper()}, _NO_OID)


async def get_bot_products(bot_key: str) -> List[Dict[str, Any]]:
    """Active subscription plans of ONE bot (product["bot_key"]), in product-number order."""
    products = [p for p in await get_active_products() if p.get("bot_key") == bot_key]
    return sorted(products, key=lambda p: (p.get("position", p["id"]), p["id"]))


async def restore_product(product_id: int) -> bool:
    """Bring a /RemoveProduct-ed product back (same ID, keys, price). False = not found."""
    db = await get_db()
    result = await db.products.update_one(
        {"id": product_id}, {"$set": {"is_active": True}, "$unset": {"removed_at": ""}})
    return result.matched_count > 0


async def set_product_bot(product_id: int, bot_key: str) -> bool:
    """Put a product under a bot (bot_key "" = no bot)."""
    db = await get_db()
    result = await db.products.update_one({"id": product_id}, {"$set": {"bot_key": bot_key}})
    return result.matched_count > 0


async def add_product(name: str, price: float, description: str = "",
                      category_id: Optional[int] = None, at_top: bool = True,
                      bot_key: str = "") -> Dict[str, Any]:
    """Create a product (auto-generated ID). at_top=True -> top of the list, False -> bottom."""
    db = await get_db()
    if category_id is None:
        category_id = await _default_category_id()
    product_id = await next_id("products")

    if at_top:
        first = await db.products.find_one({}, {"_id": 0, "position": 1},
                                           sort=[("position", ASCENDING)])
        position = (first.get("position", 0) - 1) if first and first.get("position") is not None else 1
    else:
        last = await db.products.find_one({}, {"_id": 0, "position": 1},
                                          sort=[("position", DESCENDING)])
        position = (last.get("position", 0) + 1) if last and last.get("position") is not None else 1

    while True:
        code = gen_product_code()
        doc = {
            "id": product_id, "code": code, "position": position,
            "category_id": category_id, "name": name, "description": description,
            "price": price, "currency": "INR", "is_active": True, "created_at": _now(),
            "bot_key": bot_key,
        }
        try:
            await db.products.insert_one(doc)
            break
        except DuplicateKeyError:
            continue
    doc.pop("_id", None)
    return doc


async def update_product(product_id: int, fields: Dict[str, Any]) -> None:
    db = await get_db()
    await db.products.update_one({"id": product_id}, {"$set": fields})


async def remove_product(product_id: int) -> None:
    """Soft-delete: hidden from the store, old orders keep working."""
    await update_product(product_id, {"is_active": False, "removed_at": _now()})


# ---------------------------------------------------------------------------
# Digital Keys / Stock
# ---------------------------------------------------------------------------

async def get_stock_count(product_id: int) -> int:
    db = await get_db()
    return await db.digital_keys.count_documents({"product_id": product_id, "is_sold": False}) or 0


async def get_stock_counts() -> Dict[int, int]:
    """Unsold key count for every product in ONE query."""
    db = await get_db()
    cursor = await db.digital_keys.aggregate([
        {"$match": {"is_sold": False}},
        {"$group": {"_id": "$product_id", "n": {"$sum": 1}}},
    ])
    rows = await cursor.to_list(length=None)
    return {r["_id"]: r["n"] for r in rows}


async def claim_available_key(product_id: int, order_id: int) -> Optional[Dict[str, Any]]:
    """
    Give the product's key to an order. The key is UNLIMITED: it is NOT marked as
    sold, so any number of customers (each with their own order id) can receive it.
    It stays in stock until the owner removes the product (/RemoveProduct).
    Returns the key document or None (no key added yet).
    """
    db = await get_db()
    doc = await db.digital_keys.find_one_and_update(
        {"product_id": product_id, "is_sold": False},
        {"$inc": {"sold_count": 1}, "$set": {"last_order_id": order_id, "last_sold_at": _now()}},
        sort=[("id", ASCENDING)],
        return_document=ReturnDocument.AFTER,
        projection=_NO_OID,
    )
    return _key_doc(doc)


async def add_digital_key(product_id: int, key_value: str, key_type: str = "text",
                          file_id: Optional[str] = None, caption: Optional[str] = None,
                          file_name: Optional[str] = None) -> int:
    """
    Save ONE key (unlimited use). key_type = text / photo / video / document / audio /
    voice / animation / video_note / sticker.  For text keys `key_value` is the full text
    (blank lines and spaces inside are kept). For media keys `key_value` is a short label
    and the Telegram `file_id` + `caption` are stored.
    """
    db = await get_db()
    new_id = await next_id("digital_keys")
    await db.digital_keys.insert_one({
        "id": new_id, "product_id": product_id, "key_value": key_value,
        "key_type": key_type, "file_id": file_id, "caption": caption, "file_name": file_name,
        "is_sold": False, "order_id": None, "sold_count": 0,
        "added_at": _now(), "sold_at": None,
    })
    return new_id


async def add_digital_keys(product_id: int, keys_list: List[str]) -> int:
    clean_keys = [k.strip() for k in keys_list if k.strip()]
    if not clean_keys:
        return 0
    db = await get_db()
    now = _now()
    first_id = await next_id("digital_keys", len(clean_keys))
    docs = [
        {"id": first_id + i, "product_id": product_id, "key_value": key,
         "is_sold": False, "order_id": None, "added_at": now, "sold_at": None}
        for i, key in enumerate(clean_keys)
    ]
    await db.digital_keys.insert_many(docs)
    return len(clean_keys)


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------

async def create_draft_order(user_id: int, username: Optional[str], first_name: Optional[str],
                             products: List[Dict[str, Any]], plan: Dict[str, Any],
                             total_price: float, coupon: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Create a new order (status DRAFT) with a random 7-char order ID.
    `products` = the selected product documents (1 or more), `plan` = the chosen plan.
    """
    db = await get_db()
    order_id = await next_id("orders")
    now = _now()
    items = [{
        "product_id": p["id"], "product_code": p.get("code"), "product_name": p["name"],
        "price": float(p["price"]), "key": None,
    } for p in products]
    first = products[0]
    if len(products) == 1:
        summary_name, summary_code = first["name"], first.get("code")
    else:
        summary_name, summary_code = f"{plan['label']} — {len(products)} products", "MULTI"

    while True:
        doc = {
            "id": order_id,
            "order_code": gen_order_code(),
            "user_id": user_id,
            "username": username,
            "first_name": first_name,
            # legacy single-product fields (kept so old code / old orders keep working)
            "product_id": first["id"],
            "product_code": summary_code,
            "product_name": summary_name,
            "quantity": len(products),
            # bundle fields
            "items": items,
            "plan_key": plan["key"],
            "plan_label": plan["label"],
            "total_price": float(total_price),
            "status": "DRAFT",
            "auto_verified": False,
            "utr": None,
            "utr_attempts": 0,
            "utr_format_errors": 0,
            "utr_history": [],
            "payment_proof_file_id": None,
            "delivered_key": None,
            "owner_actions": 0,
            "final_locked": False,
            "created_at": now,
            "updated_at": now,
        }
        if coupon:   # discount snapshot (coupon code, % / ₹, original price, amount saved)
            doc["coupon"] = coupon
        try:
            await db.orders.insert_one(doc)
            break
        except DuplicateKeyError:
            continue
    doc.pop("_id", None)
    return doc


async def ensure_items(order: Dict[str, Any]) -> Dict[str, Any]:
    """Old single-product orders get an `items` array written once, so every code path can use it."""
    if order.get("items"):
        return order
    items = plans_mod.order_items(order)
    await update_order(order["order_code"], {"items": items})
    order["items"] = items
    return order


async def set_item_key(order_code: str, index: int, key_value: str,
                       media: Optional[Dict[str, Any]] = None) -> None:
    db = await get_db()
    fields: Dict[str, Any] = {f"items.{index}.key": key_value, "updated_at": _now()}
    if media:
        fields[f"items.{index}.key_media"] = media
    await db.orders.update_one({"order_code": order_code}, {"$set": fields})


async def get_order(order_id: int) -> Optional[Dict[str, Any]]:
    db = await get_db()
    order = await db.orders.find_one({"id": order_id}, _NO_OID)
    if not order:
        return None
    return (await _with_product_names([order]))[0]


async def get_order_by_code(code: str) -> Optional[Dict[str, Any]]:
    db = await get_db()
    order = await db.orders.find_one({"order_code": (code or "").strip().upper()}, _NO_OID)
    if not order:
        return None
    return (await _with_product_names([order]))[0]


async def get_order_by_ref(ref: str) -> Optional[Dict[str, Any]]:
    """Find an order by its order ID (K7MX2QA) or by the old numeric order number (12 / #12)."""
    ref = (ref or "").strip().lstrip("#")
    if not ref:
        return None
    if ref.isdigit():
        return await get_order(int(ref))
    return await get_order_by_code(ref)


async def update_order(code: str, set_fields: Optional[Dict[str, Any]] = None,
                       push: Optional[Dict[str, Any]] = None,
                       inc: Optional[Dict[str, int]] = None) -> None:
    db = await get_db()
    update: Dict[str, Any] = {"$set": dict(set_fields or {})}
    update["$set"]["updated_at"] = _now()
    if push:
        update["$push"] = push
    if inc:
        update["$inc"] = inc
    await db.orders.update_one({"order_code": code}, update)


async def transition_order(code: str, from_statuses: Iterable[str], set_fields: Dict[str, Any],
                           extra_filter: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """
    Atomic compare-and-set on the order status. Returns the UPDATED order, or
    None if the order was not in one of `from_statuses` (or extra_filter failed).
    This is what makes "approve only once" safe even with double-taps.
    """
    db = await get_db()
    flt: Dict[str, Any] = {"order_code": code, "status": {"$in": list(from_statuses)}}
    if extra_filter:
        flt.update(extra_filter)
    fields = dict(set_fields)
    fields["updated_at"] = _now()
    return await db.orders.find_one_and_update(
        flt, {"$set": fields}, return_document=ReturnDocument.AFTER, projection=_NO_OID
    )


async def get_user_active_order(user_id: int) -> Optional[Dict[str, Any]]:
    """The order the user is currently submitting proof for (AWAIT_UTR / AWAIT_SS)."""
    db = await get_db()
    return await db.orders.find_one(
        {"user_id": user_id, "status": {"$in": ["AWAIT_UTR", "AWAIT_SS"]}},
        _NO_OID, sort=[("id", DESCENDING)],
    )


async def cancel_user_open_orders(user_id: int) -> int:
    """Cancel every unfinished order of a user (a new product was opened)."""
    db = await get_db()
    res = await db.orders.update_many(
        {"user_id": user_id, "status": {"$in": list(OPEN_STATUSES)}},
        {"$set": {"status": "CANCELLED", "cancelled_at": _now(), "updated_at": _now()}},
    )
    return res.modified_count


async def get_user_orders(user_id: int) -> List[Dict[str, Any]]:
    db = await get_db()
    cursor = db.orders.find(
        {"user_id": user_id, "status": {"$nin": list(HIDDEN_FROM_USER)}}, _NO_OID
    ).sort([("created_at", DESCENDING), ("id", DESCENDING)])
    orders = await cursor.to_list(length=None)
    return await _with_product_names(orders)


async def set_order_delivered_key(order_id: int, key_value: str) -> None:
    db = await get_db()
    await db.orders.update_one(
        {"id": order_id}, {"$set": {"delivered_key": key_value, "updated_at": _now()}}
    )


async def update_order_status(order_id: int, status: str) -> None:
    db = await get_db()
    await db.orders.update_one(
        {"id": order_id}, {"$set": {"status": status, "updated_at": _now()}}
    )


async def get_pending_orders() -> List[Dict[str, Any]]:
    db = await get_db()
    cursor = db.orders.find({"status": "PENDING"}, _NO_OID).sort(
        [("created_at", ASCENDING), ("id", ASCENDING)]
    )
    return await _with_product_names(await cursor.to_list(length=None))


async def get_waiting_key_orders(product_id: int) -> List[Dict[str, Any]]:
    """APPROVED orders still waiting for a key (product was out of stock)."""
    db = await get_db()
    cursor = db.orders.find(
        {"status": "APPROVED", "$or": [
            {"items": {"$elemMatch": {"product_id": product_id, "key": None}}},
            {"items": {"$exists": False}, "product_id": product_id, "delivered_key": None},
        ]}, _NO_OID
    ).sort("id", ASCENDING)
    return await cursor.to_list(length=None)


async def count_open_orders_for_product(product_id: int) -> int:
    db = await get_db()
    return await db.orders.count_documents({
        "status": {"$in": ["AWAIT_UTR", "AWAIT_SS", "PENDING"]},
        "$or": [{"product_id": product_id}, {"items.product_id": product_id}],
    })


async def get_order_stats() -> Dict[str, Any]:
    db = await get_db()
    total_orders = await db.orders.count_documents({"status": {"$nin": ["DRAFT", "CANCELLED"]}})
    pending_count = await db.orders.count_documents({"status": "PENDING"})
    approved_count = await db.orders.count_documents({"status": "APPROVED"})
    delivered_count = await db.orders.count_documents({"status": "DELIVERED"})
    rejected_count = await db.orders.count_documents({"status": "REJECTED"})
    auto_count = await db.orders.count_documents(
        {"auto_verified": True, "status": {"$in": ["APPROVED", "DELIVERED"]}}
    )

    cursor = await db.orders.aggregate([
        {"$match": {"status": "DELIVERED"}},
        {"$group": {"_id": None, "total": {"$sum": "$total_price"}}},
    ])
    result = await cursor.to_list(length=1)
    total_revenue = result[0]["total"] if result else 0

    return {
        "total_orders": total_orders, "pending_count": pending_count,
        "approved_count": approved_count, "delivered_count": delivered_count,
        "rejected_count": rejected_count, "auto_count": auto_count,
        "total_revenue": float(total_revenue or 0),
    }


# ---------------------------------------------------------------------------
# UTR claims — one UTR can pay for ONE order only (anti-fraud)
# ---------------------------------------------------------------------------

async def claim_utr(utr: str, order_code: str) -> Tuple[bool, Optional[str]]:
    """
    Reserve a UTR for an order. Returns (True, None) if the UTR is now owned by
    this order, or (False, other_order_code) if another order already used it.
    """
    db = await get_db()
    try:
        await db.utr_claims.insert_one({"_id": utr, "order_code": order_code, "at": _now()})
        return True, None
    except DuplicateKeyError:
        doc = await db.utr_claims.find_one({"_id": utr})
        owner = doc.get("order_code") if doc else None
        return owner == order_code, owner


async def get_utr_owner(utr: str) -> Optional[str]:
    db = await get_db()
    doc = await db.utr_claims.find_one({"_id": utr})
    return doc.get("order_code") if doc else None
