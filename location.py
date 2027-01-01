
import os
import re
import json
import time
import base64
import zipfile
import tempfile
import asyncio
import threading
import urllib.request
import urllib.error
import stat
import secrets

from contextlib import contextmanager
from pathlib import PurePosixPath

import psycopg2
from psycopg2.extras import Json
from flask import Flask, jsonify

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

# ==================================================
# SETTINGS
# ==================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

GITHUB_OWNER = "pfk477ik-oss"
GITHUB_REPO = "kkvbot5"
GITHUB_BRANCH = "main"

DEVELOPER = "@o_i1v"
OWNER_ID = 7262235922

CHANNEL_USERNAME = "@Husseinv5"
CHANNEL_URL = "https://t.me/Husseinv5"

MAX_ZIP_SIZE = 15 * 1024 * 1024
MAX_TOTAL_SIZE = 25 * 1024 * 1024
MAX_FILES = 80

data_lock = threading.RLock()
publish_lock = threading.Lock()


# ==================================================
# DATABASE
# ==================================================

if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL غير موجود في إعدادات Environment في Render."
    )

if DATABASE_URL.upper().startswith("PGUSER="):
    raise RuntimeError(
        "قيمة DATABASE_URL غير صحيحة. "
        "ضع رابط PostgreSQL الكامل من Neon، وليس PGUSER."
    )


@contextmanager
def db_connect():
    conn = psycopg2.connect(
        DATABASE_URL,
        connect_timeout=15,
        sslmode="require",
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def default_data():
    return {
        "users": {},
        "vip": [],
        "published_sites": 0,
        "point_links": {},
    }


def init_database():
    with db_connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS bot_state (
                    id INTEGER PRIMARY KEY,
                    payload JSONB NOT NULL
                )
            """)

            cur.execute(
                "SELECT payload FROM bot_state WHERE id = 1"
            )
            row = cur.fetchone()

            if row is None:
                initial = default_data()

                if os.path.exists("data.json"):
                    with open(
                        "data.json",
                        "r",
                        encoding="utf-8",
                    ) as file:
                        old = json.load(file)

                    if isinstance(old, dict):
                        initial.update(old)

                initial.setdefault("users", {})
                initial.setdefault("vip", [])
                initial.setdefault("published_sites", 0)
                initial.setdefault("point_links", {})

                cur.execute(
                    """
                    INSERT INTO bot_state (id, payload)
                    VALUES (1, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (Json(initial),),
                )

    print("NEON DATABASE INITIALIZED")


def load_data():
    with db_connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT payload FROM bot_state WHERE id = 1"
            )
            row = cur.fetchone()

    if not row:
        raise RuntimeError(
            "بيانات البوت غير موجودة في Neon."
        )

    saved = row[0]

    if isinstance(saved, str):
        saved = json.loads(saved)

    saved.setdefault("users", {})
    saved.setdefault("vip", [])
    saved.setdefault("published_sites", 0)
    saved.setdefault("point_links", {})

    return saved


def save_data():
    with data_lock:
        with db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE bot_state
                    SET payload = %s
                    WHERE id = 1
                    """,
                    (Json(data),),
                )

                if cur.rowcount != 1:
                    raise RuntimeError(
                        "فشل حفظ البيانات في Neon."
                    )


init_database()
data = load_data()

print("NEON CONNECTION OK")
print(f"DATA LOADED | users={len(data['users'])}")


# ==================================================
# USER DATA
# ==================================================

def ensure_user(user_id):
    uid = str(user_id)

    with data_lock:
        if uid not in data["users"]:
            data["users"][uid] = {
                "points": 0,
                "referrals": [],
                "referred_by": None,
                "sites": 0,
            }
            save_data()

        user = data["users"][uid]

        user.setdefault("points", 0)
        user.setdefault("referrals", [])
        user.setdefault("referred_by", None)
        user.setdefault("sites", 0)

        return user


def get_points(user_id):
    with data_lock:
        return int(ensure_user(user_id)["points"])


def is_vip(user_id):
    with data_lock:
        return (
            int(user_id) == OWNER_ID
            or str(user_id) in [
                str(x) for x in data["vip"]
            ]
        )


def grant_points(user_id, amount, reason):
    amount = int(amount)

    if amount <= 0:
        raise ValueError("عدد النقاط غير صالح.")

    with data_lock:
        user = ensure_user(user_id)
        user["points"] = int(user["points"]) + amount
        save_data()

        print(
            f"POINT GRANTED | user={user_id} "
            f"reason={reason} added={amount}"
        )

        return int(user["points"])


def add_points(user_id, amount):
    return grant_points(
        user_id,
        amount,
        "ADMIN_MANUAL",
    )


def reserve_point(user_id):
    with data_lock:
        user = ensure_user(user_id)

        if int(user["points"]) < 1:
            return False

        user["points"] -= 1
        save_data()

        return True


def refund_point(user_id):
    return grant_points(
        user_id,
        1,
        "PUBLISH_FAILED_REFUND",
    )


# ==================================================
# SUBSCRIPTION
# ==================================================

def subscription_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📢 اشترك بالقناة",
                url=CHANNEL_URL,
            )
        ],
        [
            InlineKeyboardButton(
                "✅ تحققت من الاشتراك",
                callback_data="check_subscription",
            )
        ],
    ])


async def is_subscribed(user_id, bot):
    try:
        member = await bot.get_chat_member(
            chat_id=CHANNEL_USERNAME,
            user_id=user_id,
        )

        return (
            member.status in (
                "member",
                "administrator",
                "creator",
            )
            or (
                member.status == "restricted"
                and getattr(member, "is_member", False)
            )
        )

    except Exception as error:
        print(
            "SUBSCRIPTION ERROR:",
            repr(error),
        )
        return False


async def subscription_guard(update, context):
    user = update.effective_user

    if not user:
        return

    if (
        update.callback_query
        and update.callback_query.data == "check_subscription"
    ):
        return

    if await is_subscribed(user.id, context.bot):
        return

    if update.callback_query:
        await update.callback_query.answer(
            "اشترك بالقناة أولاً.",
            show_alert=True,
        )

        if update.callback_query.message:
            await update.callback_query.message.reply_text(
                "🔒 الاشتراك بالقناة إجباري.\n"
                "اشترك ثم اضغط تحقق.",
                reply_markup=subscription_keyboard(),
            )

    elif update.effective_message:
        await update.effective_message.reply_text(
            "🔒 يجب الاشتراك بالقناة أولاً.",
            reply_markup=subscription_keyboard(),
        )

    raise ApplicationHandlerStop


async def check_subscription_button(update, context):
    query = update.callback_query
    await query.answer()

    if await is_subscribed(
        query.from_user.id,
        context.bot,
    ):
        await query.message.reply_text(
            "✅ تم التحقق من اشتراكك!\n"
            "أرسل /start."
        )
    else:
        await query.message.reply_text(
            "❌ لم يتم العثور على اشتراكك.",
            reply_markup=subscription_keyboard(),
        )


# ==================================================
# KEYBOARDS
# ==================================================

def main_keyboard(user_id):
    rows = [
        [
            KeyboardButton("👥 دعوة صديق"),
            KeyboardButton("💰 نقاطي"),
        ],
        [
            KeyboardButton("ℹ️ المساعدة"),
        ],
    ]

    if int(user_id) == OWNER_ID:
        rows.append([
            KeyboardButton("🛠 لوحة التحكم")
        ])

    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True,
    )


def admin_keyboard():
    return ReplyKeyboardMarkup(
        [
            [
                KeyboardButton("📊 احصائيات"),
                KeyboardButton("🌐 المواقع المنشورة"),
            ],
            [
                KeyboardButton("♾️ نشر بدون نقاط"),
                KeyboardButton("➕ اضافة نقاط"),
            ],
            [
                KeyboardButton("♾️ اضافة شخص VIP"),
                KeyboardButton("❌ حذف VIP"),
            ],
            [
                KeyboardButton("🔗 روابط النقاط"),
            ],
            [
                KeyboardButton("🔙 القائمة الرئيسية"),
            ],
        ],
        resize_keyboard=True,
    )


# ==================================================
# REFERRALS
# ==================================================

async def process_referral(context, new_user_id, payload):
    if not payload.startswith("ref_"):
        return

    try:
        referrer_id = int(payload[4:])
    except ValueError:
        return

    if referrer_id == new_user_id:
        return

    with data_lock:
        new_user = ensure_user(new_user_id)

        if new_user.get("referred_by") is not None:
            return

        if str(referrer_id) not in data["users"]:
            return

        referrer = ensure_user(referrer_id)

        if new_user_id in [
            int(x) for x in referrer["referrals"]
        ]:
            return

        new_user["referred_by"] = referrer_id
        referrer["referrals"].append(new_user_id)
        referrer["points"] = (
            int(referrer["points"]) + 1
        )

        current = int(referrer["points"])
        save_data()

    try:
        await context.bot.send_message(
            chat_id=referrer_id,
            text=(
                "🎉 صديقك دخل من رابطك!\n"
                "حصلت على نقطة واحدة.\n"
                f"نقاطك: {current}"
            ),
        )
    except Exception as error:
        print(
            "REFERRAL MESSAGE ERROR:",
            repr(error),
        )


async def referral_button(update, context):
    user_id = update.effective_user.id

    ensure_user(user_id)

    bot = await context.bot.get_me()

    link = (
        f"https://t.me/{bot.username}"
        f"?start=ref_{user_id}"
    )

    with data_lock:
        count = len(
            data["users"][str(user_id)]["referrals"]
        )

    await update.message.reply_text(
        "👥 رابط دعوتك الخاص:\n\n"
        f"{link}\n\n"
        f"👤 عدد أصدقائك: {count}\n"
        "🎁 كل صديق جديد يدخل من رابطك "
        "يمنحك نقطة واحدة."
    )


# ==================================================
# POINT LINKS
# ==================================================

def create_point_link(points, max_uses):
    token = secrets.token_urlsafe(8)

    with data_lock:
        data["point_links"][token] = {
            "points": int(points),
            "max_uses": int(max_uses),
            "used_by": [],
            "active": True,
            "created_at": int(time.time()),
        }

        save_data()

    return token


async def redeem_point_link(update, context, token):
    user_id = update.effective_user.id

    with data_lock:
        link = data["point_links"].get(token)

        if not link:
            message = "❌ رابط النقاط غير موجود."

        elif not link.get("active", True):
            message = "❌ هذا الرابط متوقف من المالك."

        elif user_id in [
            int(x) for x in link.get("used_by", [])
        ]:
            message = "❌ استخدمت هذا الرابط من قبل."

        elif len(
            link.get("used_by", [])
        ) >= int(link["max_uses"]):
            message = "❌ انتهى عدد استخدامات هذا الرابط."

        else:
            user = ensure_user(user_id)
            amount = int(link["points"])

            user["points"] = (
                int(user["points"]) + amount
            )

            link.setdefault("used_by", []).append(
                user_id
            )

            current = int(user["points"])
            save_data()

            message = (
                f"🎉 مبروك! حصلت على {amount} نقطة.\n"
                f"💰 نقاطك الحالية: {current}"
            )

    await update.message.reply_text(message)


async def point_links_menu(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    context.user_data["admin_action"] = "point_amount"

    await update.message.reply_text(
        "🔗 إنشاء رابط نقاط\n\n"
        "أرسل عدد النقاط التي يحصل عليها كل شخص.\n"
        "مثال: 10"
    )


async def show_point_links(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    with data_lock:
        links = dict(data["point_links"])

    if not links:
        await update.message.reply_text(
            "📭 لا توجد روابط نقاط حالياً.",
            reply_markup=admin_keyboard(),
        )
        return

    bot = await context.bot.get_me()
    lines = ["🔗 روابط النقاط:\n"]

    for token, link in links.items():
        used = len(link.get("used_by", []))
        maximum = int(link["max_uses"])

        state = (
            "🟢 فعال"
            if link.get("active", True)
            else "🔴 متوقف"
        )

        lines.append(
            f"💰 النقاط لكل شخص: {link['points']}\n"
            f"👥 الاستخدام: {used}/{maximum}\n"
            f"الحالة: {state}\n"
            f"الرابط: https://t.me/{bot.username}"
            f"?start=points_{token}\n"
            f"إيقاف: /stoplink {token}\n"
            f"حذف: /deletelink {token}\n"
        )

    message = "\n".join(lines)

    for position in range(0, len(message), 3500):
        await update.message.reply_text(
            message[position:position + 3500],
            reply_markup=admin_keyboard(),
        )


async def stop_point_link(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    if not context.args:
        await update.message.reply_text(
            "استخدم: /stoplink TOKEN"
        )
        return

    token = context.args[0]

    with data_lock:
        link = data["point_links"].get(token)

        if not link:
            await update.message.reply_text(
                "❌ الرابط غير موجود."
            )
            return

        link["active"] = False
        save_data()

    await update.message.reply_text(
        "⛔ تم إيقاف الرابط."
    )


async def delete_point_link(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    if not context.args:
        await update.message.reply_text(
            "استخدم: /deletelink TOKEN"
        )
        return

    token = context.args[0]

    with data_lock:
        if token not in data["point_links"]:
            await update.message.reply_text(
                "❌ الرابط غير موجود."
            )
            return

        del data["point_links"][token]
        save_data()

    await update.message.reply_text(
        "🗑 تم حذف الرابط."
    )


# ==================================================
# WEB SERVICE
# ==================================================

web = Flask(__name__)


@web.route("/")
def home():
    return jsonify({
        "status": "online",
        "service": "HUSSEIN9 HOST",
        "bot": "running",
    })


@web.route("/health")
def health():
    return "OK", 200


def run_web():
    port = int(
        os.environ.get("PORT", 10000)
    )

    web.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        use_reloader=False,
    )


# ==================================================
# GITHUB API
# ==================================================

def github_api(endpoint, method="GET", data=None):
    if not GITHUB_TOKEN:
        raise Exception(
            "GITHUB_TOKEN غير موجود في Render."
        )

    url = "https://api.github.com" + endpoint

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "HUSSEIN9-HOST-BOT",
    }

    body = None

    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(
        url,
        data=body,
        headers=headers,
        method=method,
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=60,
        ) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}

    except urllib.error.HTTPError as error:
        detail = error.read().decode(
            "utf-8",
            errors="replace",
        )

        raise Exception(
            f"GitHub HTTP {error.code}: {detail[:500]}"
        )

    except urllib.error.URLError as error:
        raise Exception(
            f"تعذر الاتصال بـ GitHub: {error.reason}"
        )


# ==================================================
# LIST ALL PUBLISHED WEBSITES
# ==================================================

def get_published_sites():
    base = (
        f"/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
    )

    ref = github_api(
        base + f"/git/ref/heads/{GITHUB_BRANCH}"
    )

    commit_sha = ref["object"]["sha"]

    commit = github_api(
        base + f"/git/commits/{commit_sha}"
    )

    tree_sha = commit["tree"]["sha"]

    tree = github_api(
        base + f"/git/trees/{tree_sha}?recursive=1"
    )

    sites = []

    for item in tree.get("tree", []):
        path = item.get("path", "")

        if item.get("type") != "blob":
            continue

        if not path.startswith("sites/"):
            continue

        if not path.endswith("/index.html"):
            continue

        folder = path.rsplit("/", 1)[0]

        parts = folder.split("/")

        if len(parts) < 3:
            continue

        user_id = parts[1]

        url = (
            f"https://{GITHUB_OWNER}.github.io/"
            f"{GITHUB_REPO}/{folder}/"
        )

        sites.append({
            "folder": folder,
            "user_id": user_id,
            "url": url,
        })

    sites.sort(
        key=lambda item: item["folder"],
        reverse=True,
    )

    return sites, bool(tree.get("truncated", False))


async def admin_published_sites(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    status = await update.message.reply_text(
        "⏳ جارٍ جلب جميع المواقع المنشورة من GitHub..."
    )

    try:
        sites, truncated = await asyncio.to_thread(
            get_published_sites
        )

        if not sites:
            await status.edit_text(
                "📭 لا توجد مواقع منشورة داخل مجلد sites.",
            )
            await update.message.reply_text(
                "🛠 لوحة التحكم",
                reply_markup=admin_keyboard(),
            )
            return

        await status.edit_text(
            f"🌐 عدد المواقع الموجودة: {len(sites)}\n"
            "📋 قائمة المواقع المنشورة:\n"
        )

        lines = []

        for number, site in enumerate(sites, start=1):
            lines.append(
                f"🌐 الموقع رقم: {number}\n"
                f"🆔 المستخدم: {site['user_id']}\n"
                f"📁 المجلد: {site['folder']}\n"
                f"🔗 الرابط:\n{site['url']}\n"
            )

        message = "\n".join(lines)

        for position in range(0, len(message), 3500):
            await update.message.reply_text(
                message[position:position + 3500]
            )

        if truncated:
            await update.message.reply_text(
                "⚠️ تنبيه: GitHub أعاد شجرة ملفات غير كاملة، "
                "لذلك قد لا تظهر بعض المواقع."
            )

        await update.message.reply_text(
            "✅ انتهى عرض المواقع.",
            reply_markup=admin_keyboard(),
        )

    except Exception as error:
        print(
            "PUBLISHED SITES ERROR:",
            repr(error),
        )

        await status.edit_text(
            "❌ تعذر جلب المواقع من GitHub.\n\n"
            f"السبب: {str(error)[:1000]}"
        )


# ==================================================
# ZIP SECURITY
# ==================================================

def safe_zip_files(zip_path):
    files = {}
    total_size = 0

    forbidden = {
        ".exe",
        ".apk",
        ".bat",
        ".sh",
        ".dll",
        ".so",
        ".py",
        ".php",
    }

    with zipfile.ZipFile(
        zip_path,
        "r",
    ) as archive:

        entries = archive.infolist()

        if len(entries) > MAX_FILES:
            raise Exception(
                "الملف يحتوي على ملفات كثيرة جداً."
            )

        for item in entries:
            name = item.filename.replace("\\", "/")

            if "\x00" in name or ":" in name:
                raise Exception(
                    "اسم ملف غير آمن داخل ZIP."
                )

            path = PurePosixPath(name)

            if path.is_absolute() or ".." in path.parts:
                raise Exception(
                    "مسار غير آمن داخل ZIP."
                )

            if not path.parts or item.is_dir():
                continue

            mode = item.external_attr >> 16

            if stat.S_ISLNK(mode):
                raise Exception(
                    "الروابط الرمزية غير مسموحة."
                )

            if path.suffix.lower() in forbidden:
                raise Exception(
                    f"نوع الملف غير مسموح: {path.suffix}"
                )

            total_size += item.file_size

            if total_size > MAX_TOTAL_SIZE:
                raise Exception(
                    "حجم الملفات بعد فك الضغط كبير جداً."
                )

            if (
                item.file_size > 0
                and item.compress_size == 0
            ):
                raise Exception(
                    "ملف مضغوط غير صالح."
                )

            if (
                item.compress_size > 0
                and item.file_size / item.compress_size > 200
            ):
                raise Exception(
                    "نسبة ضغط ZIP غير طبيعية."
                )

            clean_name = str(path)

            if clean_name in files:
                raise Exception(
                    "يوجد ملف مكرر بالاسم نفسه."
                )

            files[clean_name] = archive.read(item)

    names = list(files.keys())

    first_parts = {
        name.split("/")[0]
        for name in names
    }

    if len(first_parts) == 1:
        root = next(iter(first_parts))

        if all("/" in name for name in names):
            prefix = root + "/"

            files = {
                name[len(prefix):]: content
                for name, content in files.items()
                if name.startswith(prefix)
            }

    if "index.html" not in files:
        raise Exception(
            "لم أجد index.html في المجلد الرئيسي."
        )

    return files


# ==================================================
# PUBLISH WEBSITE
# ==================================================

def publish_to_github(files, user_id):
    with publish_lock:
        project = "site-" + str(int(time.time()))

        folder = (
            f"sites/{user_id}/{project}"
        )

        base = (
            f"/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
        )

        ref = github_api(
            base + f"/git/ref/heads/{GITHUB_BRANCH}"
        )

        parent_sha = ref["object"]["sha"]

        parent = github_api(
            base + f"/git/commits/{parent_sha}"
        )

        base_tree = parent["tree"]["sha"]

        tree_entries = []

        for filename, content in files.items():
            blob = github_api(
                base + "/git/blobs",
                "POST",
                {
                    "content": base64.b64encode(
                        content
                    ).decode("utf-8"),
                    "encoding": "base64",
                },
            )

            tree_entries.append({
                "path": f"{folder}/{filename}",
                "mode": "100644",
                "type": "blob",
                "sha": blob["sha"],
            })

        new_tree = github_api(
            base + "/git/trees",
            "POST",
            {
                "base_tree": base_tree,
                "tree": tree_entries,
            },
        )

        commit = github_api(
            base + "/git/commits",
            "POST",
            {
                "message": (
                    f"Publish website for user {user_id}"
                ),
                "tree": new_tree["sha"],
                "parents": [parent_sha],
            },
        )

        github_api(
            base + f"/git/refs/heads/{GITHUB_BRANCH}",
            "PATCH",
            {"sha": commit["sha"]},
        )

        return (
            f"https://{GITHUB_OWNER}.github.io/"
            f"{GITHUB_REPO}/{folder}/"
        )


# ==================================================
# START
# ==================================================

async def start(update, context):
    context.user_data["admin_action"] = None

    user_id = update.effective_user.id

    with data_lock:
        is_new = str(user_id) not in data["users"]

    ensure_user(user_id)

    if is_new and context.args:
        payload = context.args[0]

        if payload.startswith("ref_"):
            await process_referral(
                context,
                user_id,
                payload,
            )

    if (
        context.args
        and context.args[0].startswith("points_")
    ):
        token = context.args[0][7:]

        await redeem_point_link(
            update,
            context,
            token,
        )
        return

    await update.message.reply_text(
        "🚀 أهلاً بك في HUSSEIN9 HOST\n\n"
        "📦 أرسل ملف ZIP يحتوي على موقعك.\n"
        "يجب أن يحتوي على index.html في المجلد الرئيسي.\n\n"
        "🌐 سنقوم بنشر موقعك وإرسال الرابط تلقائياً.\n\n"
        f"💰 نقاطك: {get_points(user_id)}\n"
        f"👨‍💻 المطور: {DEVELOPER}",
        reply_markup=main_keyboard(user_id),
    )


async def help_command(update, context):
    await update.message.reply_text(
        "📦 طريقة الاستخدام:\n\n"
        "1- جهّز موقعك بصيغة ZIP.\n"
        "2- ضع index.html في المجلد الرئيسي.\n"
        "3- أرسل الملف هنا.\n"
        "4- تحتاج نقطة واحدة لكل موقع.\n"
        "5- احصل على النقاط من روابط النقاط أو دعوة صديق.\n\n"
        f"👨‍💻 المطور: {DEVELOPER}"
    )


async def myid(update, context):
    await update.message.reply_text(
        f"🆔 رقم حسابك: {update.effective_user.id}"
    )


# ==================================================
# ADMIN
# ==================================================

async def admin_command(update, context):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text(
            "❌ ليس لديك صلاحية."
        )
        return

    context.user_data["admin_action"] = None

    await update.message.reply_text(
        "🛠 لوحة تحكم المالك\n"
        "اختر العملية المطلوبة:",
        reply_markup=admin_keyboard(),
    )


async def admin_stats(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    with data_lock:
        users_count = len(data["users"])
        sites_count = data["published_sites"]

        total_points = sum(
            int(user.get("points", 0))
            for user in data["users"].values()
        )

        vip_count = len(data["vip"])

    await update.message.reply_text(
        "📊 إحصائيات البوت\n\n"
        f"👥 عدد المستخدمين: {users_count}\n"
        f"🌐 المواقع المنشورة: {sites_count}\n"
        f"💰 مجموع النقاط: {total_points}\n"
        f"⭐ عدد VIP: {vip_count}",
        reply_markup=admin_keyboard(),
    )


async def admin_add_points(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    context.user_data["admin_action"] = "add_points"

    await update.message.reply_text(
        "أرسل رقم المستخدم وعدد النقاط بهذا الشكل:\n"
        "7262235922 10"
    )


async def admin_add_vip(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    context.user_data["admin_action"] = "add_vip"

    await update.message.reply_text(
        "أرسل ID الشخص لإضافته إلى VIP."
    )


async def admin_remove_vip(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    context.user_data["admin_action"] = "remove_vip"

    await update.message.reply_text(
        "أرسل ID الشخص لحذف VIP عنه."
    )


async def admin_unlimited(update, context):
    if update.effective_user.id != OWNER_ID:
        return

    context.user_data["admin_action"] = None

    await update.message.reply_text(
        "♾️ المالك لديه نشر غير محدود تلقائياً.\n"
        "وأي شخص تضيفه إلى VIP يستطيع النشر دون نقاط.",
        reply_markup=admin_keyboard(),
    )


async def handle_admin_input(update, context):
    if update.effective_user.id != OWNER_ID:
        return False

    action = context.user_data.get("admin_action")
    value = update.message.text.strip()

    if action == "point_amount":
        try:
            amount = int(value)

            if not 1 <= amount <= 1000000:
                raise ValueError

        except ValueError:
            await update.message.reply_text(
                "❌ أرسل عدداً صحيحاً من 1 إلى 1000000."
            )
            return True

        context.user_data["point_amount"] = amount
        context.user_data["admin_action"] = "point_uses"

        await update.message.reply_text(
            f"✅ عدد النقاط لكل شخص: {amount}\n\n"
            "هسه أرسل عدد الأشخاص المسموح لهم "
            "باستخدام الرابط.\n"
            "مثال: 50"
        )
        return True

    if action == "point_uses":
        try:
            maximum = int(value)

            if not 1 <= maximum <= 1000000:
                raise ValueError

        except ValueError:
            await update.message.reply_text(
                "❌ أرسل عدداً صحيحاً من 1 إلى 1000000."
            )
            return True

        amount = int(
            context.user_data["point_amount"]
        )

        token = create_point_link(
            amount,
            maximum,
        )

        bot = await context.bot.get_me()

        link = (
            f"https://t.me/{bot.username}"
            f"?start=points_{token}"
        )

        context.user_data["admin_action"] = None
        context.user_data.pop("point_amount", None)

        await update.message.reply_text(
            "✅ تم إنشاء رابط النقاط!\n\n"
            f"💰 النقاط لكل شخص: {amount}\n"
            f"👥 عدد الاستخدامات: {maximum}\n\n"
            f"🔗 الرابط:\n{link}\n\n"
            f"إيقاف الرابط:\n/stoplink {token}\n\n"
            f"حذف الرابط:\n/deletelink {token}",
            reply_markup=admin_keyboard(),
        )
        return True

    if action == "add_points":
        try:
            parts = value.split()

            if len(parts) != 2:
                raise ValueError

            target_id = int(parts[0])
            amount = int(parts[1])

            if not 1 <= amount <= 1000000:
                raise ValueError

        except ValueError:
            await update.message.reply_text(
                "❌ الصيغة غير صحيحة. "
                "مثال: 123456789 10"
            )
            return True

        points = add_points(
            target_id,
            amount,
        )

        context.user_data["admin_action"] = None

        await update.message.reply_text(
            f"✅ تمت إضافة {amount} نقطة.\n"
            f"🆔 المستخدم: {target_id}\n"
            f"💰 رصيده: {points}",
            reply_markup=admin_keyboard(),
        )

        try:
            await context.bot.send_message(
                chat_id=target_id,
                text=(
                    f"🎁 تمت إضافة {amount} نقطة إلى حسابك.\n"
                    f"رصيدك: {points}"
                ),
            )
        except Exception as error:
            print(
                "ADMIN MESSAGE ERROR:",
                repr(error),
            )

        return True

    if action == "add_vip":
        try:
            target_id = int(value)
        except ValueError:
            await update.message.reply_text(
                "❌ أرسل ID صحيحاً."
            )
            return True

        ensure_user(target_id)

        with data_lock:
            if str(target_id) not in [
                str(x) for x in data["vip"]
            ]:
                data["vip"].append(target_id)
                save_data()

        context.user_data["admin_action"] = None

        await update.message.reply_text(
            f"✅ تمت إضافة {target_id} إلى VIP.",
            reply_markup=admin_keyboard(),
        )

        try:
            await context.bot.send_message(
                chat_id=target_id,
                text=(
                    "⭐ أصبحت عضواً VIP "
                    "ويمكنك النشر دون نقاط."
                ),
            )
        except Exception as error:
            print(
                "VIP MESSAGE ERROR:",
                repr(error),
            )

        return True

    if action == "remove_vip":
        try:
            target_id = int(value)
        except ValueError:
            await update.message.reply_text(
                "❌ أرسل ID صحيحاً."
            )
            return True

        with data_lock:
            data["vip"] = [
                x for x in data["vip"]
                if str(x) != str(target_id)
            ]

            save_data()

        context.user_data["admin_action"] = None

        await update.message.reply_text(
            f"✅ تم حذف VIP عن المستخدم {target_id}.",
            reply_markup=admin_keyboard(),
        )

        return True

    return False


# ==================================================
# TEXT BUTTONS
# ==================================================

async def text_handler(update, context):
    text = update.message.text.strip()
    user_id = update.effective_user.id

    ensure_user(user_id)

    buttons = {
        "🔙 القائمة الرئيسية",
        "👥 دعوة صديق",
        "💰 نقاطي",
        "ℹ️ المساعدة",
        "🛠 لوحة التحكم",
        "📊 احصائيات",
        "🌐 المواقع المنشورة",
        "♾️ نشر بدون نقاط",
        "➕ اضافة نقاط",
        "♾️ اضافة شخص VIP",
        "❌ حذف VIP",
        "🔗 روابط النقاط",
    }

    if text in buttons:
        context.user_data["admin_action"] = None

    if text == "🔙 القائمة الرئيسية":
        await update.message.reply_text(
            "🏠 القائمة الرئيسية",
            reply_markup=main_keyboard(user_id),
        )
        return

    if text == "👥 دعوة صديق":
        await referral_button(update, context)
        return

    if text == "💰 نقاطي":
        await update.message.reply_text(
            f"💰 نقاطك الحالية: {get_points(user_id)}"
        )
        return

    if text == "ℹ️ المساعدة":
        await help_command(update, context)
        return

    if text == "🛠 لوحة التحكم":
        await admin_command(update, context)
        return

    if text == "📊 احصائيات":
        await admin_stats(update, context)
        return

    if text == "🌐 المواقع المنشورة":
        await admin_published_sites(update, context)
        return

    if text == "♾️ نشر بدون نقاط":
        await admin_unlimited(update, context)
        return

    if text == "➕ اضافة نقاط":
        await admin_add_points(update, context)
        return

    if text == "♾️ اضافة شخص VIP":
        await admin_add_vip(update, context)
        return

    if text == "❌ حذف VIP":
        await admin_remove_vip(update, context)
        return

    if text == "🔗 روابط النقاط":
        await point_links_menu(update, context)
        return

    if user_id == OWNER_ID:
        await handle_admin_input(
            update,
            context,
        )


# ==================================================
# ZIP UPLOAD
# ==================================================

async def receive_zip(update, context):
    document = update.message.document
    user_id = update.effective_user.id

    ensure_user(user_id)

    if (
        not document.file_name
        or not document.file_name.lower().endswith(".zip")
    ):
        await update.message.reply_text(
            "❌ أرسل ملف ZIP فقط."
        )
        return

    if (
        document.file_size
        and document.file_size > MAX_ZIP_SIZE
    ):
        await update.message.reply_text(
            "❌ حجم ZIP أكبر من 15MB."
        )
        return

    upload_lock = context.application.bot_data.setdefault(
        "upload_lock",
        asyncio.Lock(),
    )

    async with upload_lock:
        vip = is_vip(user_id)
        point_reserved = False

        status = await update.message.reply_text(
            "⏳ استلمت ملفك، أفحص الموقع الآن..."
        )

        try:
            with tempfile.TemporaryDirectory() as temp:
                zip_path = os.path.join(
                    temp,
                    "project.zip",
                )

                tg_file = await document.get_file()

                await tg_file.download_to_drive(
                    zip_path
                )

                files = await asyncio.to_thread(
                    safe_zip_files,
                    zip_path,
                )

                if not vip:
                    point_reserved = await asyncio.to_thread(
                        reserve_point,
                        user_id,
                    )

                    if not point_reserved:
                        await status.edit_text(
                            "❌ نقاطك 0.\n"
                            "احصل على نقاط من رابط نقاط أو دعوة صديق."
                        )
                        return

                await status.edit_text(
                    "✅ الفحص ناجح.\n"
                    "⏳ جارٍ رفع الموقع إلى GitHub..."
                )

                link = await asyncio.to_thread(
                    publish_to_github,
                    files,
                    user_id,
                )

            with data_lock:
                user = ensure_user(user_id)

                user["sites"] += 1
                data["published_sites"] += 1

                remaining = int(user["points"])

                save_data()

            point_reserved = False

            await status.edit_text(
                "🎉 تم رفع موقعك بنجاح!\n\n"
                f"🌐 رابط الموقع:\n{link}\n\n"
                f"💰 نقاطك المتبقية: {remaining}\n"
                + (
                    "⭐ حسابك VIP: نشر غير محدود.\n"
                    if vip else ""
                )
                + "\nقد يحتاج الرابط دقيقة أو أكثر "
                "حتى يصبح جاهزاً.\n"
                f"👨‍💻 المطور: {DEVELOPER}"
            )

        except Exception as error:
            print(
                "UPLOAD ERROR:",
                repr(error),
            )

            if point_reserved:
                try:
                    await asyncio.to_thread(
                        refund_point,
                        user_id,
                    )

                    point_reserved = False

                except Exception as refund_error:
                    print(
                        "POINT REFUND ERROR:",
                        repr(refund_error),
                    )

            await status.edit_text(
                "❌ لم يكتمل النشر.\n\n"
                f"السبب: {str(error)[:1200]}\n\n"
                "إذا فشل النشر ستتم إعادة النقطة "
                "إذا تم حجزها."
            )


# ==================================================
# ERROR HANDLER
# ==================================================

async def error_handler(update, context):
    print(
        "BOT ERROR:",
        repr(context.error),
    )


# ==================================================
# MAIN
# ==================================================

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN غير موجود."
        )

    if not GITHUB_TOKEN:
        raise RuntimeError(
            "GITHUB_TOKEN غير موجود."
        )

    with db_connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()

    print("NEON CONNECTION OK")

    threading.Thread(
        target=run_web,
        daemon=True,
    ).start()

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    app.add_handler(
        MessageHandler(
            filters.ALL,
            subscription_guard,
        ),
        group=-1,
    )

    app.add_handler(
        CallbackQueryHandler(
            subscription_guard,
        ),
        group=-1,
    )

    app.add_handler(
        CallbackQueryHandler(
            check_subscription_button,
            pattern="^check_subscription$",
        )
    )

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("help", help_command)
    )

    app.add_handler(
        CommandHandler("myid", myid)
    )

    app.add_handler(
        CommandHandler("admin", admin_command)
    )

    app.add_handler(
        CommandHandler("stoplink", stop_point_link)
    )

    app.add_handler(
        CommandHandler("deletelink", delete_point_link)
    )

    app.add_handler(
        MessageHandler(
            filters.Document.ALL,
            receive_zip,
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            text_handler,
        )
    )

    app.add_error_handler(error_handler)

    print("HUSSEIN9 HOST is running...")

    app.run_polling()


if __name__ == "__main__":
    main()
