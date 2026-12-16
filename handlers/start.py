"""Start command, main menu (all products directly), /help and support."""

import logging

from telegram import Update, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import emoji_config
import media
import models
import store_config
import texts
import userstore
from config import CURRENCY_SYMBOL
from handlers.ui import btn, url_btn

logger = logging.getLogger(__name__)

MAX_PRODUCT_BUTTONS = 90   # Telegram allows 100 buttons per message


def product_emoji(product: dict, in_stock: bool) -> str:
    """A different emoji for every product (pool / overrides in emoji_config.py); 🔴 when out of stock."""
    if not in_stock:
        return emoji_config.placeholder_of(emoji_config.OUT_OF_STOCK_EMOJI, "🔴")
    overrides = emoji_config.PRODUCT_EMOJI_OVERRIDES or {}
    for key in (product.get("code"), product.get("id"), product.get("name")):
        if key is not None and key in overrides:
            return emoji_config.placeholder_of(overrides[key], "🟢")
    pool = emoji_config.PRODUCT_EMOJI_POOL
    if not pool:
        return "🟢"
    return emoji_config.placeholder_of(pool[int(product["id"]) % len(pool)], "🟢")


async def build_main_keyboard() -> InlineKeyboardMarkup:
    """/start buttons: the bots that sell a subscription + Order a Bot + Contact Developer."""
    rows = []
    for index, bot in enumerate(store_config.BOTS):
        rows.append([btn(f"{bot.get('emoji', '🤖')} {bot['button']}", f"bot_{bot['key']}",
                         "success" if index == 0 else "primary")])
    rows.append([btn("🛠 Order a Bot", "orderbot", "primary")])
    rows.append([url_btn("👨‍💻 Contact Developer", store_config.DEVELOPER_URL, "danger")])
    return InlineKeyboardMarkup(rows)


async def build_bot_keyboard(bot: dict) -> InlineKeyboardMarkup:
    """Subscription plans of ONE bot:  ₹50/$0.5 — One Week ... + Back to Home."""
    products = await models.get_bot_products(bot["key"])
    stock = await models.get_stock_counts()
    rows = []
    for p in products[:MAX_PRODUCT_BUTTONS]:
        in_stock = stock.get(p["id"], 0) > 0
        icon = "💎" if in_stock else emoji_config.placeholder_of(emoji_config.OUT_OF_STOCK_EMOJI, "🔴")
        rows.append([btn(f"{icon} {texts.plan_button_label(p)}",
                         f"prod_{p['id']}" if in_stock else "noop", "success" if in_stock else "danger")])
    rows.append([btn("🔙 Back to Home", "menu_main", "danger")])
    return InlineKeyboardMarkup(rows)


async def bot_screen_content(bot: dict):
    text = texts.bot_screen_text(bot)
    if not await models.get_bot_products(bot["key"]):
        text += texts.NO_PRODUCTS_TEXT
    return text, await build_bot_keyboard(bot)


async def send_bot_screen(bot_api, chat_id: int, bot: dict) -> None:
    """The cart of one bot as a NEW message (deep link /start <key>, Back from the plan screen)."""
    text, markup = await bot_screen_content(bot)
    await bot_api.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup,
                               disable_web_page_preview=True)


async def bot_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`bot_{key}` — a bot button: details + Available Subscriptions."""
    query = update.callback_query
    bot = store_config.get_bot(query.data.split("_", 1)[1])
    if not bot:
        await query.answer("This option is no longer available.", show_alert=True)
        return
    await query.answer()
    text, markup = await bot_screen_content(bot)
    try:
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=markup,
                                      disable_web_page_preview=True)
    except TelegramError:
        # photo message (payment page / media) or unchanged -> send a fresh screen
        try:
            await query.message.delete()
        except TelegramError:
            pass
        await context.bot.send_message(query.message.chat_id, text, parse_mode="HTML",
                                       reply_markup=markup, disable_web_page_preview=True)


async def orderbot_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`orderbot` — Order a Bot: message + Contact BusinessID."""
    query = update.callback_query
    await query.answer()
    markup = InlineKeyboardMarkup([
        [url_btn("💼 Contact BusinessID", store_config.BUSINESS_ID_URL, "success")],
        [btn("🔙 Back to Home", "menu_main", "danger")],
    ])
    try:
        await query.edit_message_text(texts.ORDER_BOT_TEXT, parse_mode="HTML", reply_markup=markup)
    except TelegramError:
        try:
            await query.message.delete()
        except TelegramError:
            pass
        await context.bot.send_message(query.message.chat_id, texts.ORDER_BOT_TEXT,
                                       parse_mode="HTML", reply_markup=markup)


# ── Buy Multiple Together: choose Double / Triple / 5 Order / All Select ────

def plan_menu_text(add_more: bool) -> str:
    if add_more:
        return ("➕ <b>Add more products</b>\n\n"
                "The product you were buying will stay selected — you can change it on the next screen.\n"
                "Choose your order type 👇")
    return ("🛒 <b>Buy Multiple Together</b>\n\n"
            "Buy more products together and get a <b>special price</b> 🎁\n"
            "Choose your order type 👇")


async def build_plan_keyboard(with_single: bool) -> InlineKeyboardMarkup:
    plans = await models.get_plans()
    available = len(await models.get_available_products())

    rows = []
    for plan in plans:
        if plan["key"] == "single" and not with_single:
            continue
        if plan["key"] == "single":
            label = f"{plan['emoji']} {plan['label']} — Any 1 product"
        elif plan["max"] is None:
            label = f"{plan['emoji']} {plan['label']} — All {available} for {CURRENCY_SYMBOL}{texts.fmt_price(plan['price'])}"
        else:
            label = f"{plan['emoji']} {plan['label']} — Any {plan['max']} for {CURRENCY_SYMBOL}{texts.fmt_price(plan['price'])}"
        rows.append([btn(label, f"plan_{plan['key']}")])
    rows.append([btn("🔙 Back", "menu_main")])
    return InlineKeyboardMarkup(rows)


async def show_plan_menu(query, with_single: bool, add_more: bool) -> None:
    """Edit the current (text) message into the plan menu."""
    await query.edit_message_text(
        plan_menu_text(add_more), parse_mode="HTML",
        reply_markup=await build_plan_keyboard(with_single),
    )


async def send_plan_menu(bot, chat_id: int, with_single: bool, add_more: bool) -> None:
    await bot.send_message(
        chat_id, plan_menu_text(add_more), parse_mode="HTML",
        reply_markup=await build_plan_keyboard(with_single),
    )


async def multi_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`multi` — 🛒 Buy Multiple Together."""
    query = update.callback_query
    await query.answer()
    await models.reset_selection(update.effective_user.id, carry=[], with_single=False)
    await show_plan_menu(query, with_single=False, add_more=False)


async def _menu_text() -> str:
    return texts.welcome_text()


async def send_welcome(bot, chat_id: int) -> None:
    """Send the welcome text + the bot buttons. Used by /start, Cancel and Back."""
    await bot.send_message(
        chat_id=chat_id,
        text=await _menu_text(),
        parse_mode="HTML",
        reply_markup=await build_main_keyboard(),
        disable_web_page_preview=True,
    )


def build_reply_keyboard() -> ReplyKeyboardMarkup:
    """The 4 buttons at the bottom of the chat (they type the command for the user)."""
    return ReplyKeyboardMarkup(
        [[texts.BTN_PRODUCTS, texts.BTN_ORDERS], [texts.BTN_HELP, texts.BTN_SUPPORT]],
        resize_keyboard=True, is_persistent=True,
    )


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    # Images / videos first (store_config.START_MEDIA), then the menu text
    await media.send_media(context.bot, update.effective_chat.id, store_config.START_MEDIA, tag="start")
    if user:
        await userstore.track(user)
        # The bottom menu keyboard is sent once per user (Telegram keeps it afterwards)
        if await userstore.claim_keyboard(user.id):
            await context.bot.send_message(
                update.effective_chat.id, texts.MENU_READY_TEXT, parse_mode="HTML",
                reply_markup=build_reply_keyboard(),
            )
    # Deep link  t.me/Nawaab_PremiumBot?start=nawaab  -> the cart of that bot opens directly
    args = getattr(context, "args", None) or []
    linked_bot = store_config.get_bot(args[0]) if args else None
    if linked_bot:
        await send_bot_screen(context.bot, update.effective_chat.id, linked_bot)
        return
    await send_welcome(context.bot, update.effective_chat.id)


async def menu_button_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Taps on the bottom keyboard run the matching command."""
    from handlers import orders   # local import (avoids a circular import)
    label = (update.message.text or "").strip()
    if label in (texts.BTN_PRODUCTS, texts.LEGACY_BTN_PRODUCTS):
        await start_command(update, context)
    elif label == texts.BTN_ORDERS:
        await orders.my_orders_command(update, context)
    elif label == texts.BTN_HELP:
        await help_command(update, context)
    elif label == texts.BTN_SUPPORT:
        await support_command(update, context)


async def support_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(texts.support_text(), parse_mode="HTML")


async def main_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`menu_main` (and the old Browse / platform buttons) -> show the product list."""
    query = update.callback_query
    await query.answer()
    try:
        await query.edit_message_text(
            await _menu_text(), parse_mode="HTML",
            reply_markup=await build_main_keyboard(), disable_web_page_preview=True,
        )
    except TelegramError:
        # The message was a photo (payment page) or is unchanged -> send a fresh menu
        try:
            await query.message.delete()
        except TelegramError:
            pass
        await send_welcome(context.bot, query.message.chat_id)


async def support_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        texts.support_text(), parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[btn("🔙 Back to Menu", "menu_main")]]),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        texts.help_text(), parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([[btn("💎 Browse Subscriptions", "menu_main", "success")]]),
    )


async def howtobuy_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`howtobuy` — the ❓ How to Buy button runs the existing /help command."""
    await update.callback_query.answer()
    await help_command(update, context)


async def noop_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.callback_query.answer("⚠️ This plan is not available right now. Please contact support.", show_alert=True)


async def expired_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Catch-all for buttons from very old messages."""
    query = update.callback_query
    await query.answer("This button has expired. Please send /start again.", show_alert=True)
