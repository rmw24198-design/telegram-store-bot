"""
Store settings you edit by hand: button links + the images / videos the bot sends.

MEDIA RULES
-----------
* Replace every PLACEHOLDER_... text with a real link. Entries that still contain
  "PLACEHOLDER" are skipped automatically, so the bot works fine before you fill them in.
* You can add as many entries as you like (copy a line). Photos + videos are sent together
  as an album (10 per album); animations (gif) and documents are sent one by one.
* "type" = "photo" | "video" | "animation" | "document".  If you leave "type" out, it is guessed
  from the link ending (.jpg .png .webp = photo, .mp4 .mov .mkv .webm = video, .gif = animation).
* "url" can be a direct https link (video links must be a direct .mp4 file, up to 20 MB)
  OR a Telegram file_id (use this for big videos: send the video to your bot once, copy its file_id).
* Optional: add "caption": "text" (HTML allowed) to any entry.
"""

# ── Button links (main menu) ─────────────────────────────────────────────────
PAYMENT_PROOF_URL = "https://t.me/TeamNawaab"
ADMIN_CONTACT_URL = "https://t.me/NawaabContactBot"
BUSINESS_ID_URL = "https://t.me/Nawaab_BusinessID"    # "Order a Bot" -> Contact BusinessID
DEVELOPER_URL = "https://t.me/SmartBoy_ApnaMS"         # /start -> Contact Developer

# Bots that sell a Premium Subscription (1st = first button on /start ...).
#   key       = used in the deep link  https://t.me/Nawaab_PremiumBot?start=<key>  and in product["bot_key"]
#   Products 1-3 belong to the first bot, 4-6 to the second (see database.py seed). Use /setbot to regroup.
BOTS = [
    {
        "key": "nawaab",
        "button": "Nawaab Save Restriction Bot",
        "name": "Nawaab Save Restriction Bot",
        "username": "Nawaab_SaveRestrictionBot",
        "emoji": "🤖",
        "benefits": [
            "♾️ Unlimited Daily Downloads",
            "📂 Support for 4GB+ File Sizes",
            "⚡ Instant Processing (Zero Delay)",
            "🖼 Customizable Thumbnails",
            "📝 Personalized Captions",
            "🛂 24/7 Priority Support",
        ],
    },
    {
        "key": "tgtoyt",
        "button": "TG to YT Uploader Bot",
        "name": "TG to YT Uploader Bot",
        "username": "TGtoYT_UploaderBot",
        "emoji": "📺",
        "benefits": [
            "♾️ Unlimited Uploads (Free plan: 1 video / 24 hours)",
            "🔑 Upload to your own YouTube account",
            "⚡ Fast Download & Upload",
            "🔗 YouTube link sent right after the upload",
            "👑 Premium Badge",
            "🛂 24/7 Priority Support",
        ],
    },
]

# The old "Buy Multiple Together" cart makes no sense for subscriptions (code is kept, just hidden)
ALLOW_MULTI_BUY = False


def get_bot(key):
    """Bot config of a key (case-insensitive) or None."""
    key = (key or "").strip().lower()
    for item in BOTS:
        if item["key"] == key:
            return item
    return None

# ── Sent FIRST when a user sends /start (or taps the bottom "Products" button) ─
START_MEDIA = [
    {"type": "photo", "url": "PLACEHOLDER_START_PHOTO_URL"},
    {"type": "video", "url": "PLACEHOLDER_START_VIDEO_URL"},
]

# ── Sent FIRST when a user taps a product (before the "Are you sure?" screen) ─
# Used for products that have no media of their own below. Leave the placeholders = nothing is sent.
PRODUCT_MEDIA_DEFAULT = [
    {"type": "photo", "url": "PLACEHOLDER_ALL_PRODUCTS_PHOTO_URL"},
    {"type": "video", "url": "PLACEHOLDER_ALL_PRODUCTS_VIDEO_URL"},
]

# Media of ONE product. The key can be
#   * the product number / id          ->  1, 2, 3 ...  (Product-01 = 1)
#   * the product code (shown in the bot) ->  "K7M2Q"
#   * the exact product name           ->  "King Mod - 3 Day"
# Several images / videos per product are fine: just add more lines in its list.
PRODUCT_MEDIA = {
    1: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_1_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_1_VIDEO_URL_1"},
    ],
    2: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_2_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_2_VIDEO_URL_1"},
    ],
    3: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_3_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_3_VIDEO_URL_1"},
    ],
    4: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_4_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_4_VIDEO_URL_1"},
    ],
    5: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_5_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_5_VIDEO_URL_1"},
    ],
    6: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_6_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_6_VIDEO_URL_1"},
    ],
    7: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_7_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_7_VIDEO_URL_1"},
    ],
    8: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_8_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_8_VIDEO_URL_1"},
    ],
    9: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_9_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_9_VIDEO_URL_1"},
    ],
    10: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_10_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_10_VIDEO_URL_1"},
    ],
    11: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_11_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_11_VIDEO_URL_1"},
    ],
    12: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_12_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_12_VIDEO_URL_1"},
    ],
    13: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_13_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_13_VIDEO_URL_1"},
    ],
    14: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_14_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_14_VIDEO_URL_1"},
    ],
    15: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_15_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_15_VIDEO_URL_1"},
    ],
    16: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_16_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_16_VIDEO_URL_1"},
    ],
    17: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_17_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_17_VIDEO_URL_1"},
    ],
    18: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_18_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_18_VIDEO_URL_1"},
    ],
    19: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_19_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_19_VIDEO_URL_1"},
    ],
    20: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_20_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_20_VIDEO_URL_1"},
    ],
    21: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_21_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_21_VIDEO_URL_1"},
    ],
    22: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_22_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_22_VIDEO_URL_1"},
    ],
    23: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_23_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_23_VIDEO_URL_1"},
    ],
    24: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_24_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_24_VIDEO_URL_1"},
    ],
    25: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_25_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_25_VIDEO_URL_1"},
    ],
    26: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_26_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_26_VIDEO_URL_1"},
    ],
    27: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_27_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_27_VIDEO_URL_1"},
    ],
    28: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_28_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_28_VIDEO_URL_1"},
    ],
    29: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_29_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_29_VIDEO_URL_1"},
    ],
    30: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_30_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_30_VIDEO_URL_1"},
    ],
    31: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_31_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_31_VIDEO_URL_1"},
    ],
    32: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_32_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_32_VIDEO_URL_1"},
    ],
    33: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_33_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_33_VIDEO_URL_1"},
    ],
    34: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_34_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_34_VIDEO_URL_1"},
    ],
    35: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_35_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_35_VIDEO_URL_1"},
    ],
    36: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_36_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_36_VIDEO_URL_1"},
    ],
    37: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_37_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_37_VIDEO_URL_1"},
    ],
    38: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_38_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_38_VIDEO_URL_1"},
    ],
    39: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_39_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_39_VIDEO_URL_1"},
    ],
    40: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_40_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_40_VIDEO_URL_1"},
    ],
    41: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_41_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_41_VIDEO_URL_1"},
    ],
    42: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_42_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_42_VIDEO_URL_1"},
    ],
    43: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_43_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_43_VIDEO_URL_1"},
    ],
    44: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_44_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_44_VIDEO_URL_1"},
    ],
    45: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_45_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_45_VIDEO_URL_1"},
    ],
    46: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_46_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_46_VIDEO_URL_1"},
    ],
    47: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_47_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_47_VIDEO_URL_1"},
    ],
    48: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_48_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_48_VIDEO_URL_1"},
    ],
    49: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_49_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_49_VIDEO_URL_1"},
    ],
    50: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_50_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_50_VIDEO_URL_1"},
    ],
    51: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_51_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_51_VIDEO_URL_1"},
    ],
    52: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_52_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_52_VIDEO_URL_1"},
    ],
    53: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_53_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_53_VIDEO_URL_1"},
    ],
    54: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_54_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_54_VIDEO_URL_1"},
    ],
    55: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_55_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_55_VIDEO_URL_1"},
    ],
    56: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_56_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_56_VIDEO_URL_1"},
    ],
    57: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_57_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_57_VIDEO_URL_1"},
    ],
    58: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_58_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_58_VIDEO_URL_1"},
    ],
    59: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_59_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_59_VIDEO_URL_1"},
    ],
    60: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_60_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_60_VIDEO_URL_1"},
    ],
    61: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_61_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_61_VIDEO_URL_1"},
    ],
    62: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_62_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_62_VIDEO_URL_1"},
    ],
    63: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_63_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_63_VIDEO_URL_1"},
    ],
    64: [
        {"type": "photo", "url": "PLACEHOLDER_PRODUCT_64_PHOTO_URL_1"},
        {"type": "video", "url": "PLACEHOLDER_PRODUCT_64_VIDEO_URL_1"},
    ],
}
