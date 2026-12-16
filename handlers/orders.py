"""Order listing and detail handlers for customers."""

from telegram import Update, InlineKeyboardMarkup
from telegram.ext import ContextTypes

import models
import plans as plans_mod
import texts
from handlers.ui import btn


def _has_media(order: dict) -> bool:
    return any(it.get("key_media") for it in plans_mod.order_items(order))


async def _show_orders(update: Update, context: ContextTypes.DEFAULT_TYPE, *, edit: bool) -> None:
    user_id = update.effective_user.id
    orders = await models.get_user_orders(user_id)

    if not orders:
        text = (
            "📦 <b>My Orders</b>\n\n"
            "You haven't placed any orders yet.\n"
            "Pick a product from the menu to get started! 🛒"
        )
        keyboard = [[btn("🛒 Browse Products", "menu_main")]]
    else:
        keyboard = []
        for order in orders[:40]:
            label = (
                f"{order['order_code']} | {order.get('product_name', 'Unknown')} | "
                f"{texts.status_icon(order['status'])} {order['status']} | "
                f"{texts.money(order['total_price'])}"
            )
            keyboard.append([btn(label, f"order_{order['order_code']}")])
        text = "📦 <b>My Orders</b>\n\nTap an order to view details 👇"
        keyboard.append([btn("🔙 Back to Menu", "menu_main")])

    markup = InlineKeyboardMarkup(keyboard)
    if edit:
        await update.callback_query.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
    else:
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


async def my_orders_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.callback_query.answer()
    await _show_orders(update, context, edit=True)


async def my_orders_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _show_orders(update, context, edit=False)


async def order_detail_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`order_{code}` (or an old numeric `order_{id}`) — full order details."""
    query = update.callback_query
    await query.answer()

    ref = query.data.split("_", 1)[1]
    order = await models.get_order_by_ref(ref)
    back = InlineKeyboardMarkup([[btn("🔙 Back to Orders", "myorders")]])

    if not order:
        await query.edit_message_text("⚠️ Order not found.", reply_markup=back)
        return
    if order["user_id"] != update.effective_user.id:
        await query.edit_message_text("⛔ This order doesn't belong to you.", reply_markup=back)
        return

    status = order["status"].upper()
    text = (
        f"🧾 <b>Order {texts.esc(order['order_code'])}</b>\n"
        "\n"
        f"{texts.products_summary(order)}\n"
        f"💰 Amount: <b>{texts.money(order['total_price'])}</b>\n"
        f"📋 Status: {texts.status_icon(status)} <b>{texts.STATUS_LABEL.get(status, status)}</b>\n"
        f"🕐 Placed: {texts.fmt_time(order.get('created_at'))}\n"
    )

    extra_chunks = []
    items = plans_mod.order_items(order)
    delivered = [it for it in items if it.get("key")]
    if status in ("DELIVERED", "APPROVED") and delivered and len(items) == 1:
        pieces = texts.key_chunks(delivered[0]["key"])
        text += (
            "━━━━━━━━━━━━━━━━━━\n"
            "🔑 <b>Here is Your reward 👇:</b>"
        )
        # the reward is sent as its own message(s), exactly as saved (Premium emojis stay)
        extra_chunks = [pc for pc in pieces if pc.strip()]
    elif status in ("DELIVERED", "APPROVED") and delivered:
        lines = texts.items_lines(order, with_keys=True, only_with_keys=True)
        pending = len(items) - len(delivered)
        parts = plans_mod.chunk_lines(lines, limit=3300)
        text += "\n━━━━━━━━━━━━━━━━━━\n" + parts[0]
        if pending:
            text += f"\n\n⏳ <i>{pending} more product(s) will be sent shortly.</i>"
        extra_chunks = parts[1:]
    elif status == "REJECTED":
        text += "\nℹ️ <i>Your payment was not verified. Contact support if you believe this is an mistake.</i>"
    elif status == "PENDING":
        text += "\n⏳ <i>The owner is checking your payment. Please wait...</i>"

    await query.edit_message_text(text, parse_mode="HTML", reply_markup=back if not extra_chunks else None)
    for i, chunk in enumerate(extra_chunks):
        await context.bot.send_message(
            query.message.chat_id, chunk, parse_mode="HTML",
            reply_markup=back if i == len(extra_chunks) - 1 and not _has_media(order) else None,
        )
    if status in ("DELIVERED", "APPROVED"):
        from handlers import delivery
        await delivery.send_order_media(context.bot, query.message.chat_id, order,
                                        reply_markup=back if (extra_chunks and _has_media(order)) else None)
