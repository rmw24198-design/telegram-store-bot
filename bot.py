import logging
import os
import re
import sys

# Ensure project root is on the path so handler imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from telegram import BotCommand, BotCommandScopeChat, Update
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    MessageHandler,
    TypeHandler,
    filters,
)

import premium_emoji
import texts
import userstore
import verifier
from config import BOT_TOKEN, ADMIN_CHAT_ID
from database import init_db, seed_data, migrate_data
from keep_alive import keep_alive

from handlers import admin, broadcast, browse, cart, orders, router, start
from handlers import coupon as coupon_h

# ── Logging ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)


# ── Post-init hook ───────────────────────────────────────────────────────────

async def post_shutdown(application: Application) -> None:
    await userstore.shutdown()      # last users_backup.json export


async def track_user(update: Update, context) -> None:
    """Runs for EVERY update: saves each user the first time we see him."""
    chat = update.effective_chat
    if chat and chat.type == "private":
        await userstore.track(update.effective_user)


async def post_init(application: Application) -> None:
    """Initialize the database, upgrade old data, publish the command menus."""
    await init_db()
    await seed_data()
    await migrate_data()
    await userstore.init()          # users: MongoDB + users_backup.json
    logger.info("Database initialized.")
    logger.info("Admin chat ID: %s | Auto-verify: %s", ADMIN_CHAT_ID, verifier.is_enabled())

    try:
        await application.bot.set_my_commands([
            BotCommand("start", "Open the store"),
            BotCommand("help", "How to buy"),
            BotCommand("myorders", "My orders"),
        ])
        await application.bot.set_my_commands(
            [
                BotCommand("start", "Open the store"),
                BotCommand("help", "How to buy"),
                BotCommand("myorders", "My orders"),
                BotCommand("adminhelp", "Owner commands"),
                BotCommand("orders", "Orders waiting for approval"),
                BotCommand("status", "Order status: /status ORDER_ID"),
                BotCommand("approval", "Final decision: /approval ORDER_ID"),
                BotCommand("stats", "Sales dashboard"),
                BotCommand("users", "How many users"),
                BotCommand("broadcast", "Message all users"),
                BotCommand("ncoupon", "New coupon: /NCoupon 30% | 3day | 0"),
                BotCommand("coupons", "List coupons"),
                BotCommand("remove", "Delete coupon: /remove COUPON_ID"),
            ],
            scope=BotCommandScopeChat(ADMIN_CHAT_ID),
        )
    except TelegramError as exc:  # the owner must have pressed /start once
        logger.warning("Could not set command menu: %s", exc)


# ── Main ────────────────────────────────────────────────────────────────────

def main() -> None:
    keep_alive()  # open the web port first so Render's port scan succeeds
    premium_emoji.install()   # Premium (custom) emoji support - safe fallback to normal emoji

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .concurrent_updates(True)   # auto-verification waits a few seconds; don't block other users
        .build()
    )

    private = filters.ChatType.PRIVATE

    # Save every user (group -1 runs before the normal handlers)
    application.add_handler(TypeHandler(Update, track_user), group=-1)

    # ── Customer commands ───────────────────────────────────────────────
    application.add_handler(CommandHandler("start", start.start_command, filters=private))
    application.add_handler(CommandHandler("help", start.help_command, filters=private))
    application.add_handler(CommandHandler("myorders", orders.my_orders_command, filters=private))

    # ── Owner commands (case-insensitive: /Nupi == /nupi) ───────────────
    application.add_handler(CommandHandler("adminhelp", _adminhelp, filters=private))
    application.add_handler(CommandHandler("status", coupon_h.status_command, filters=private))   # coupon ID -> coupon, else order
    application.add_handler(CommandHandler("approval", admin.approval_command, filters=private))
    application.add_handler(CommandHandler("orders", admin.pending_orders_command, filters=private))
    application.add_handler(CommandHandler("stats", admin.stats_command, filters=private))
    application.add_handler(CommandHandler("sendkey", admin.sendkey_command, filters=private))
    application.add_handler(CommandHandler("addkeys", admin.addkeys_command, filters=private))
    application.add_handler(CommandHandler("addproduct", admin.addproduct_command, filters=private))
    application.add_handler(CommandHandler("setbot", admin.setbot_command, filters=private))
    application.add_handler(CommandHandler("restoreproduct", admin.restoreproduct_command, filters=private))
    application.add_handler(CommandHandler("removeproduct", admin.removeproduct_command, filters=private))
    application.add_handler(CommandHandler("setprice", admin.setprice_command, filters=private))
    application.add_handler(CommandHandler("rename", admin.rename_command, filters=private))
    application.add_handler(CommandHandler("addcategory", admin.addcategory_command, filters=private))
    application.add_handler(CommandHandler("plans", admin.plans_command, filters=private))
    application.add_handler(CommandHandler("setplanprice", admin.setplanprice_command, filters=private))
    application.add_handler(CommandHandler("setallprice", admin.setallprice_command, filters=private))
    application.add_handler(CommandHandler("fillproducts", admin.fillproducts_command, filters=private))
    application.add_handler(CommandHandler("nupi", admin.nupi_command, filters=private))
    application.add_handler(CommandHandler("nqr", admin.nqr_command, filters=private))
    application.add_handler(CommandHandler("ncoupon", coupon_h.ncoupon_command, filters=private))
    application.add_handler(CommandHandler("coupons", coupon_h.coupons_command, filters=private))
    application.add_handler(CommandHandler(["remove", "removecoupon"], coupon_h.remove_command, filters=private))
    application.add_handler(CommandHandler("cancel", admin.cancel_command, filters=private))
    application.add_handler(CommandHandler("users", broadcast.users_command, filters=private))
    application.add_handler(CommandHandler("broadcast", broadcast.broadcast_command, filters=private))
    # media sent by the owner with the caption "/broadcast ..."
    application.add_handler(MessageHandler(
        private & filters.CaptionRegex(broadcast.CAPTION_CMD) & ~filters.TEXT, broadcast.broadcast_caption_handler))

    # ── Callback buttons ────────────────────────────────────────────────
    # Navigation (old Browse / platform / category buttons also open the product list)
    application.add_handler(CallbackQueryHandler(start.main_menu_callback,
                                                 pattern=r"^(menu_main|browse|platform_(android|ios)|cat_\d+)$"))
    application.add_handler(CallbackQueryHandler(start.bot_callback, pattern=r"^bot_[a-z0-9]+$"))     # a bot's plans
    application.add_handler(CallbackQueryHandler(start.orderbot_callback, pattern=r"^orderbot$"))    # Order a Bot
    application.add_handler(CallbackQueryHandler(start.support_callback, pattern=r"^support$"))
    application.add_handler(CallbackQueryHandler(start.howtobuy_callback, pattern=r"^howtobuy$"))
    application.add_handler(CallbackQueryHandler(start.noop_callback, pattern=r"^noop$"))

    # Single buy (tap a product) + Buy Multiple Together + Add More Products
    application.add_handler(CallbackQueryHandler(browse.product_callback, pattern=r"^prod_\d+$"))
    # Coupon step after tapping a product: Apply Coupon / Next / Back
    application.add_handler(CallbackQueryHandler(coupon_h.apply_callback, pattern=r"^cpa_\d+$"))
    application.add_handler(CallbackQueryHandler(coupon_h.next_plain_callback, pattern=r"^cpx_\d+$"))
    application.add_handler(CallbackQueryHandler(coupon_h.next_coupon_callback, pattern=r"^cpk_\d+_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(coupon_h.back_callback, pattern=r"^cpb_\d+$"))
    application.add_handler(CallbackQueryHandler(coupon_h.home_callback, pattern=r"^cph$"))
    application.add_handler(CallbackQueryHandler(start.multi_callback, pattern=r"^multi$"))
    application.add_handler(CallbackQueryHandler(browse.multiback_callback, pattern=r"^multiback$"))
    application.add_handler(CallbackQueryHandler(cart.addmore_callback, pattern=r"^addmore_[A-Za-z0-9]+$"))

    # Order type + product selection (✅ / ✖️ toggles)
    application.add_handler(CallbackQueryHandler(browse.plan_callback, pattern=r"^plan_[a-z]+$"))
    application.add_handler(CallbackQueryHandler(browse.toggle_callback, pattern=r"^sel_\d+$"))
    application.add_handler(CallbackQueryHandler(browse.select_all_callback, pattern=r"^selall$"))
    application.add_handler(CallbackQueryHandler(browse.clear_callback, pattern=r"^selclr$"))
    application.add_handler(CallbackQueryHandler(browse.next_callback, pattern=r"^selnext$"))

    # Purchase flow
    application.add_handler(CallbackQueryHandler(cart.paid_callback, pattern=r"^paid_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(cart.cancel_callback, pattern=r"^cancel_[A-Za-z0-9]+$"))

    # Orders
    application.add_handler(CallbackQueryHandler(orders.my_orders_callback, pattern=r"^myorders$"))
    application.add_handler(CallbackQueryHandler(orders.order_detail_callback, pattern=r"^order_[A-Za-z0-9]+$"))

    # Owner buttons
    application.add_handler(CallbackQueryHandler(admin.approve_callback, pattern=r"^approve_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(admin.reject_callback, pattern=r"^reject_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(admin.approval_confirm_callback, pattern=r"^apc_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(admin.reject_confirm_callback, pattern=r"^rjc_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(admin.remove_yes_callback, pattern=r"^rmy_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(admin.remove_no_callback, pattern=r"^rmn_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(coupon_h.remove_yes_callback, pattern=r"^cdy_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(coupon_h.remove_no_callback, pattern=r"^cdn_[A-Za-z0-9]+$"))
    application.add_handler(CallbackQueryHandler(broadcast.broadcast_confirm_callback, pattern=r"^bcy_[a-f0-9]+$"))
    application.add_handler(CallbackQueryHandler(broadcast.broadcast_cancel_callback, pattern=r"^bcn_[a-f0-9]+$"))

    # Anything else = a button from a very old message
    application.add_handler(CallbackQueryHandler(start.expired_callback))

    # ── Messages ────────────────────────────────────────────────────────
    # Bottom keyboard buttons (Products / My Orders / Help / Support)
    menu_regex = "^(" + "|".join(re.escape(label) for label in texts.MENU_BUTTONS) + ")$"
    application.add_handler(
        MessageHandler(private & filters.TEXT & filters.Regex(menu_regex), start.menu_button_router)
    )
    application.add_handler(
        MessageHandler(private & filters.TEXT & ~filters.COMMAND, router.text_router)
    )
    application.add_handler(
        MessageHandler(private & ~filters.TEXT & ~filters.COMMAND & ~filters.StatusUpdate.ALL,
                       router.media_router)
    )

    logger.info("🚀 Bot started! Press Ctrl+C to stop.")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


async def _adminhelp(update, context) -> None:
    import texts
    if update.effective_user.id != ADMIN_CHAT_ID:
        await admin._deny(update)
        return
    await update.message.reply_text(texts.admin_help_text(), parse_mode="HTML")


if __name__ == "__main__":
    main()
