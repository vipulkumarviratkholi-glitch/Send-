import os
import sqlite3
import asyncio
import threading
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify
from werkzeug.serving import make_server

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from telegram.error import TelegramError, RetryAfter, Forbidden

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = os.getenv("OWNER_ID")
PORT = int(os.getenv("PORT", "10000"))

# Paid Render Persistent Disk use karne par DB_PATH=/var/data/users.db set karein.
DB_NAME = os.getenv("DB_PATH", "users.db")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is missing")

if not OWNER_ID or not OWNER_ID.isdigit():
    raise ValueError("OWNER_ID must be your numeric Telegram ID")

OWNER_ID = int(OWNER_ID)

# ---------------- HTTP HEALTH SERVER ----------------

web = Flask(__name__)

@web.get("/")
def home():
    return "Telegram Bot is running!", 200

@web.get("/health")
def health():
    return jsonify({
        "status": "ok",
        "bot": "running"
    }), 200


def start_http_server():
    server = make_server("0.0.0.0", PORT, web)
    server.serve_forever()


# ---------------- DATABASE ----------------

def init_db():
    folder = os.path.dirname(DB_NAME)
    if folder:
        os.makedirs(folder, exist_ok=True)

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


# ---------------- START ----------------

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

        await update.effective_message.reply_text(
            "👑 Welcome Owner!\n\nBroadcast bhejne ke liye button dabao.",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    else:
        await update.effective_message.reply_text(
            "Welcome! ❤️\n\nYou are connected to the bot."
        )


# ---------------- ADMIN BUTTON ----------------

async def admin_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.from_user.id != OWNER_ID:
        await query.message.reply_text("⛔ Access Denied")
        return

    if query.data == "broadcast":
        context.user_data["waiting_broadcast"] = True

        await query.message.reply_text(
            "📢 अपना मैसेज भेजो।\n\n"
            "Text, Photo, Video, Voice, PDF या supported Telegram message भेज सकते हो।\n\n"
            "रद्द करने के लिए /cancel भेजो।"
        )


# ---------------- CANCEL ----------------

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or update.effective_user.id != OWNER_ID:
        return

    context.user_data["waiting_broadcast"] = False
    await update.effective_message.reply_text("❌ Broadcast cancelled.")


# ---------------- BROADCAST ----------------

async def broadcast_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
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

    status = await message.reply_text(
        f"⏳ Broadcast शुरू हो रहा है...\nTotal Users: {len(users)}"
    )

    success = 0
    failed = 0

    for user_id in users:
        while True:
            try:
                await context.bot.copy_message(
                    chat_id=user_id,
                    from_chat_id=chat.id,
                    message_id=message.message_id
                )
                success += 1
                break

            except RetryAfter as error:
                delay = error.retry_after
                if isinstance(delay, timedelta):
                    delay = delay.total_seconds()
                await asyncio.sleep(float(delay) + 1)

            except Forbidden:
                failed += 1
                break

            except TelegramError:
                failed += 1
                break

        await asyncio.sleep(0.05)

    await status.edit_text(
        "✅ BROADCAST COMPLETED\n\n"
        f"📨 Successful: {success}\n"
        f"❌ Failed: {failed}\n"
        f"👥 Total: {len(users)}"
    )


# ---------------- MY ID ----------------

async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}"
    )


# ---------------- MAIN ----------------

def main():
    init_db()

    # HTTP server runs in a separate thread.
    http_thread = threading.Thread(
        target=start_http_server,
        daemon=True
    )
    http_thread.start()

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

    print("HTTP HEALTH SERVER STARTED")
    print(f"Listening on port {PORT}")
    print("TELEGRAM BOT STARTED")

    app.run_polling(drop_pending_updates=False)


if __name__ == "__main__":
    main()
        
