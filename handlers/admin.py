"""Owner (admin) handlers — approvals, status, products, payment settings."""

import io
import logging
import re
from datetime import datetime, timezone

from telegram import Update, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import config
import models
import plans as plans_mod
import qrtools
import store_config
import texts
import verifier
from config import ADMIN_CHAT_ID
from handlers import delivery
from handlers.ui import btn

logger = logging.getLogger(__name__)

_UPI_RE = re.compile(r"^[A-Za-z0-9._\-]{2,64}@[A-Za-z][A-Za-z0-9.\-]{1,32}$")
_NOT_ACTED = {"owner_actions": {"$not": {"$gt": 0}}, "final_locked": {"$ne": True}}
_NOT_LOCKED = {"final_locked": {"$ne": True}}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _now():
    return datetime.now(timezone.utc)


def _is_admin(update: Update) -> bool:
    return bool(update.effective_user) and update.effective_user.id == ADMIN_CHAT_ID


async def _deny(update: Update) -> None:
    if update.callback_query:
        await update.callback_query.answer("⛔ Unauthorized", show_alert=True)
    elif update.message:
        await update.message.reply_text(
            "⛔ <b>Unauthorized</b>\n\nThis action is restricted to the owner.", parse_mode="HTML"
        )


def _raw_args(update: Update) -> str:
    """Text after the command, exactly as typed (keeps spaces, emoji, '|')."""
    parts = (update.message.text or "").split(None, 1)
    return parts[1].strip() if len(parts) > 1 else ""


async def _append_edit(query, line: str) -> None:
    """Keep the original owner message and add the decision line under it (buttons removed)."""
    base = query.message.text_html if query.message and query.message.text else ""
    try:
        await query.edit_message_text(
            (base + "\n\n" if base else "") + line, parse_mode="HTML", reply_markup=None
        )
    except TelegramError as exc:
        logger.warning("edit failed: %s", exc)


def _parse_price(text: str):
    cleaned = (text or "").replace("₹", "").replace(",", "").replace("/-", "").strip()
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if value <= 0 or value > 1_000_000:
        return None
    return value


# ═════════════════════════════════════════════════════════════════════════════
# Orders — first decision (buttons under the order in the owner's DM)
# ═════════════════════════════════════════════════════════════════════════════

async def approve_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`approve_{id}` — Approval ✅ (first action; only for PENDING orders)."""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()

    order = await models.get_order_by_ref(query.data.split("_", 1)[1])
    if not order:
        await _append_edit(query, "⚠️ Order not found.")
        return

    res = await delivery.approve_and_deliver(
        context.bot, order["order_code"], source="owner", from_statuses=["PENDING"],
        extra_filter=_NOT_ACTED, extra_fields={"owner_actions": 1, "decided_at": _now()},
    )
    if not res:
        await _append_edit(query, _already_text(order))
        return

    tail = _delivery_tail(res, with_sendkey=True)
    await _append_edit(query, f"✅ <b>APPROVED</b>\n{tail}")


async def reject_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`reject_{id}` — Reject ❌ (first action; only for PENDING orders)."""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()

    order = await models.get_order_by_ref(query.data.split("_", 1)[1])
    if not order:
        await _append_edit(query, "⚠️ Order not found.")
        return

    done = await delivery.reject_order(
        context.bot, order["order_code"], from_statuses=["PENDING"], extra_filter=_NOT_ACTED,
        extra_fields={"owner_actions": 1, "decided_at": _now()},
    )
    if not done:
        await _append_edit(query, _already_text(order))
        return
    await _append_edit(
        query,
        "❌ <b>REJECTED</b>\nThe customer was notified.\n"
        f"<i>Rejected by mistake? Use</i> <code>/approval {order['order_code']}</code>",
    )


def _delivery_tail(res: dict, with_sendkey: bool = False) -> str:
    if res.get("complete"):
        return "🔑 Order delivered to the customer."
    got = sum(1 for it in plans_mod.order_items(res["order"]) if it.get("key"))
    total = len(plans_mod.order_items(res["order"]))
    base = (f"⚠️ Delivered {got}/{total} product(s) — the rest have no stock. "
            if got else "⚠️ No keys in stock. ")
    base += "Add keys with /addkeys (waiting orders are delivered automatically)"
    return base + (" or use /sendkey." if with_sendkey else ".")


def _already_text(order: dict) -> str:
    status = order["status"]
    if status in ("APPROVED", "DELIVERED"):
        return f"ℹ️ Order <code>{order['order_code']}</code> is already <b>{status}</b> — final, no more actions."
    return (f"ℹ️ Order <code>{order['order_code']}</code> is <b>{status}</b> — this button was already used. "
            f"Use <code>/status {order['order_code']}</code>.")


# ═════════════════════════════════════════════════════════════════════════════
# /status  and  /approval  (second + LAST decision, with confirmation)
# ═════════════════════════════════════════════════════════════════════════════

def _status_products(order: dict) -> list:
    items = plans_mod.order_items(order)
    if len(items) == 1:
        return [f"📦 Product: {texts.esc(items[0].get('product_name'))} "
                f"(ID: <code>{texts.esc(items[0].get('product_code') or items[0].get('product_id'))}</code>)"]
    delivered = sum(1 for it in items if it.get("key"))
    lines = [f"📦 Order type: {texts.esc(order.get('plan_label'))} — {len(items)} products "
             f"({delivered} delivered)"]
    if len(items) <= 10:
        lines += texts.items_lines(order)
    return lines


def _status_card(order: dict) -> str:
    status = order["status"].upper()
    uname = order.get("username")
    handle = f"@{texts.esc(uname)}" if uname and uname != "N/A" else "no username"
    lines = [
        "🔎 <b>Order Status</b>",
        "",
        f"🆔 Order ID: <code>{texts.esc(order['order_code'])}</code>  (#{order['id']})",
        f"📋 Status: {texts.status_icon(status)} <b>{status}</b> — {texts.STATUS_LABEL.get(status, status)}",
        f"🤖 {texts.auto_verify_line(order)}",
        *_status_products(order),
        f"💰 Amount: {texts.money(order['total_price'])}",
        f"🔢 UTR: <code>{texts.esc(order.get('utr') or '-')}</code>",
        f"👤 Customer: {texts.esc(order.get('first_name'))} ({handle}) • <code>{order['user_id']}</code>",
        f"🕐 Created: {texts.fmt_time(order.get('created_at'))}",
    ]
    if order.get("dup_utr_of"):
        lines.append(f"⚠️ UTR already used on order <code>{texts.esc(order['dup_utr_of'])}</code>")
    if status == "DELIVERED" and not plans_mod.is_multi(order):
        lines.append(f"🔑 Key: <code>{texts.esc(texts.short_key(order.get('delivered_key')))}</code>")

    lines.append("")
    if status in ("PENDING", "REJECTED") and not order.get("final_locked"):
        lines.append(f"➡️ Decide / change: <code>/approval {order['order_code']}</code>")
    elif status in ("APPROVED", "DELIVERED") or order.get("final_locked"):
        lines.append("🔒 Final — no further action possible on this order.")
    elif status in ("DRAFT", "AWAIT_UTR", "AWAIT_SS"):
        lines.append("⌛ Customer has not finished sending payment proof yet.")
    return "\n".join(lines)


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text("ℹ️ <b>Usage:</b> <code>/status ORDER_ID</code>", parse_mode="HTML")
        return
    order = await models.get_order_by_ref(context.args[0])
    if not order:
        await update.message.reply_text(f"⚠️ Order <code>{texts.esc(context.args[0])}</code> not found.",
                                        parse_mode="HTML")
        return
    await update.message.reply_text(_status_card(order), parse_mode="HTML")


async def approval_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/approval ORDER_ID — ask for confirmation, then the decision is FINAL."""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text("ℹ️ <b>Usage:</b> <code>/approval ORDER_ID</code>", parse_mode="HTML")
        return

    order = await models.get_order_by_ref(context.args[0])
    if not order:
        await update.message.reply_text(f"⚠️ Order <code>{texts.esc(context.args[0])}</code> not found.",
                                        parse_mode="HTML")
        return

    status, code = order["status"].upper(), order["order_code"]
    if status in ("APPROVED", "DELIVERED"):
        await update.message.reply_text(
            f"🔒 Order <code>{code}</code> is already <b>{status}</b>.\n"
            "An approved order is final — it can't be actioned again.", parse_mode="HTML")
        return
    if status in ("DRAFT", "AWAIT_UTR", "AWAIT_SS", "CANCELLED"):
        await update.message.reply_text(
            f"ℹ️ Order <code>{code}</code> is <b>{status}</b> — the customer has not submitted it for "
            "approval, so there is nothing to approve.", parse_mode="HTML")
        return
    if order.get("final_locked"):
        await update.message.reply_text(
            f"🔒 Order <code>{code}</code> already had its final action (<b>{status}</b>). No more changes.",
            parse_mode="HTML")
        return

    text = (
        "⚠️ <b>Are you sure?</b>\n"
        "\n"
        f"Order <code>{code}</code> is currently <b>{status}</b>.\n"
        f"📦 {texts.esc(order.get('product_name'))} • 💰 {texts.money(order['total_price'])}\n"
        f"🤖 {texts.auto_verify_line(order)}\n"
        "\n"
        f"Are you sure about this <b>{status}</b> order? Tap a button below.\n"
        "<b>This is the second and last action on this order — it can't be changed again.</b>"
    )
    markup = InlineKeyboardMarkup([[
        btn("Approval ✅", f"apc_{code}", "success"),
        btn("Reject ❌", f"rjc_{code}", "danger"),
    ]])
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


async def approval_confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`apc_{code}` — final Approval ✅."""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()

    code = query.data.split("_", 1)[1]
    before = await models.get_order_by_code(code)
    if not before:
        await _append_edit(query, "⚠️ Order not found.")
        return

    res = await delivery.approve_and_deliver(
        context.bot, code, source="owner", from_statuses=["PENDING", "REJECTED"],
        extra_filter=_NOT_LOCKED, extra_fields={"owner_actions": 2, "decided_at": _now()},
        reapproved=(before["status"] == "REJECTED"),
    )
    if not res:
        await _append_edit(query, _already_text(before))
        return
    tail = _delivery_tail(res)
    await _append_edit(query, f"✅ <b>FINAL: APPROVED</b>\n{tail}\n🔒 No further action possible.")


async def reject_confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`rjc_{code}` — final Reject ❌."""
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()

    code = query.data.split("_", 1)[1]
    before = await models.get_order_by_code(code)
    if not before:
        await _append_edit(query, "⚠️ Order not found.")
        return

    final = {"owner_actions": 2, "final_locked": True, "decided_at": _now()}
    if before["status"] == "PENDING":
        done = await delivery.reject_order(
            context.bot, code, from_statuses=["PENDING"], extra_filter=_NOT_LOCKED, extra_fields=final)
    elif before["status"] == "REJECTED":
        # already rejected -> just make the rejection final (customer was already told)
        done = await models.transition_order(code, ["REJECTED"], final, extra_filter=_NOT_LOCKED)
    else:
        done = None

    if not done:
        await _append_edit(query, _already_text(before))
        return
    await _append_edit(query, "❌ <b>FINAL: REJECTED</b>\n🔒 No further action possible.")


# ═════════════════════════════════════════════════════════════════════════════
# /orders  /stats  /sendkey
# ═════════════════════════════════════════════════════════════════════════════

async def pending_orders_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    orders = await models.get_pending_orders()
    if not orders:
        await update.message.reply_text("✅ No orders waiting for approval. All caught up! 🎉")
        return

    await update.message.reply_text(f"⏳ <b>Pending Orders ({len(orders)})</b>", parse_mode="HTML")
    for order in orders:
        uname = order.get("username")
        handle = f"@{texts.esc(uname)}" if uname and uname != "N/A" else "no username"
        text = (
            f"🆔 <code>{order['order_code']}</code> (#{order['id']})\n"
            f"👤 {texts.esc(order.get('first_name'))} ({handle})\n"
            f"📦 {texts.esc(order.get('product_name'))} • 💰 {texts.money(order['total_price'])}\n"
            f"🔢 UTR: <code>{texts.esc(order.get('utr') or '-')}</code>\n"
            f"🤖 {texts.auto_verify_line(order)}"
        )
        markup = InlineKeyboardMarkup([[
            btn("Approval ✅", f"approve_{order['order_code']}", "success"),
            btn("Reject ❌", f"reject_{order['order_code']}", "danger"),
        ]])
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    s = await models.get_order_stats()
    upi = await models.get_upi_id()
    qr = await models.get_qr()
    await update.message.reply_text(
        "📊 <b>Store Dashboard</b>\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📦 Total Orders: <b>{s['total_orders']}</b>\n"
        f"⏳ Pending (manual): <b>{s['pending_count']}</b>\n"
        f"✅ Approved (no key yet): <b>{s['approved_count']}</b>\n"
        f"📬 Delivered: <b>{s['delivered_count']}</b>\n"
        f"❌ Rejected: <b>{s['rejected_count']}</b>\n"
        f"🤖 Auto-verified: <b>{s['auto_count']}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💰 Revenue: <b>{texts.money(s['total_revenue'])}</b>\n"
        "\n"
        f"🏦 UPI ID: <code>{texts.esc(upi)}</code>\n"
        f"🖼 QR image: {'custom (/Nqr)' if qr else 'auto-generated'}\n"
        f"🤖 Auto-verify: {'ON ✅' if verifier.is_enabled() else 'OFF (manual approval only)'}",
        parse_mode="HTML",
    )


async def sendkey_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/sendkey ORDER_ID KEY — manually deliver a key (APPROVED / PENDING orders)."""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/sendkey ORDER_ID KEY</code>", parse_mode="HTML")
        return

    ref = context.args[0]
    key_value = " ".join(context.args[1:])
    order = await models.get_order_by_ref(ref)
    if not order:
        await update.message.reply_text(f"⚠️ Order <code>{texts.esc(ref)}</code> not found.", parse_mode="HTML")
        return

    order = await models.ensure_items(order)
    items = order["items"]
    index = next((i for i, it in enumerate(items) if not it.get("key")), None)
    if index is None:
        await update.message.reply_text(
            f"ℹ️ Order <code>{order['order_code']}</code> already has all keys delivered.", parse_mode="HTML")
        return
    complete = sum(1 for it in items if not it.get("key")) == 1

    done = await models.transition_order(
        order["order_code"], ["APPROVED", "PENDING"],
        {"status": "DELIVERED" if complete else "APPROVED",
         "delivered_at": _now() if complete else None,
         "final_locked": True, "approval_source": order.get("approval_source") or "owner"},
    )
    if not done:
        await update.message.reply_text(
            f"⚠️ Order <code>{order['order_code']}</code> is <b>{order['status']}</b>. "
            "Keys can only be sent for PENDING or APPROVED orders.", parse_mode="HTML")
        return

    await models.set_item_key(order["order_code"], index, key_value)
    keys = [it.get("key") for it in items if it.get("key")] + [key_value]
    await models.update_order(order["order_code"], {"delivered_key": "\n".join(keys)})
    fresh = await models.get_order_by_code(order["order_code"])
    await delivery.send_messages(
        context.bot, fresh["user_id"],
        texts.delivered_messages(fresh, fresh.get("approval_source") or "owner", only_indexes=[index]),
    )
    left = sum(1 for it in plans_mod.order_items(fresh) if not it.get("key"))
    await update.message.reply_text(
        f"✅ Key delivered for order <code>{fresh['order_code']}</code>."
        + (f"\n⏳ {left} product(s) of this order still need a key (use /sendkey again)." if left else ""),
        parse_mode="HTML")


# ═════════════════════════════════════════════════════════════════════════════
# Products
# ═════════════════════════════════════════════════════════════════════════════

async def addproduct_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/Addproduct Name | Price [| Description]  — the bot generates the product ID."""
    if not _is_admin(update):
        await _deny(update)
        return

    raw = _raw_args(update)
    parts = [p.strip() for p in raw.split("|")] if raw else []
    name = parts[0] if parts else ""
    if not name:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b>\n"
            "<code>/Addproduct Plan Name | Price | Description | botkey</code>\n"
            "\n<b>Example:</b>\n"
            "<code>/Addproduct Nawaab Save Restriction Bot — One Year | 999 | One Year plan | nawaab</code>\n"
            "Bot keys: " + ", ".join(b["key"] for b in store_config.BOTS) + "\n"
            "\nThe Product ID is generated automatically and the product is added at the <b>top</b> of the list.",
            parse_mode="HTML")
        return
    if len(name) > 80:
        await update.message.reply_text("⚠️ Product name is too long (max 80 characters).")
        return

    description = parts[2] if len(parts) > 2 else ""
    # optional 4th part: the bot it belongs to (nawaab / tgtoyt) -> it appears under that bot's plans
    bot_key = (parts[3].strip().lower() if len(parts) > 3 else "")
    if bot_key and not store_config.get_bot(bot_key):
        await update.message.reply_text("⚠️ Unknown bot key. Use: " +
                                        ", ".join(b["key"] for b in store_config.BOTS))
        return
    if len(parts) > 1 and parts[1]:
        price = _parse_price(parts[1])
        if price is None:
            await update.message.reply_text("⚠️ Invalid price. Example: <code>/Addproduct Name | 99</code>",
                                            parse_mode="HTML")
            return
        await _create_product(update, name, price, description, bot_key)
        return

    # no price given -> ask for it
    context.user_data.pop("adding_keys_product", None)
    context.user_data["adding_product"] = {"name": name, "description": description}
    await update.message.reply_text(
        f"💰 What is the <b>price</b> of <b>{texts.esc(name)}</b>?\nSend a number, e.g. <code>99</code> "
        "(or /cancel).", parse_mode="HTML")


async def restoreproduct_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/restoreproduct PRODUCT_ID — bring back a product removed with /RemoveProduct."""
    if not _is_admin(update):
        await _deny(update)
        return
    args = context.args or []
    if not args or not args[0].isdigit():
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/restoreproduct PRODUCT_NUMBER</code>\n"
            "Example: <code>/restoreproduct 1</code> — brings back Nawaab Save Restriction Bot — One Week "
            "(same number, price and key).", parse_mode="HTML")
        return
    if await models.restore_product(int(args[0])):
        await update.message.reply_text(f"✅ Product {args[0]} is back in the store.")
    else:
        await update.message.reply_text("⚠️ Product not found.")


async def setbot_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/setbot PRODUCT_ID botkey — move a product under a bot (e.g. /setbot 7 nawaab)."""
    if not _is_admin(update):
        await _deny(update)
        return
    args = context.args or []
    bot = store_config.get_bot(args[1]) if len(args) > 1 else None
    if len(args) < 2 or not bot or not args[0].isdigit():
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/setbot PRODUCT_NUMBER botkey</code>\n"
            "Bot keys: " + ", ".join(f"<code>{b['key']}</code>" for b in store_config.BOTS),
            parse_mode="HTML")
        return
    if await models.set_product_bot(int(args[0]), bot["key"]):
        await update.message.reply_text(f"✅ Product {args[0]} now belongs to <b>{texts.esc(bot['name'])}</b>.",
                                        parse_mode="HTML")
    else:
        await update.message.reply_text("⚠️ Product not found.")


async def _create_product(update: Update, name: str, price: float, description: str,
                          bot_key: str = "") -> None:
    product = await models.add_product(name, price, description, bot_key=bot_key)
    await update.message.reply_text(
        "✅ <b>Product added!</b>\n"
        "\n"
        f"🆔 Product ID: <code>{product['code']}</code>\n"
        f"📦 Name: <b>{texts.esc(name)}</b>\n"
        f"💰 Price: <b>{texts.money(price)}</b>\n"
        "📌 Position: top of the product list\n"
        "\n"
        f"Next: add keys with <code>/addkeys {product['code']}</code>\n"
        "<i>(The product shows 🔴 until it has at least one key.)</i>",
        parse_mode="HTML")


async def removeproduct_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/RemoveProduct PRODUCT_ID — asks Yes / No."""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/RemoveProduct PRODUCT_ID</code>", parse_mode="HTML")
        return
    product = await models.get_product_by_ref(context.args[0])
    if not product or not product.get("is_active", True):
        await update.message.reply_text(
            f"⚠️ Product <code>{texts.esc(context.args[0])}</code> not found.", parse_mode="HTML")
        return

    ref = product.get("code") or product["id"]
    open_orders = await models.count_open_orders_for_product(product["id"])
    stock = await models.get_stock_count(product["id"])
    text = (
        "🗑 <b>Remove this product?</b>\n"
        "\n"
        f"🆔 ID: <code>{ref}</code>\n"
        f"📦 {texts.esc(product['name'])}\n"
        f"💰 {texts.money(product['price'])} • 🔑 {stock} key(s) in stock\n"
        + (f"⚠️ {open_orders} order(s) for this product are still in progress.\n" if open_orders else "")
        + "\nIt will disappear from the store immediately."
    )
    markup = InlineKeyboardMarkup([[
        btn("Yes ✅", f"rmy_{ref}", "success"), btn("No ❌", f"rmn_{ref}", "danger"),
    ]])
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


async def remove_yes_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer()
    product = await models.get_product_by_ref(query.data.split("_", 1)[1])
    if not product or not product.get("is_active", True):
        await _append_edit(query, "⚠️ Product not found (maybe already removed).")
        return
    await models.remove_product(product["id"])
    await _append_edit(query, "✅ <b>Product removed.</b>")


async def remove_no_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not _is_admin(update):
        await _deny(update)
        return
    await query.answer("Cancelled")
    await _append_edit(query, "↩️ <b>Cancelled</b> — the product was not removed.")


async def setprice_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/Setprice PRODUCT_ID 99</code>", parse_mode="HTML")
        return
    product = await models.get_product_by_ref(context.args[0])
    price = _parse_price(context.args[1])
    if not product:
        await update.message.reply_text("⚠️ Product not found.")
        return
    if price is None:
        await update.message.reply_text("⚠️ Invalid price.")
        return
    await models.update_product(product["id"], {"price": price})
    await update.message.reply_text(
        f"✅ <b>{texts.esc(product['name'])}</b> price is now <b>{texts.money(price)}</b>.", parse_mode="HTML")


async def rename_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    parts = (update.message.text or "").split(None, 2)
    if len(parts) < 3:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/Rename PRODUCT_ID New Name</code>", parse_mode="HTML")
        return
    product = await models.get_product_by_ref(parts[1])
    new_name = parts[2].strip()
    if not product:
        await update.message.reply_text("⚠️ Product not found.")
        return
    if not new_name or len(new_name) > 80:
        await update.message.reply_text("⚠️ Name must be 1–80 characters.")
        return
    await models.update_product(product["id"], {"name": new_name})
    await update.message.reply_text(f"✅ Renamed to <b>{texts.esc(new_name)}</b>.", parse_mode="HTML")


async def addcategory_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/addcategory <emoji> <name> | <description>  (kept for compatibility)."""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/addcategory 🎬 Name | description</code>", parse_mode="HTML")
        return
    emoji = context.args[0]
    rest = " ".join(context.args[1:])
    name, _, description = rest.partition("|")
    name, description = name.strip(), description.strip()
    if not name:
        await update.message.reply_text("⚠️ Category name cannot be empty.")
        return
    cid = await models.add_category(name, description, emoji)
    await update.message.reply_text(f"✅ Category created (#{cid}): {emoji} {texts.esc(name)}", parse_mode="HTML")


# ── /addkeys (two-step) ──────────────────────────────────────────────────────

async def addkeys_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/addkeys PRODUCT_ID</code>\n"
            "Then send the key: text (long text / blank lines OK), photo, video, file, audio…\n"
            "The key is <b>unlimited</b> — every customer who buys the product gets it.",
            parse_mode="HTML")
        return
    product = await models.get_product_by_ref(context.args[0])
    if not product:
        await update.message.reply_text(
            f"⚠️ Product <code>{texts.esc(context.args[0])}</code> not found.", parse_mode="HTML")
        return

    # One product = ONE (unlimited) key
    if await models.get_stock_count(product["id"]) >= 1:
        await update.message.reply_text(
            f"⚠️ <b>{texts.esc(product['name'])}</b> already has its key (♾ unlimited — it stays "
            "for all customers).\nTo use a different key, remove the product with "
            "<code>/RemoveProduct</code> and add it again.",
            parse_mode="HTML")
        return

    context.user_data.pop("adding_product", None)
    context.user_data["adding_keys_product"] = product["id"]
    await update.message.reply_text(
        f"📝 <b>Add key for:</b> {texts.esc(product['name'])}\n"
        "\nSend the key now — <b>text, photo, video, file, audio…</b> (one message). "
        "It will be sent to EVERY customer who buys this product. (/cancel to stop)",
        parse_mode="HTML")


async def _finish_add_key(update, context, product_id: int, key_type: str, key_value: str,
                          file_id=None, caption=None, file_name=None) -> None:
    ud = context.user_data
    if await models.get_stock_count(product_id) >= 1:       # added meanwhile
        ud.pop("adding_keys_product", None)
        await update.message.reply_text("⚠️ This product already has its key (♾ unlimited).")
        return
    await models.add_digital_key(product_id, key_value, key_type, file_id, caption, file_name)
    ud.pop("adding_keys_product", None)
    product = await models.get_product(product_id)
    delivered = await delivery.deliver_waiting_orders(context.bot, product_id)
    kind = "Text" if key_type == "text" else key_type.replace("_", " ").title()
    msg = (
        f"✅ Key saved for <b>{texts.esc(product['name'] if product else product_id)}</b> "
        f"(<b>{kind}</b>).\n"
        "♾ Unlimited — any number of customers can buy it until you /RemoveProduct."
    )
    if delivered:
        msg += f"\n📬 Delivered to <b>{delivered}</b> waiting order(s)."
    await update.message.reply_text(msg, parse_mode="HTML")


_MEDIA_LABELS = {
    "photo": "📷 Photo", "video": "🎬 Video", "document": "📄 File", "audio": "🎵 Audio",
    "voice": "🎙 Voice", "animation": "🎞 GIF", "video_note": "⭕ Video message",
    "sticker": "💟 Sticker",
}


async def admin_media_state(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Owner sent photo / video / file ... after /addkeys -> save it as the (unlimited) key."""
    product_id = context.user_data.get("adding_keys_product")
    if not product_id:
        return False
    m = update.message
    key_type, file_id, file_name = None, None, None
    if m.photo:
        key_type, file_id = "photo", m.photo[-1].file_id
    elif m.video:
        key_type, file_id, file_name = "video", m.video.file_id, m.video.file_name
    elif m.animation:
        key_type, file_id, file_name = "animation", m.animation.file_id, m.animation.file_name
    elif m.document:
        key_type, file_id, file_name = "document", m.document.file_id, m.document.file_name
    elif m.audio:
        key_type, file_id, file_name = "audio", m.audio.file_id, m.audio.file_name
    elif m.voice:
        key_type, file_id = "voice", m.voice.file_id
    elif m.video_note:
        key_type, file_id = "video_note", m.video_note.file_id
    elif m.sticker:
        key_type, file_id = "sticker", m.sticker.file_id
    if not file_id:
        await update.message.reply_text(
            "⚠️ This type can't be used as a key. Send text, photo, video, file or audio (or /cancel).")
        return True
    label = _MEDIA_LABELS[key_type] + (f" — {file_name}" if file_name else "") + " (sent below ⬇️)"
    await _finish_add_key(update, context, product_id, key_type, label,
                          file_id=file_id, caption=m.caption, file_name=file_name)
    return True


async def admin_text_state(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """
    Handles the owner's follow-up messages (keys after /addkeys, price after /Addproduct).
    Returns True if the message was consumed.
    """
    ud = context.user_data
    text = update.message.text or ""

    product_id = ud.get("adding_keys_product")
    if product_id:
        key_text = text.strip()          # whole message = ONE key (blank lines / spaces inside are kept)
        if not key_text:
            await update.message.reply_text("⚠️ No key found. Send your key (text / photo / video / file).")
            return True
        await _finish_add_key(update, context, product_id, "text", key_text)
        return True

    pending = ud.get("adding_product")
    if pending:
        price = _parse_price(text)
        if price is None:
            await update.message.reply_text("⚠️ Please send a valid price number, e.g. <code>99</code> (or /cancel).",
                                            parse_mode="HTML")
            return True
        ud.pop("adding_product", None)
        await _create_product(update, pending["name"], price, pending.get("description", ""))
        return True

    return False


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        return
    had = context.user_data.pop("adding_keys_product", None) or context.user_data.pop("adding_product", None)
    context.user_data.pop("adding_product", None)
    await update.message.reply_text("↩️ Cancelled." if had else "Nothing to cancel.")


# ═════════════════════════════════════════════════════════════════════════════
# Plans (bundle prices) + bulk product helpers
# ═════════════════════════════════════════════════════════════════════════════

async def plans_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/plans — show the 5 order types and their prices."""
    if not _is_admin(update):
        await _deny(update)
        return
    available = len(await models.get_available_products())
    lines = ["🎁 <b>Order plans</b>", ""]
    for p in await models.get_plans():
        if p["max"] == 1:
            rule = "any 1 product — normal product price"
        elif p["max"] is None:
            rule = f"all {available} available products — special price {texts.money(p['price'])}"
        else:
            rule = f"any {p['max']} products — special price {texts.money(p['price'])}"
        lines.append(f"{p['emoji']} <b>{texts.esc(p['label'])}</b> (<code>{p['key']}</code>): {rule}")
    lines += ["", "Change a special price: <code>/Setplanprice double 699</code>"]
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


async def setplanprice_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/Setplanprice KEY PRICE  (keys: double, triple, five, all)"""
    if not _is_admin(update):
        await _deny(update)
        return
    keys = [p["key"] for p in plans_mod.DEFAULT_PLANS if p["price"] is not None]
    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/Setplanprice KEY PRICE</code>\n"
            f"Keys: <code>{', '.join(keys)}</code>\nExample: <code>/Setplanprice double 699</code>",
            parse_mode="HTML")
        return
    key = context.args[0].lower()
    price = _parse_price(context.args[1])
    if key not in keys:
        await update.message.reply_text(f"⚠️ Unknown plan. Use one of: {', '.join(keys)}")
        return
    if price is None:
        await update.message.reply_text("⚠️ Invalid price.")
        return
    await models.set_plan_price(key, price)
    await update.message.reply_text(
        f"✅ Plan <b>{key}</b> special price is now <b>{texts.money(price)}</b> (live immediately).",
        parse_mode="HTML")


async def setallprice_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/Setallprice 399 — same price for every active product."""
    if not _is_admin(update):
        await _deny(update)
        return
    price = _parse_price(context.args[0]) if context.args else None
    if price is None:
        await update.message.reply_text("ℹ️ <b>Usage:</b> <code>/Setallprice 399</code>", parse_mode="HTML")
        return
    products = await models.get_active_products()
    for p in products:
        await models.update_product(p["id"], {"price": price})
    await update.message.reply_text(
        f"✅ Price of <b>{len(products)}</b> product(s) set to <b>{texts.money(price)}</b>.", parse_mode="HTML")


async def fillproducts_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/Fillproducts [COUNT] [PRICE] — create the missing 'Product-NN Here' products (default 64, ₹399)."""
    if not _is_admin(update):
        await _deny(update)
        return
    try:
        count = int(context.args[0]) if context.args else 64
    except ValueError:
        count = 0
    price = _parse_price(context.args[1]) if len(context.args) > 1 else 399.0
    if not 1 <= count <= 90 or price is None:
        await update.message.reply_text(
            "ℹ️ <b>Usage:</b> <code>/Fillproducts 64 399</code> (count 1–90)", parse_mode="HTML")
        return

    existing = {p["name"] for p in await models.get_active_products()}
    created = 0
    for i in range(1, count + 1):
        name = f"Product-{i:02d} Here"
        if name in existing:
            continue
        await models.add_product(name, price, f"Product-{i:02d} Details Here", at_top=False)
        created += 1
    total = len(await models.get_active_products())
    await update.message.reply_text(
        f"✅ Created <b>{created}</b> new product(s) at {texts.money(price)}.\n"
        f"📦 Active products now: <b>{total}</b>\n"
        "Add the key of each product with <code>/addkeys PRODUCT_ID</code> (a product needs its key to be selectable).",
        parse_mode="HTML")


# ═════════════════════════════════════════════════════════════════════════════
# Payment settings — change UPI ID / QR without restarting the bot
# ═════════════════════════════════════════════════════════════════════════════

async def nupi_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/Nupi new@upi"""
    if not _is_admin(update):
        await _deny(update)
        return
    if not context.args:
        await update.message.reply_text(
            f"ℹ️ <b>Usage:</b> <code>/Nupi new@upi</code>\nCurrent UPI ID: <code>{texts.esc(await models.get_upi_id())}</code>",
            parse_mode="HTML")
        return
    upi = context.args[0].strip()
    if not _UPI_RE.match(upi):
        await update.message.reply_text("⚠️ That is not a valid UPI ID. Example: <code>name@bank</code>",
                                        parse_mode="HTML")
        return
    await models.set_setting("upi_id", upi)
    await update.message.reply_text(
        f"✅ <b>UPI ID updated:</b> <code>{texts.esc(upi)}</code>\n"
        "It is live everywhere right now (payment pages + auto-generated QR).\n"
        "<i>If you use a custom QR image, update it too with</i> <code>/Nqr</code>.",
        parse_mode="HTML")


async def nqr_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/Nqr <image/page url>   |   reply to a photo with /Nqr   |   /Nqr reset"""
    if not _is_admin(update):
        await _deny(update)
        return

    msg = update.message
    arg = context.args[0].strip() if context.args else ""

    if arg.lower() in ("reset", "off", "default"):
        await models.delete_qr()
        await msg.reply_text("✅ Custom QR removed. The bot now generates a UPI QR automatically from the UPI ID.")
        return

    data, mime, source = None, None, arg
    replied = msg.reply_to_message
    if not arg and replied and (replied.photo or (replied.document and (replied.document.mime_type or "").startswith("image/"))):
        file_id = replied.photo[-1].file_id if replied.photo else replied.document.file_id
        try:
            tg_file = await context.bot.get_file(file_id)
            data = bytes(await tg_file.download_as_bytearray())
        except TelegramError:
            await msg.reply_text("⚠️ Could not download that photo. Try again or send an image link.")
            return
        mime, source = qrtools.sniff_image(data) or "image/jpeg", "telegram-photo"
    elif arg:
        wait = await msg.reply_text("⏳ Downloading the QR image…")
        data, mime, error = await qrtools.fetch_image_from_url(arg)
        try:
            await wait.delete()
        except TelegramError:
            pass
        if not data:
            await msg.reply_text(f"⚠️ {texts.esc(error)}", parse_mode="HTML")
            return
    else:
        await msg.reply_text(
            "ℹ️ <b>Usage:</b>\n"
            "<code>/Nqr https://site.com/qr.png</code> (image link or a web page with the QR)\n"
            "or reply to a photo with <code>/Nqr</code>\n"
            "<code>/Nqr reset</code> — back to the auto-generated QR",
            parse_mode="HTML")
        return

    # Make sure Telegram accepts the image BEFORE saving it
    try:
        await msg.reply_photo(
            photo=io.BytesIO(data),
            caption="✅ <b>QR image updated.</b>\nThis is how it will appear on every payment page.",
            parse_mode="HTML")
    except TelegramError as exc:
        await msg.reply_text(f"⚠️ Telegram rejected this image ({texts.esc(exc)}). Try a different image.",
                             parse_mode="HTML")
        return
    await models.save_qr(data, mime or "image/png", source)
