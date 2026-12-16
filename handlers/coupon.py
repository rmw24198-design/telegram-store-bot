"""
Coupon handlers.

OWNER
  /NCoupon 30% | 3day | 0                       new coupon (0 = all products)
  /NCoupon ₹30 | 1day | PRODUCT_ID              flat rupee discount, one product
  /NCoupon 30% | 3day | ID1, ID2, ID3           several products
  /NCoupon 30% | 3day | 0 | 50                  optional 4th value = max users
  /status COUPON_ID                             coupon status (order IDs still work)
  /remove COUPON_ID   (or /RemoveCoupon)        delete a coupon (asks confirmation)
  /coupons                                      list the latest coupons

CUSTOMER
  /start -> tap a product -> [🏷️ Apply Coupon] [Next] [🔙 Back]
"""

import logging
import time
from datetime import datetime, timezone

from telegram import Update, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import coupons
import models
import plans as plans_mod
import texts
from handlers import admin, cart, start
from handlers.ui import btn

logger = logging.getLogger(__name__)

WAIT_SECONDS = 10 * 60          # how long the bot waits for the coupon code after "Apply Coupon"
SHORT_LINE = "━━━━━━━━━━━━━━━━━━━━━━"
_MAX_USERS_SHOWN = 15

REASON_ALERT = {
    "invalid": "❌ Coupon Code is invalid.",
    "expired": "⌛ This Coupon Code has expired.",
    "wrong_product": "⚠️ This Coupon Code is not valid for the selected product.",
    "used": "⚠️ You have already used this Coupon Code.",
    "limit": "⚠️ This Coupon Code has reached its usage limit.",
    "not_applicable": "⚠️ This Coupon Code gives no discount on this product.",
}


def _now():
    return datetime.now(timezone.utc)


def _remaining(exp) -> str:
    exp = coupons.aware(exp)
    if not exp:
        return "-"
    secs = int((exp - _now()).total_seconds())
    if secs <= 0:
        return "expired"
    d, rem = divmod(secs, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    parts = []
    if d:
        parts.append(f"{d}d")
    if h:
        parts.append(f"{h}h")
    if m or not parts:
        parts.append(f"{m}m")
    return " ".join(parts) + " left"


# ═════════════════════════════════════════════════════════════════════════════
# OWNER — /NCoupon
# ═════════════════════════════════════════════════════════════════════════════

NCOUPON_USAGE = (
    "ℹ️ <b>Usage:</b>\n"
    "<code>/NCoupon 30% | 3day | 0</code> — 30% off, valid 3 days, <b>all</b> products\n"
    "<code>/NCoupon ₹30 | 1day | PRODUCT_ID</code> — ₹30 off, 1 product\n"
    "<code>/NCoupon 30% | 3day | ID1, ID2, ID3</code> — several products\n"
    "<code>/NCoupon 30% | 3day | 0 | 50</code> — (optional) only first 50 users\n"
    "\n"
    "Validity: <code>30m</code>, <code>12h</code>, <code>3day</code>, <code>2w</code>"
)


async def ncoupon_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not admin._is_admin(update):
        await admin._deny(update)
        return
    raw = admin._raw_args(update)
    parts = [p.strip() for p in raw.split("|")]
    if len(parts) < 3 or len(parts) > 4 or not all(parts[:3]):
        await update.message.reply_text(NCOUPON_USAGE, parse_mode="HTML")
        return

    kind, value, err = coupons.parse_discount(parts[0])
    if not kind:
        await update.message.reply_text(f"⚠️ {texts.esc(err)}\n\n" + NCOUPON_USAGE, parse_mode="HTML")
        return
    delta, err = coupons.parse_duration(parts[1])
    if not delta:
        await update.message.reply_text(f"⚠️ {texts.esc(err)}\n\n" + NCOUPON_USAGE, parse_mode="HTML")
        return

    # products: 0 = all, otherwise comma separated product IDs
    refs = coupons.split_refs(parts[2])
    product_ids, products, bad = [], [], []
    if refs == ["0"]:
        pass
    elif "0" in refs:
        await update.message.reply_text(
            "⚠️ <code>0</code> means <b>all products</b> — don't mix it with product IDs.", parse_mode="HTML")
        return
    else:
        for ref in refs:
            p = await models.get_product_by_ref(ref)
            if not p or not p.get("is_active", True):
                bad.append(ref)
            elif p["id"] not in product_ids:
                product_ids.append(p["id"])
                products.append(p)
        if bad:
            await update.message.reply_text(
                "⚠️ Product not found: " + ", ".join(f"<code>{texts.esc(b)}</code>" for b in bad)
                + "\nNothing was created.", parse_mode="HTML")
            return

    max_users = 0
    if len(parts) == 4:
        if not parts[3].isdigit():
            await update.message.reply_text("⚠️ Max users must be a number (0 = unlimited).")
            return
        max_users = int(parts[3])

    expires_at = _now() + delta
    coupon = await coupons.create_coupon(kind, value, expires_at, product_ids, max_users,
                                         created_by=update.effective_user.id)

    if products:
        shown = "\n".join(f"   • {texts.esc(p['name'])} (<code>{texts.esc(p.get('code') or p['id'])}</code>)"
                          for p in products[:15])
        if len(products) > 15:
            shown += f"\n   … +{len(products) - 15} more"
        scope = f"{len(products)} product(s):\n{shown}"
    else:
        scope = "All products"
    text = (
        "✅ <b>Coupon created</b>\n"
        "\n"
        f"🏷️ Coupon ID / Code: <code>{coupon['code']}</code>\n"
        f"💸 Discount: <b>{coupons.fmt_discount(coupon)}</b>\n"
        f"📦 Applies to: {scope}\n"
        f"👥 Max users: {max_users if max_users else 'Unlimited'} (1 use per customer)\n"
        f"⏳ Expires: {texts.fmt_time(expires_at)}\n"
        "\n"
        f"📊 Check: <code>/status {coupon['code']}</code>\n"
        f"🗑 Delete: <code>/remove {coupon['code']}</code>"
    )
    await update.message.reply_text(text, parse_mode="HTML")


# ═════════════════════════════════════════════════════════════════════════════
# OWNER — /status COUPON_ID  (falls back to the normal order /status)
# ═════════════════════════════════════════════════════════════════════════════

async def _coupon_card(coupon: dict) -> str:
    code = coupon["code"]
    state = coupons.state_of(coupon)
    used, paying = await coupons.usage_counts(code)
    max_users = int(coupon.get("max_users") or 0)
    if state == coupons.ACTIVE and max_users and used + paying >= max_users:
        state_line = "🟠 <b>LIMIT REACHED</b>"
    else:
        state_line = {"ACTIVE": "🟢 <b>ACTIVE</b>", "EXPIRED": "⌛ <b>EXPIRED</b>",
                      "DELETED": "🗑 <b>DELETED</b>"}[state]

    if coupon.get("all_products"):
        scope = "All products"
    else:
        names = []
        for pid in coupon.get("product_ids", [])[:10]:
            p = await models.get_product(pid)
            names.append(f"   • {texts.esc(p['name']) if p else 'Unknown'} "
                         f"(<code>{texts.esc((p or {}).get('code') or pid)}</code>)")
        extra = len(coupon.get("product_ids", [])) - 10
        scope = f"{len(coupon.get('product_ids', []))} product(s):\n" + "\n".join(names)
        if extra > 0:
            scope += f"\n   … +{extra} more"

    claimed = f"{used}" + (f" / {max_users}" if max_users else " (no limit)")
    if paying:
        claimed += f"  •  {paying} in checkout now"

    lines = [
        "🏷️ <b>Coupon Status</b>",
        "",
        f"🆔 Coupon ID: <code>{code}</code>",
        f"📋 Status: {state_line}",
        f"💸 Discount: <b>{coupons.fmt_discount(coupon)}</b>",
        f"📦 Applies to: {scope}",
        f"👥 Claimed: <b>{claimed}</b>",
        f"🕐 Created: {texts.fmt_time(coupon.get('created_at'))}",
        f"⏳ Expiry: {texts.fmt_time(coupon.get('expires_at'))}"
        + (f"  ({_remaining(coupon.get('expires_at'))})" if state == coupons.ACTIVE else ""),
    ]
    if state == coupons.DELETED:
        lines.append(f"🗑 Deleted: {texts.fmt_time(coupon.get('deleted_at'))}")

    orders = await coupons.coupon_orders(code, limit=_MAX_USERS_SHOWN)
    if orders:
        lines += ["", f"👤 <b>Users (latest {len(orders)})</b>"]
        for o in orders:
            uname = o.get("username")
            handle = f"@{texts.esc(uname)}" if uname and uname != "N/A" else "no username"
            lines.append(
                f"• {texts.esc(o.get('first_name'))} ({handle}) • <code>{o['user_id']}</code>\n"
                f"   {texts.esc(o.get('product_name'))} • Order <code>{texts.esc(o['order_code'])}</code> • "
                f"{texts.status_icon(o['status'])} {o['status']} • saved "
                f"{texts.money((o.get('coupon') or {}).get('discount_amount', 0))}"
            )
    if state == coupons.ACTIVE:
        lines += ["", f"🗑 Delete: <code>/remove {code}</code>"]
    return "\n".join(lines)


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/status ID — a Coupon ID shows the coupon, anything else works exactly as before (orders)."""
    if admin._is_admin(update) and context.args:
        coupon = await coupons.get_coupon(context.args[0])
        if coupon:
            await update.message.reply_text(await _coupon_card(coupon), parse_mode="HTML")
            return
    await admin.status_command(update, context)


async def coupons_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/coupons — latest coupons."""
    if not admin._is_admin(update):
        await admin._deny(update)
        return
    items = await coupons.list_coupons(limit=30)
    if not items:
        await update.message.reply_text("ℹ️ No coupons yet. Create one with /NCoupon")
        return
    lines = ["🏷️ <b>Coupons</b> (latest 30)", ""]
    for c in items:
        icon = {"ACTIVE": "🟢", "EXPIRED": "⌛", "DELETED": "🗑"}[coupons.state_of(c)]
        scope = "all" if c.get("all_products") else f"{len(c.get('product_ids', []))} prod"
        lines.append(f"{icon} <code>{c['code']}</code> — {coupons.fmt_discount(c)} • {scope} • "
                     f"{texts.fmt_time(c.get('expires_at'))}")
    lines += ["", "Details: <code>/status COUPON_ID</code>"]
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


# ═════════════════════════════════════════════════════════════════════════════
# OWNER — /remove COUPON_ID  (with confirmation)
# ═════════════════════════════════════════════════════════════════════════════

async def remove_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not admin._is_admin(update):
        await admin._deny(update)
        return
    if not context.args:
        await update.message.reply_text("ℹ️ <b>Usage:</b> <code>/remove COUPON_ID</code>", parse_mode="HTML")
        return
    coupon = await coupons.get_coupon(context.args[0])
    if not coupon:
        await update.message.reply_text(
            f"⚠️ Coupon <code>{texts.esc(context.args[0])}</code> not found.", parse_mode="HTML")
        return
    if coupon.get("status") == coupons.DELETED:
        await update.message.reply_text(
            f"ℹ️ Coupon <code>{coupon['code']}</code> is already deleted.", parse_mode="HTML")
        return
    markup = InlineKeyboardMarkup([[
        btn("Yes, delete ✅", f"cdy_{coupon['code']}", "danger"),
        btn("No ❌", f"cdn_{coupon['code']}", "success"),
    ]])
    await update.message.reply_text(
        "⚠️ <b>Delete this coupon?</b>\n\n"
        f"🏷️ <code>{coupon['code']}</code> — {coupons.fmt_discount(coupon)}\n"
        f"⏳ Expiry: {texts.fmt_time(coupon.get('expires_at'))}\n\n"
        "Nobody will be able to use it after this.",
        parse_mode="HTML", reply_markup=markup)


async def remove_yes_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not admin._is_admin(update):
        await admin._deny(update)
        return
    await query.answer()
    code = query.data.split("_", 1)[1]
    done = await coupons.delete_coupon(code)
    await admin._append_edit(
        query, f"🗑 <b>Coupon <code>{code}</code> deleted.</b> It can no longer be used." if done
        else f"ℹ️ Coupon <code>{code}</code> was already deleted.")


async def remove_no_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not admin._is_admin(update):
        await admin._deny(update)
        return
    await query.answer()
    code = query.data.split("_", 1)[1]
    await admin._append_edit(query, f"↩️ Cancelled — coupon <code>{code}</code> is still active.")


# ═════════════════════════════════════════════════════════════════════════════
# CUSTOMER — product screen:  🏷️ Apply Coupon / Next / 🔙 Back
# ═════════════════════════════════════════════════════════════════════════════

def _confirm_content(product: dict):
    text = (
        "💎 <b>Are you sure to Buy this Subscription?</b>\n"
        "\n"
        f"Product Name: <b>{texts.esc(product['name'])}</b>\n"
        f"Product ID: <code>{texts.esc(product.get('code') or product['id'])}</code>\n"
        f"💰 Price: <b>{texts.money(product['price'])}</b>"
    )
    # Back goes to the plan list of the same bot (or home for a product without a bot)
    back = f"bot_{product['bot_key']}" if product.get("bot_key") else "cph"
    markup = InlineKeyboardMarkup([
        [btn("🏷️ Apply Coupon", f"cpa_{product['id']}", "primary")],
        [btn("Next ➡️", f"cpx_{product['id']}", "success")],
        [btn("🔙 Back", back, "danger")],
    ])
    return text, markup


async def show_confirm(query, product: dict) -> None:
    """Edit the product list message into the 'Are you sure?' screen."""
    text, markup = _confirm_content(product)
    try:
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
    except TelegramError as exc:
        if "not modified" not in str(exc).lower():
            logger.warning("confirm screen edit failed: %s", exc)


async def _buyable_product(query, product_id: int):
    """Product if it can still be bought, else answers the tap with an alert and returns None."""
    product = await models.get_product(product_id)
    if not product or not product.get("is_active", True):
        await query.answer("⚠️ This product is no longer available.", show_alert=True)
        return None
    if await models.get_stock_count(product["id"]) <= 0:
        await query.answer("⚠️ This product is out of stock right now. Please check back later!",
                           show_alert=True)
        return None
    return product


async def home_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`cph` — red Back button: forget any coupon step and go to the product list."""
    context.user_data.pop("coupon_wait", None)
    await start.main_menu_callback(update, context)


async def back_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`cpb_{pid}` — Back from the coupon prompt to the 'Are you sure?' screen."""
    query = update.callback_query
    context.user_data.pop("coupon_wait", None)
    product = await models.get_product(int(query.data.split("_", 1)[1]))
    if not product or not product.get("is_active", True):
        await query.answer("⚠️ This product is no longer available.", show_alert=True)
        return
    await query.answer()
    await show_confirm(query, product)


async def next_plain_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`cpx_{pid}` — Next WITHOUT a coupon -> payment page at the normal price (as before)."""
    query = update.callback_query
    context.user_data.pop("coupon_wait", None)
    product = await _buyable_product(query, int(query.data.split("_", 1)[1]))
    if not product:
        return
    await query.answer()
    plan = plans_mod.get_plan(await models.get_plans(), "single")
    await cart.show_payment_page(update, context, [product], plan, float(product["price"]))


async def apply_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`cpa_{pid}` — 🏷️ Apply Coupon: ask for the code."""
    query = update.callback_query
    product = await _buyable_product(query, int(query.data.split("_", 1)[1]))
    if not product:
        return
    await query.answer()
    context.user_data["coupon_wait"] = {
        "product_id": product["id"], "t": time.time(),
        "chat_id": query.message.chat_id, "message_id": query.message.message_id,
    }
    try:
        await query.edit_message_text(
            f"🏷️ <b>APPLY COUPON</b>\n{SHORT_LINE}\n\nSend your Coupon Code Here:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[btn("🔙 Back", f"cpb_{product['id']}", "danger")]]),
        )
    except TelegramError as exc:
        logger.warning("coupon prompt edit failed: %s", exc)


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """
    Called from handlers/router.py for every text message.
    Returns True if the message was the customer's coupon code (consumed).
    """
    wait = context.user_data.get("coupon_wait")
    if not wait:
        return False
    if time.time() - wait.get("t", 0) > WAIT_SECONDS:
        context.user_data.pop("coupon_wait", None)
        return False

    user = update.effective_user
    msg = update.message
    code = (msg.text or "").strip()
    product = await models.get_product(wait["product_id"])
    if not product or not product.get("is_active", True):
        context.user_data.pop("coupon_wait", None)
        await msg.reply_text("⚠️ This product is no longer available. Send /start to see the store.")
        return True

    if not code or len(code) > 40:
        coupon, reason = None, "invalid"
    else:
        coupon, reason = await coupons.validate(code, user.id, product)
    if reason:
        await msg.reply_text(
            REASON_ALERT[reason] + "\n\n<i>Send another Coupon Code, or tap 🔙 Back above.</i>",
            parse_mode="HTML")
        return True

    final, discount = coupons.apply_discount(coupon, float(product["price"]))
    context.user_data.pop("coupon_wait", None)
    try:   # remove the old "Send your Coupon Code Here" message
        await context.bot.delete_message(wait["chat_id"], wait["message_id"])
    except TelegramError:
        pass

    text = (
        f"🏷️ <b>APPLY COUPON</b>\n{SHORT_LINE}\n\n"
        "<b>Coupon Applied Successfully ✅</b>\n"
        "\n"
        f"🏷️ Coupon Code: <code>{coupon['code']}</code>\n"
        f"🎁 Discount You Get: <b>{coupons.fmt_discount(coupon)}</b>\n"
        f"💰 Original Price: {texts.money(product['price'])}\n"
        f"💸 You Saved: <b>{texts.money(discount)}</b>\n"
        f"✅ You Pay: <b>{texts.money(final)}</b>"
    )
    await msg.reply_text(
        text, parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[
            btn("Next ➡️", f"cpk_{product['id']}_{coupon['code']}", "success")]]),
    )
    return True


async def next_coupon_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`cpk_{pid}_{code}` — Next with the coupon -> payment page at the DISCOUNTED price."""
    query = update.callback_query
    _, pid, code = query.data.split("_", 2)
    context.user_data.pop("coupon_wait", None)
    product = await _buyable_product(query, int(pid))
    if not product:
        return

    # re-check everything now (it may have expired / been deleted / used meanwhile)
    coupon, reason = await coupons.validate(code, query.from_user.id, product)
    if reason:
        await query.answer(REASON_ALERT[reason], show_alert=True)
        return

    original = float(product["price"])
    final, discount = coupons.apply_discount(coupon, original)
    snapshot = coupons.order_snapshot(coupon, original, final, discount)
    await query.answer()
    plan = plans_mod.get_plan(await models.get_plans(), "single")
    await cart.show_payment_page(update, context, [product], plan, final, coupon=snapshot)
