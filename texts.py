"""
All customer-facing text lives here (pure English) so it is easy to edit.

Fancy fonts:   mb("text") -> 𝐛𝐨𝐥𝐝      mono("text") -> 𝚖𝚘𝚗𝚘
Every text is sent with parse_mode="HTML", so anything dynamic goes through esc().
"""

import html
from datetime import datetime, timedelta, timezone

from config import CURRENCY_SYMBOL, SUPPORT_USERNAME, USD_RATE
import plans as plans_mod

IST = timezone(timedelta(hours=5, minutes=30))


# ── Fancy-font helpers ───────────────────────────────────────────────────────

def _convert(s: str, upper: int, lower: int, digit: int) -> str:
    out = []
    for ch in s:
        if "A" <= ch <= "Z":
            out.append(chr(upper + ord(ch) - ord("A")))
        elif "a" <= ch <= "z":
            out.append(chr(lower + ord(ch) - ord("a")))
        elif "0" <= ch <= "9":
            out.append(chr(digit + ord(ch) - ord("0")))
        else:
            out.append(ch)
    return "".join(out)


def mb(s: str) -> str:
    """Mathematical bold:  Hello 12 -> 𝐇𝐞𝐥𝐥𝐨 𝟏𝟐"""
    return _convert(s, 0x1D400, 0x1D41A, 0x1D7CE)


def mono(s: str) -> str:
    """Monospace letters:  Hello 12 -> 𝙷𝚎𝚕𝚕𝚘 𝟷𝟸"""
    return _convert(s, 0x1D670, 0x1D68A, 0x1D7F6)


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=False)


def fmt_price(price) -> str:
    """80.0 -> '80', 99.5 -> '99.50'"""
    try:
        p = float(price)
    except (TypeError, ValueError):
        return esc(price)
    return str(int(p)) if p == int(p) else f"{p:.2f}"


def money(price) -> str:
    return f"{CURRENCY_SYMBOL}{fmt_price(price)}"


def fmt_time(dt) -> str:
    """UTC datetime from MongoDB -> '01 Dec 2026, 09:39 PM IST'"""
    if not dt:
        return "-"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")


# ── Status helpers ───────────────────────────────────────────────────────────

STATUS_EMOJI = {
    "DRAFT": "📝", "AWAIT_UTR": "🕓", "AWAIT_SS": "🕓", "PENDING": "⏳",
    "APPROVED": "✅", "DELIVERED": "📬", "REJECTED": "❌", "CANCELLED": "🚫",
}

STATUS_LABEL = {
    "DRAFT": "Payment not submitted", "AWAIT_UTR": "Waiting for UTR",
    "AWAIT_SS": "Waiting for screenshot", "PENDING": "Pending (owner review)",
    "APPROVED": "Approved (order will be sent)", "DELIVERED": "Order Approved & delivered",
    "REJECTED": "Order is Rejected", "CANCELLED": "Order is Cancelled",
}


def status_icon(status: str) -> str:
    return STATUS_EMOJI.get((status or "").upper(), "❓")


def auto_verify_line(order: dict) -> str:
    return "Auto Verify: Yes ✅" if order.get("auto_verified") else "Auto Verify: No ❌"


# ──/start ───────────────────────────────────────────────────────────────────

def welcome_text() -> str:
    """/start message: promotion + welcome + 'Available bots'."""
    return (
        "╭━🔵🔵🔵🔵🔵🔵🔵🔵━╮\n"
        "💎 " + mb("WELCOME TO NAWAAB PREMIUM") + " 💎\n"
        "╰━🔵🔵🔵🔵🔵🔵🔵🔵━╯\n\n"

        + mb("Your one-stop shop for Premium Subscriptions of our Telegram bots.") + "\n\n"

        + "🚀 " + mb("UNLIMITED ACCESS & ADVANCED FEATURES") + "\n"
        + "⚡ " + mb("INSTANT PREMIUM ACTIVATION") + "\n"
        + "💳 " + mb("SIMPLE & SECURE UPI / QR PAYMENTS") + "\n"
        + "🤖 " + mb("Automatic Payment Process By Ai") + "\n"
        + "🤝 " + mb("DEDICATED CUSTOMER SUPPORT") + "\n\n"

        + "🔵🔵🔵🔵🔵🔵🔵🔵🔵🔵\n\n"

        + "🔥 " + mb("Want to buy a Premium Subscription?") + "\n"
        + "👇 " + mb("Select your bot below") + "\n\n"

        + "🛟 " + mb("SUPPORT") + " : "
        + "✔️ " + esc(SUPPORT_USERNAME) + "\n\n"

        + mb("Thank you for choosing us") + "💖!\n\n"
        + "<b>Available bots 👇:</b>"
    )


def bot_screen_text(bot: dict) -> str:
    """Details of one bot + 'Available Subscriptions'. Opened by the bot button or by the deep link."""
    benefits = "\n".join(esc(line) for line in bot.get("benefits", []))
    return (
        f"{bot.get('emoji', '🤖')} <b>Bot name:</b> {esc(bot['name'])}\n"
        f"🔗 <b>Bot username:</b> @{esc(bot['username'])}\n"
        "📌 <b>Condition:</b> Buying a Premium Subscription\n"
        "\n"
        "<blockquote><b>✨ Why Go Premium?</b>\n"
        f"{benefits}</blockquote>\n"
        "\n"
        "⚡ <b>Pay once, premium is activated instantly after verification.</b>\n"
        "\n"
        "<b>Available Subscriptions 👇:</b>"
    )


def plan_short_name(product: dict) -> str:
    """'Nawaab Save Restriction Bot — One Week' -> 'One Week' (the part after the last ' — ')."""
    name = str(product.get("name") or "")
    return name.split(" \u2014 ")[-1].strip() or name


def usd_text(price) -> str:
    try:
        return f"{float(price) / USD_RATE:g}"
    except (TypeError, ValueError, ZeroDivisionError):
        return "0"


def plan_button_label(product: dict) -> str:
    """₹50/$0.5 — One Week"""
    return f"{money(product['price'])}/${usd_text(product['price'])} \u2014 {plan_short_name(product)}"


ORDER_BOT_TEXT = (
    "🤖 <b>Order Your Own Custom Bot</b>\n"
    "\n"
    "Want a Telegram bot made just for you? We build it for you 🛠\n"
    "\n"
    "<blockquote><b>Message our BusinessID and tell us:</b>\n"
    "• 💡 What kind of bot you need\n"
    "• ⚙️ The features you want\n"
    "• 💰 Your budget</blockquote>\n"
    "\n"
    "📩 <b>Tap Contact BusinessID below to place your order 👇</b>"
)


NO_PRODUCTS_TEXT = "\n\n🛒 No subscriptions are available right now. Please check back soon 🔜!"


# ── Payment page (caption under the QR image) ────────────────────────────────────────────────────────────────────────────

KEY_CHUNK = 3000  # max characters (after HTML escaping) of a key inside ONE message


def key_chunks(key, limit: int = KEY_CHUNK) -> list:
    """Split a (possibly very long) key into HTML-escaped pieces that fit a Telegram message.
    Blank lines / spaces are kept as they are."""
    text = str(key if key is not None else "")
    if len(esc(text)) <= limit:
        return [esc(text)]
    chunks, cur, size = [], [], 0

    def flush():
        nonlocal cur, size
        if cur:
            chunks.append("\n".join(cur))
            cur, size = [], 0

    for line in text.split("\n"):
        e = esc(line)
        while len(e) > limit:                      # one giant line: cut it
            part, rest, n = [], list(line), 0
            piece = ""
            for ch in line:
                ech = esc(ch)
                if n + len(ech) > limit:
                    break
                piece += ch
                n += len(ech)
            flush()
            chunks.append(esc(piece))
            line = line[len(piece):]
            e = esc(line)
        if cur and size + len(e) + 1 > limit:
            flush()
        cur.append(e)
        size += len(e) + 1
    flush()
    return chunks or [""]


def short_key(key, n: int = 300) -> str:
    """Short preview of a (maybe very long) key for owner notifications."""
    key = str(key or "")
    return key if len(key) <= n else key[:n] + "… (truncated)"


def items_lines(order: dict, with_keys: bool = False, only_with_keys: bool = False) -> list:
    """
    Product lines (HTML).  One product :  Product Name: X / Product id: Y
    More than one          :  1st-Product Name: X / 1st-Product id: Y / 2nd-Product Name: ...
    """
    items = plans_mod.order_items(order)
    multi = len(items) > 1
    lines = []
    for i, it in enumerate(items, start=1):
        if only_with_keys and not it.get("key"):
            continue
        prefix = f"{plans_mod.ordinal(i)}-" if multi else ""
        lines.append(f"{prefix}Product Name: <b>{esc(it.get('product_name'))}</b>")
        lines.append(f"{prefix}Product id: <code>{esc(it.get('product_code') or it.get('product_id'))}</code>")
        if with_keys and it.get("key"):
            lines.append("🔑 <b>Here is Your reward:</b>")
            for piece in key_chunks(it["key"]):
                lines.append(f"<code>{piece}</code>")
        if multi:
            lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def products_summary(order: dict) -> str:
    """One short line for messages that don't need the full list."""
    items = plans_mod.order_items(order)
    if len(items) == 1:
        return f"📦 Product: <b>{esc(items[0].get('product_name'))}</b>"
    return f"📦 Order: <b>{esc(order.get('plan_label') or 'Multiple order')}</b> — {len(items)} products"


def coupon_header(order: dict) -> str:
    """Top lines of the payment page when a coupon was applied (empty string otherwise)."""
    c = order.get("coupon")
    if not c:
        return ""
    return (
        f"🏷️ <b>Coupon Code ({esc(c.get('code'))}) Applied</b>\n"
        f"🎁 Discount You Get: <b>{esc(c.get('label'))}</b> "
        f"(You saved: <b>{money(c.get('discount_amount', 0))}</b>)\n"
        "\n"
    )


def payment_caption(order: dict, upi_id: str):
    """
    Caption under the QR image. Returns (caption, extra_lines).
    `extra_lines` is None normally; if the product list is too long for a photo
    caption (Telegram limit 1024) it holds the full list, to be sent as separate messages.
    """
    price = fmt_price(order["total_price"])
    items = plans_mod.order_items(order)
    if len(items) == 1:
        header = f"{mb(items[0].get('product_name') or '')} {mb('AT')} ₹{mb(price)}/-"
    else:
        header = f"{mb((order.get('plan_label') or 'MULTI ORDER').upper())} {mb('AT')} ₹{mb(price)}/-"

    def build(product_part: str) -> str:
        return (
            f"{coupon_header(order)}{header}\n"
            "\n"
            f"{product_part}\n"
            f"Order id: <code>{esc(order['order_code'])}</code>\n"
            "\n"
            f"!!{mono('PAYMENT DETAILS')}!!\n"
            "\n"
            f"💰{mono('PRICE')}: ₹{price}\n"
            f"🏦 {mono('UPI ID')}: <code>{esc(upi_id)}</code>\n"
            "\n"
            f"📌 {mono('AFTER COMPLETE PAYMENT')} → {mono('TAP')} “{mono('I HAVE PAID')}” → "
            f"{mono('SEND YOUR')} UTR ID/ transaction id {mono('THEN SEND PAYMENT SCREENSHOT')} ✅\n"
            "\n"
            f"{mono('YOUR ORDER WILL BE DELIVERED INSTANTLY')}\n"
            f"🎁 {mono('LIFETIME ACCESS')}\n"
            f"🚫 {mono('NO EXTRA CHARGES')}"
        )

    lines = items_lines(order)
    caption = build("\n".join(lines))
    if len(caption) <= 1000:
        return caption, None
    short = f"📦 <b>{len(items)} products selected</b> (full list is sent below)"
    return build(short), lines


# ── Purchase flow messages ───────────────────────────────────────────────────

def utr_prompt(order: dict) -> str:
    return (
        "🔢 <b>Step 1/2 — Send your UTR / Transaction ID</b>\n"
        "\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"💰 Amount: <b>{money(order['total_price'])}</b>\n"
        "\n"
        "Send the <b>12-digit UTR number</b> of your payment:\n"
        "•🌎 PhonePe → <b>UTR</b>\n"
        "•💸 Google Pay → <b>UPI transaction ID</b>\n"
        "•❤️ Paytm → <b>UPI Ref No.</b>\n"
        "\n"
        "Example: <code>412345678901</code>"
    )


def utr_bad_format(errors: int) -> str:
    return (
        "⚠️ <b>That doesn't look like a valid UTR.</b>\n"
        "\n"
        "A UTR is a <b>12-digit number</b> (example: <code>412345678901</code>).\n"
        "✔️ Please open your payment app, copy the UTR / UPI reference number and send it again.\n"
        f"<i>(Invalid entries: {errors}/3)</i>"
    )


def verifying_text() -> str:
    return "🔍 <b>Verifying your payment automatically…</b>\nPlease wait a few seconds ⏳"


def verify_failed_retry(attempt: int, max_attempts: int, reason: str) -> str:
    return (
        "Auto Verify: No ❌\n"
        "\n"
        f"{esc(reason)}\n"
        "\n"
        f"Attempt <b>{attempt}/{max_attempts}</b>. Please double-check the UTR and send it again🗿.\n"
        "<i>If you paid just now, wait about 30 seconds before retrying.</i>"
    )


def ask_screenshot(auto_ok: bool, note: str = "") -> str:
    if auto_ok:
        head = (
            "Auto Verify: Yes ✅\n"
            "\n"
            "✅ <b>Your payment was verified automatically!</b>\n"
        )
    else:
        head = (
            "Auto Verify: No ❌\n"
            "\n"
            f"{esc(note) + chr(10) if note else ''}"
            "🙂 Don't Worry, Your payment will be checked <b>manually by the owner</b>.\n"
        )
    return (
        head
        + "\n📸 <b>Step 2/2 — Send your payment screenshot</b>\n"
        "✅ Send it as a <b>image(Screenshot)</b> only."
    )


ONLY_IMAGE_TEXT = (
    "❌ <b>Please send only an image</b> (photo / screenshot).\n"
    "Text, videos, stickers and other files are not accepted here."
)

NEED_UTR_FIRST_TEXT = "🔢 Please send your <b>UTR / Transaction ID</b> as a text message first then Payment Screenshot Okay."


def manual_pending_user(order: dict) -> str:
    return (
        "Auto Verify: No ❌\n"
        "\n"
        "⏳ <b>Actually Now i Sent to the owner for manual approval</b>\n"
        "\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"{products_summary(order)}\n"
        f"💰 Amount: <b>{money(order['total_price'])}</b>\n"
        f"🔢 UTR: <code>{esc(order.get('utr') or '-')}</code>\n"
        "\n"
        "✅ Please wait — you will get the owner's response here soon🥰."
    )


def _delivery_head(order: dict, source: str, reapproved: bool = False) -> str:
    if source == "auto":
        return auto_verify_line(order) + "\n\n✅ <b>Payment verified automatically!</b>"
    return (
        auto_verify_line(order) + "\n"
        "Owner Response: Approved ✅"
        + (" <i>(after re-review)</i>" if reapproved else "")
    )


def delivered_messages(order: dict, source: str, reapproved: bool = False,
                       only_indexes=None) -> list:
    """
    Message(s) that deliver the key(s) of an order. Returns a list of strings
    (a big order is split into several messages).

    only_indexes = positions (0-based) of the items delivered NOW (None = all with a key).
    """
    items = plans_mod.order_items(order)
    head = _delivery_head(order, source, reapproved)

    # ── single product: the classic message
    if len(items) == 1:
        pieces = key_chunks(items[0].get("key"))
        top = (
            f"{head}\n"
            "\n"
            "📬 <b>Order Delivered!</b>\n"
            f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
            f"📦 Product: <b>{esc(items[0].get('product_name'))}</b>\n"
            "\n"
            "🔑 <b>Here is Your reward 👇:</b>"
        )
        # The reward itself comes in the NEXT message(s), exactly as the owner saved it
        # (plain text - no code box, nothing added) so its emojis show as Premium emojis.
        return [top] + [pc for pc in pieces if pc.strip()]

    # ── several products
    complete = all(it.get("key") for it in items)
    title = "📬 <b>Order Delivered!</b>" if complete else "📬 <b>Part of your order is delivered!</b>"
    blocks = []
    for i, it in enumerate(items, start=1):
        if not it.get("key"):
            continue
        if only_indexes is not None and (i - 1) not in only_indexes:
            continue
        pieces = key_chunks(it["key"])
        blocks.append(
            f"{plans_mod.ordinal(i)}-Product Name: <b>{esc(it.get('product_name'))}</b>\n"
            f"{plans_mod.ordinal(i)}-Product id: <code>{esc(it.get('product_code') or it.get('product_id'))}</code>\n"
            "🔑 <b>Here is Your reward:</b>\n"
            f"<code>{pieces[0]}</code>\n"
        )
        for pc in pieces[1:]:
            blocks.append(f"<code>{pc}</code>\n")
    intro = (
        f"{head}\n\n{title}\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"🎁 {esc(order.get('plan_label') or 'Multiple order')} — {len(items)} products\n"
    )
    outro = "<i>Tap the Link to copy it. Enjoy! 🎉</i>"
    if not complete:
        missing = sum(1 for it in items if not it.get("key"))
        outro = f"⏳ <b>{missing}</b> more product(s) will be sent to you shortly.\n" + outro

    parts = plans_mod.chunk_lines(blocks, limit=3300) or [""]
    messages = []
    for idx, part in enumerate(parts):
        text = (intro + "\n" if idx == 0 else f"🆔 Order ID: <code>{esc(order['order_code'])}</code> (continued)\n\n") + part
        if idx == len(parts) - 1:
            text += "\n" + outro
        messages.append(text)
    return messages


def delivered_user(order: dict, key: str, source: str, reapproved: bool = False) -> str:
    """Single-product delivery text (kept for compatibility)."""
    order = dict(order)
    order["items"] = [dict(plans_mod.order_items(order)[0], key=key)]
    return delivered_messages(order, source, reapproved)[0]


def approved_no_stock_user(order: dict, source: str) -> str:
    if source == "auto":
        head = auto_verify_line(order) + "\n\n✅ <b>Payment verified automatically!</b>"
    else:
        head = auto_verify_line(order) + "\nOwner Response: Approved ✅"
    return (
        f"{head}\n"
        "\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"{products_summary(order)}\n"
        "\n"
        "🎉 Your payment is confirmed. Your Order is being prepared and will be sent to you shortly."
    )


def rejected_user(order: dict) -> str:
    return (
        f"{auto_verify_line(order)}\n"
        "Owner Response: Rejected ❌\n"
        "\n"
        f"🆔 Order ID: <code>{esc(order['order_code'])}</code>\n"
        f"{products_summary(order)}\n"
        "\n"
        "🙂 Your payment could not be verified, so this order was rejected.\n"
        f"If you believe this is a mistake, contact support: {esc(SUPPORT_USERNAME)}"
    )


# ── Help ─────────────────────────────────────────────────────────────────────

def help_text() -> str:
    return (
        "📖 <b>How to buy — step by step</b>\n"
        "\n"
        "1️⃣ 💎 <b>Select your bot & plan</b> — send /start, tap your bot (e.g. Nawaab Save Restriction Bot) and choose "
        "the subscription: One Week / One Month / Three Month.\n"
        "\n"
        "2️⃣ 💳 <b>Pay</b> — scan the QR code or copy the UPI ID shown on the payment page and pay the exact amount.\n"
        "\n"
        "3️⃣ ✅ Tap <b>“I Have Paid”</b>.\n"
        "\n"
        "4️⃣ <b>🆔 Send your UTR / Transaction ID</b> — the 12-digit reference number from the Payment App.\n"
        "\n"
        "5️⃣ 🤖 <b>Auto verification</b> — the Bot checks your payment automatically.\n"
        "\n"
        "6️⃣ 📸 <b>Send your payment Image/Screenshot Only one.</b> \n"
        "\n"
        "7️⃣ 🔔 <b>Bot response</b>\n"
        "   • <b>Auto Verify: Yes ✅</b> — order approved instantly and your reward is delivered here.\n"
        "   • <b>Auto Verify: No ❌</b> — your order goes to the owner for manual approval. You will receive the owner's response here:\n"
        "      ✅ Approved → reward delivered\n"
        "      ❌ Rejected → order closed\n"
        "\n"
        "8️⃣ 🎁 <b>Get your premium</b> — your subscription details arrive in this chat. You can see it again anytime in <b>My Orders</b>.\n"
        "\n"
        "🔵🔵🔵🔵🔵🔵🔵🔵🔵🔵🔵🔵\n"
        "🆔 Every order has a unique <b>Order ID</b> Keep it for Support.\n"
        "🚫 Tap <b>“Cancel”</b> on the payment page to cancel before you pay.\n"
        "📦 /myorders — your order history\n"
        f"💬 Support: {esc(SUPPORT_USERNAME)}"
    )


# Edit this line to change the message shown on the Support button / menu button:
SUPPORT_MESSAGE = "Support message Here"

# Bottom menu keyboard (the 4 buttons next to the message box)
BTN_PRODUCTS = "💎 Subscriptions"
LEGACY_BTN_PRODUCTS = "🛍️ Products"      # keyboards sent by the old bot version
BTN_ORDERS = "📦 My Orders"
BTN_HELP = "❓ Help"
BTN_SUPPORT = "💬 Support"
MENU_BUTTONS = (BTN_PRODUCTS, LEGACY_BTN_PRODUCTS, BTN_ORDERS, BTN_HELP, BTN_SUPPORT)

MENU_READY_TEXT = "✅ <b>Menu ready!</b> Use the buttons below anytime 👇"


def support_text() -> str:
    return (
        "💬 <b>Support</b>\n"
        "\n"
        f"{esc(SUPPORT_MESSAGE)}\n"
        "\n"
        f"📩 Support ID: {esc(SUPPORT_USERNAME)}\n"
        "🆔 Please include your <b>Order ID</b> when you message us.\n"
        "\n"
        "We typically respond within a few hours. 🙏"
    )


def admin_help_text() -> str:
    return (
        "🛠 <b>Owner commands</b>\n"
        "\n"
        "<b>😂 Users & broadcast</b>\n"
        "• <code>/users</code> — how many users the bot has\n"
        "• <code>/broadcast text</code> — message ALL users. You can also <b>reply</b> to any message "
        "(photo, video, file, sticker…) with <code>/broadcast</code>, or send media with the caption "
        "<code>/broadcast your caption</code>. A preview + confirmation comes first.\n"
        "\n"
        "<b>📦 Orders</b>\n"
        "• <code>/status ORDER_ID</code> — see if an order is pending / approved / rejected\n"
        "• <code>/approval ORDER_ID</code> — final decision on a PENDING or REJECTED order "
        "(asks confirmation, works only once)\n"
        "• <code>/orders</code> — list orders waiting for manual approval\n"
        "• <code>/stats</code> — sales dashboard\n"
        "• <code>/sendkey ORDER_ID KEY</code> — send a key manually\n"
        "\n"
        "<b>💎 Subscriptions (products)</b>\n"
        "• Plans 1-3 = Nawaab Save Restriction Bot (₹50 / ₹150 / ₹300), plans 4-6 = TG to YT Uploader Bot (₹50 / ₹150 / ₹300)\n"
        "• <code>/Addproduct Plan Name | Price | Description | botkey</code> — add a plan (botkey: nawaab / tgtoyt)\n"
        "   Example: <code>/Addproduct Nawaab Save Restriction Bot — One Year | 999 | One Year | nawaab</code>\n"
        "• <code>/setbot PRODUCT_ID botkey</code> — move a plan under a bot\n"
        "• <code>/restoreproduct PRODUCT_ID</code> — bring back a removed plan (same number, price, key)\n"
        "• <code>/addkeys PRODUCT_ID</code> — then send the key — text (long / blank lines OK), photo, video, file, audio… ONE message. The key is <b>unlimited</b>: any number of customers can buy it until you /RemoveProduct\n"
        "• <code>/RemoveProduct PRODUCT_ID</code> — remove a product (asks Yes/No)\n"
        "• <code>/Setprice PRODUCT_ID 99</code> — change price\n"
        "• <code>/Rename PRODUCT_ID New Name</code> — change name (button label = text after the last ' — ')\n"
        "\n"
        "• <code>/Setallprice 399</code> — set the same price for ALL products\n"
        "• <code>/Fillproducts 64</code> — create the missing Product-NN products up to 64 (price 399)\n"
        "\n"
        "<b>Plans (bundle prices)</b>\n"
        "• <code>/plans</code> — show the 5 plans and their prices\n"
        "• <code>/Setplanprice double 699</code> — keys: double, triple, five, all\n"
        "\n"
        "<b>🏷️ Coupons</b>\n"
        "• <code>/NCoupon 30% | 3day | 0</code> — new coupon: discount (<code>30%</code> or <code>₹30</code>) | validity (<code>30m</code>, <code>12h</code>, <code>3day</code>) | "
        "<code>0</code> = all products, or product IDs separated by commas. Optional 4th value = max users.\n"
        "   Example: <code>/NCoupon ₹30 | 1day | K7M2Q, P4X9B</code>\n"
        "• <code>/status COUPON_ID</code> — claimed users, expiry date & time (IST), status\n"
        "• <code>/remove COUPON_ID</code> — delete a coupon (asks confirmation)\n"
        "• <code>/coupons</code> — list coupons\n"
        "\n"
        "<b>💸 Payment settings (apply instantly everywhere)</b>\n"
        "• <code>/Nupi new@upi</code> — change UPI ID\n"
        "• <code>/Nqr https://…/qr.png</code> — change QR image (image link or web page; "
        "or reply to a photo with <code>/Nqr</code>)\n"
        "• <code>/Nqr reset</code> — go back to auto-generated QR\n"
        "\n"
        "• <code>/cancel</code> — cancel a pending add-keys / add-product step"
    )
