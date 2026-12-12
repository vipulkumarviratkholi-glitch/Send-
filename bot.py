
import os
import sqlite3
import asyncio
from datetime import timedelta

from dotenv import load_dotenv
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from telegram.error import (
    TelegramError,
    RetryAfter,
    Forbidden,
)

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = os.getenv("OWNER_ID")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is missing in Environment Variables")

if not OWNER_ID or not OWNER_ID.isdigit():
    raise ValueError("OWNER_ID must be a valid Telegram numeric ID")

OWNER_ID = int(OWNER_ID)
DB_NAME = "users.db"


# ---------------- DATABASE ----------------

def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY
            )
        """)
        conn.commit()


def save_user(user_id):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (user_id) VALUES (?)",
            (user_id,)
        )
        conn.commit()


def get_all_users():
    with sqlite3.connect(DB_NAME) as conn:
        rows = conn.execute(
            "SELECT user_id FROM users"
        ).fetchall()
    return [row[0] for row in rows]


# ---------------- START COMMAND ----------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    if not user or not chat or chat.type != "private":
        return

    save_user(user.id)

    if user.id == OWNER_ID:
        keyboard = [[
            InlineKeyboardButton(
                "📢 SEND MESSAGE",
                callback_data="broadcast"
            )
        ]]

        await update.message.reply_text(
            "👑 Welcome Owner!\n\n"
            "Broadcast bhejne ke liye button dabao.",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    else:
        await update.message.reply_text(
            "Welcome! ❤️\n\n"
            "You are connected to the bot."
        )


# ---------------- ADMIN BUTTON ----------------

async def admin_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()

    if query.from_user.id != OWNER_ID:
        await query.message.reply_text("⛔ Access Denied")
        return

    if query.data == "broadcast":
        context.user_data["waiting_broadcast"] = True

        await query.message.reply_text(
            "📢 अपना मैसेज भेजो।\n\n"
            "Text, Photo, Video, Voice, PDF या कोई "
            "supported Telegram message भेज सकते हो।\n\n"
            "रद्द करने के लिए /cancel भेजो।"
        )


# ---------------- CANCEL ----------------

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return

    context.user_data["waiting_broadcast"] = False
    await update.message.reply_text("❌ Broadcast cancelled.")


# ---------------- BROADCAST MESSAGE ----------------

async def broadcast_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or user.id != OWNER_ID:
        return

    if not chat or chat.type != "private" or not message:
        return

    if not context.user_data.get("waiting_broadcast"):
        return

    context.user_data["waiting_broadcast"] = False

    users = get_all_users()

    if not users:
        await message.reply_text("❌ अभी कोई Registered User नहीं है।")
        return

    await message.reply_text(
        f"⏳ Broadcast शुरू हो रहा है...\nTotal Users: {len(users)}"
    )

    success = 0
    failed = 0

    for user_id in users:
        try:
            await context.bot.copy_message(
                chat_id=user_id,
                from_chat_id=chat.id,
                message_id=message.message_id
            )
            success += 1

        except RetryAfter as error:
            delay = error.retry_after
            if isinstance(delay, timedelta):
                delay = delay.total_seconds()

            await asyncio.sleep(float(delay) + 1)

            try:
                await context.bot.copy_message(
                    chat_id=user_id,
                    from_chat_id=chat.id,
                    message_id=message.message_id
                )
                success += 1
            except TelegramError:
                failed += 1

        except (Forbidden, TelegramError):
            failed += 1

        await asyncio.sleep(0.05)

    await message.reply_text(
        "✅ BROADCAST COMPLETED\n\n"
        f"📨 Successful: {success}\n"
        f"❌ Failed: {failed}\n"
        f"👥 Total: {len(users)}"
    )


# ---------------- USER ID COMMAND ----------------

async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}"
    )


# ---------------- MAIN ----------------

def main():
    init_db()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("myid", myid))

    app.add_handler(CallbackQueryHandler(admin_button))

    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & filters.ALL & ~filters.COMMAND,
            broadcast_message
        )
    )

    print("BOT IS RUNNING...")
    app.run_polling()


if __name__ == "__main__":
    main()
