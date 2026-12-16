"""
Async MongoDB database manager for the Telegram Digital Store Bot.

Uses PyMongo's native async client (AsyncMongoClient) for MongoDB Atlas.

Collections (same names as the old tables):
    categories, products, digital_keys, orders

Every document keeps an integer ``id`` field (auto-incremented through the
``counters`` collection) so the rest of the bot — callback data like
``prod_5`` / ``approve_12`` and order numbers like ``#12`` — works exactly
as before.
"""

from datetime import datetime, timezone
from typing import List

from pymongo import AsyncMongoClient, ASCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from config import MONGODB_URI, MONGODB_DB
from ids import gen_order_code, gen_product_code

# Global client / database handles (created lazily inside the running event loop)
_client: AsyncMongoClient | None = None
_db: AsyncDatabase | None = None


async def get_db() -> AsyncDatabase:
    """Get or create the MongoDB database handle."""
    global _client, _db
    if _db is None:
        _client = AsyncMongoClient(MONGODB_URI, serverSelectionTimeoutMS=15000)
        try:
            _db = _client.get_default_database()  # db name given inside the URI
        except Exception:
            _db = _client[MONGODB_DB]
    return _db


async def next_id(name: str, count: int = 1) -> int:
    """
    Atomically reserve ``count`` sequential ids for collection ``name``.

    Returns the FIRST reserved id (ids are first .. first + count - 1).
    """
    db = await get_db()
    doc = await db.counters.find_one_and_update(
        {"_id": name},
        {"$inc": {"seq": count}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return doc["seq"] - count + 1


async def init_db() -> None:
    """Create all indexes if they do not already exist (collections are lazy in MongoDB)."""
    db = await get_db()
    await db.command("ping")  # fail fast if the connection / credentials are wrong

    await db.categories.create_index([("id", ASCENDING)], unique=True)
    await db.products.create_index([("id", ASCENDING)], unique=True)
    await db.products.create_index([("category_id", ASCENDING)])
    await db.digital_keys.create_index([("id", ASCENDING)], unique=True)
    await db.digital_keys.create_index(
        [("product_id", ASCENDING), ("is_sold", ASCENDING), ("id", ASCENDING)]
    )
    await db.orders.create_index([("id", ASCENDING)], unique=True)
    await db.orders.create_index([("user_id", ASCENDING)])
    await db.orders.create_index([("status", ASCENDING)])
    # Random 7-char order IDs / 5-char product IDs (partial index: old docs without a code are fine)
    await db.orders.create_index(
        [("order_code", ASCENDING)], unique=True,
        partialFilterExpression={"order_code": {"$type": "string"}},
    )
    await db.products.create_index(
        [("code", ASCENDING)], unique=True,
        partialFilterExpression={"code": {"$type": "string"}},
    )
    await db.orders.create_index([("utr", ASCENDING)])


async def _unique_code(coll, field: str, gen) -> str:
    """Generate a random code that is not used yet in `coll`."""
    while True:
        code = gen()
        if await coll.count_documents({field: code}, limit=1) == 0:
            return code


async def seed_data() -> None:
    """
    Insert the Premium Subscription catalog ONLY when the categories collection is empty (first run).

        Product 1: Nawaab Save Restriction Bot - One Week   ₹50     (/addkeys 1)
        Product 2: Nawaab Save Restriction Bot - One Month  ₹150    (/addkeys 2)
        Product 3: Nawaab Save Restriction Bot - Three Month ₹300   (/addkeys 3)
        Product 4: TG to YT Uploader Bot - One Week         ₹50     (/addkeys 4)
        Product 5: TG to YT Uploader Bot - One Month        ₹150    (/addkeys 5)
        Product 6: TG to YT Uploader Bot - Three Month      ₹300    (/addkeys 6)

    Later you can change everything from the bot: /Rename, /Setprice, /Nupi, /Nqr ...
    """
    db = await get_db()
    if await db.categories.count_documents({}, limit=1) > 0:
        return  # data already seeded

    now = datetime.now(timezone.utc)

    cat_id = await next_id("categories")
    await db.categories.insert_one({
        "id": cat_id, "name": "💎 Subscriptions",
        "description": "Premium Subscriptions",
        "emoji": "💎", "is_active": True, "created_at": now,
    })

    # (bot_key, bot name, [(plan name, price), ...])  - order = product numbers 1, 2, 3 ...
    PLANS = [
        ("nawaab", "Nawaab Save Restriction Bot",
         [("One Week", 50.0), ("One Month", 150.0), ("Three Month", 300.0)]),
        ("tgtoyt", "TG to YT Uploader Bot",
         [("One Week", 50.0), ("One Month", 150.0), ("Three Month", 300.0)]),
    ]
    catalog = [
        (bot_key, f"{bot_name} \u2014 {plan_name}", f"{plan_name} Premium Subscription for {bot_name}", price)
        for bot_key, bot_name, plans in PLANS
        for plan_name, price in plans
    ]

    first_id = await next_id("products", len(catalog))
    docs = []
    used_codes = set()
    for offset, (bot_key, name, description, price) in enumerate(catalog):
        code = gen_product_code()
        while code in used_codes:
            code = gen_product_code()
        used_codes.add(code)
        docs.append({
            "id": first_id + offset,
            "code": code,
            "position": first_id + offset,
            "category_id": cat_id,
            "bot_key": bot_key,
            "name": name,
            "description": description,
            "price": price,
            "currency": "INR",
            "is_active": True,
            "created_at": now,
        })
    await db.products.insert_many(docs)


async def migrate_data() -> None:
    """
    One-time / idempotent upgrades for databases created by the OLD bot version:
      1. give every product a random `code` and a `position`
      2. give every order a random 7-char `order_code`
      3. merge the old Android / iOS duplicate catalog into one flat list
    """
    db = await get_db()

    # 1) product codes + positions
    products = await db.products.find(
        {"$or": [{"code": {"$exists": False}}, {"position": {"$exists": False}}]},
        {"_id": 0, "id": 1, "code": 1, "position": 1},
    ).to_list(length=None)
    for p in products:
        upd = {}
        if not p.get("code"):
            upd["code"] = await _unique_code(db.products, "code", gen_product_code)
        if p.get("position") is None:
            upd["position"] = p["id"]
        if upd:
            await db.products.update_one({"id": p["id"]}, {"$set": upd})

    # 2) order codes
    orders = await db.orders.find(
        {"order_code": {"$exists": False}}, {"_id": 0, "id": 1}
    ).to_list(length=None)
    for o in orders:
        code = await _unique_code(db.orders, "order_code", gen_order_code)
        await db.orders.update_one({"id": o["id"]}, {"$set": {"order_code": code}})

    # 3) flat catalog (hide iOS duplicates that have no stock and no orders)
    if await db.settings.find_one({"_id": "flat_catalog_migrated"}):
        return
    cats = await db.categories.find({}, {"_id": 0}).to_list(length=None)
    android_ids = [c["id"] for c in cats if "android" in c["name"].lower()]
    ios_ids = [c["id"] for c in cats if "ios" in c["name"].lower()]
    if android_ids and ios_ids:
        android_products = await db.products.find(
            {"category_id": {"$in": android_ids}}, {"_id": 0, "name": 1}
        ).to_list(length=None)
        android_names = {p["name"] for p in android_products}
        ios_products = await db.products.find(
            {"category_id": {"$in": ios_ids}, "is_active": True}, {"_id": 0}
        ).to_list(length=None)
        for p in ios_products:
            if p["name"] not in android_names:
                continue
            keys = await db.digital_keys.count_documents(
                {"product_id": p["id"], "is_sold": False}, limit=1
            )
            used = await db.orders.count_documents({"product_id": p["id"]}, limit=1)
            if keys == 0 and used == 0:
                await db.products.update_one(
                    {"id": p["id"]},
                    {"$set": {"is_active": False, "hidden_reason": "ios_duplicate"}},
                )
            elif not p["name"].endswith("(iOS)"):
                # has stock/orders: keep it, but make the name different from the Android one
                await db.products.update_one(
                    {"id": p["id"]}, {"$set": {"name": p["name"] + " (iOS)"}}
                )
    await db.settings.update_one(
        {"_id": "flat_catalog_migrated"}, {"$set": {"value": True}}, upsert=True
    )
