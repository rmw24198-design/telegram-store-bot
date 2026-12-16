"""Payment page (QR + UPI ID), 'I Have Paid' and 'Cancel'."""

import logging
from datetime import datetime, timezone

from telegram import Update, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import models
import plans as plans_mod
import qrtools
import store_config
import texts
from config import BOT_NAME
from handlers import start
from handlers.ui import btn

logger = logging.getLogger(__name__)


async def show_payment_page(update: Update, context: ContextTypes.DEFAULT_TYPE,
                            products: list, plan: dict, price: float, coupon: dict = None) -> None:
    """Create a fresh order (random 7-char Order ID) and show the payment page."""
    query = update.callback_query
    user = update.effective_user
    context.user_data.pop("coupon_wait", None)   # a half-finished coupon step must not eat the UTR

    # Only ONE unfinished order per user
    await models.cancel_user_open_orders(user.id)
    order = await models.create_draft_order(
        user_id=user.id, username=user.username or "N/A",
        first_name=user.first_name or "Customer",
        products=products, plan=plan, total_price=price, coupon=coupon,
    )

    upi_id = await models.get_upi_id()   # runtime setting (/Nupi)
    caption, extra_lines = texts.payment_caption(order, upi_id)
    rows = [[btn("✅ I Have Paid", f"paid_{order['order_code']}")]]
    if len(products) == 1 and store_config.ALLOW_MULTI_BUY:   # hidden for subscriptions
        rows.append([btn("➕ Add More Products", f"addmore_{order['order_code']}")])
    rows.append([btn("❌ Cancel", f"cancel_{order['order_code']}")])
    markup = InlineKeyboardMarkup(rows)

    # The selection screen is replaced by the payment page
    try:
        await query.message.delete()
    except TelegramError:
        pass

    chat_id = query.message.chat_id
    await qrtools.send_payment_page(
        context.bot, chat_id, caption, markup,
        upi_id=upi_id, amount=order["total_price"], payee=BOT_NAME, order_code=order["order_code"],
    )

    # Big orders: the full product list does not fit in the photo caption -> send it separately
    if extra_lines:
        for i, chunk in enumerate(plans_mod.chunk_lines(extra_lines, limit=3500)):
            title = f"📦 <b>Your selected products</b> — Order <code>{texts.esc(order['order_code'])}</code>\n\n" if i == 0 else ""
            await context.bot.send_message(chat_id, title + chunk, parse_mode="HTML")


async def paid_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`paid_{code}` — user tapped 'I Have Paid' -> ask for the UTR."""
    query = update.callback_query
    code = query.data.split("_", 1)[1]
    order = await models.get_order_by_code(code)

    if not order or order["user_id"] != query.from_user.id:
        await query.answer("⚠️ Order not found.", show_alert=True)
        return

    status = order["status"]
    if status == "DRAFT":
        order = await models.transition_order(
            code, ["DRAFT"],
            {"status": "AWAIT_UTR", "submitted_at": datetime.now(timezone.utc)},
        )
        if not order:  # double tap
            await query.answer()
            return
    elif status not in ("AWAIT_UTR", "AWAIT_SS"):
        await query.answer("⚠️ This order is already processed or cancelled. Send /start for a new one.",
                           show_alert=True)
        return

    await query.answer()
    # Remove the buttons from the payment page so it cannot be tapped twice
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except TelegramError:
        pass

    if status == "AWAIT_SS":
        await context.bot.send_message(
            query.message.chat_id, texts.ask_screenshot(bool(order.get("auto_verified"))),
            parse_mode="HTML",
        )
        return

    await context.bot.send_message(
        query.message.chat_id, texts.utr_prompt(order), parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[btn("❌ Cancel", f"cancel_{code}")]]),
    )


async def addmore_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`addmore_{code}` — ➕ Add More Products: back to the plan menu, the product stays selected."""
    query = update.callback_query
    code = query.data.split("_", 1)[1]
    uid = query.from_user.id

    order = await models.transition_order(
        code, ["DRAFT"],
        {"status": "CANCELLED", "cancelled_at": datetime.now(timezone.utc), "cancel_reason": "add_more"},
        extra_filter={"user_id": uid},
    )
    if not order:
        await query.answer("This order is already submitted. Please finish it or send /start.", show_alert=True)
        return

    await query.answer()
    carry = [it["product_id"] for it in plans_mod.order_items(order)]
    await models.reset_selection(uid, carry=carry, with_single=True)
    try:
        await query.message.delete()
    except TelegramError:
        pass
    await start.send_plan_menu(context.bot, query.message.chat_id, with_single=True, add_more=True)


async def cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`cancel_{code}` — order cancelled, run /start again."""
    query = update.callback_query
    code = query.data.split("_", 1)[1]

    order = await models.transition_order(
        code, ["DRAFT", "AWAIT_UTR", "AWAIT_SS"],
        {"status": "CANCELLED", "cancelled_at": datetime.now(timezone.utc)},
        extra_filter={"user_id": query.from_user.id},
    )
    if not order:
        existing = await models.get_order_by_code(code)
        if existing and existing["user_id"] == query.from_user.id and existing["status"] in ("PENDING", "APPROVED", "DELIVERED", "REJECTED"):
            await query.answer("This order was already submitted and can't be cancelled.", show_alert=True)
        else:
            await query.answer("This order is already closed.", show_alert=True)
        return

    await query.answer("❌ Order cancelled")
    try:
        await query.message.delete()
    except TelegramError:
        pass
    await context.bot.send_message(query.message.chat_id, "❌ <b>Order cancelled.</b> You can explore other products below 👇",
                                   parse_mode="HTML")
    await start.send_welcome(context.bot, query.message.chat_id)
