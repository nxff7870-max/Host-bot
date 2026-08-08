# -*- coding: utf-8 -*-
import telebot
import subprocess
import os
import zipfile
import tempfile
import shutil
from telebot import types
import time
from datetime import datetime, timedelta
import psutil
import sqlite3
import json
import logging
import signal
import threading
import re
import sys
import atexit
import requests
from dotenv import load_dotenv
from flask import Flask
from threading import Thread

# --- Load environment variables ---
load_dotenv()

# --- Flask Keep Alive ---
app = Flask(__name__)

@app.route('/')
def home():
    return "HRE NON STOP HOSTING BOT"

def run_flask():
    port = int(os.environ.get("PORT", 6680))
    app.run(host='0.0.0.0', port=port)

def keep_alive():
    t = Thread(target=run_flask)
    t.daemon = True
    t.start()
    print("✅ Flask Keep-Alive server started.")

# --- Configuration ---
TOKEN = "8945058674:AAHtOVhLS61A7nw8CQPS3iKldWt0P8ihbMU"

OWNER_ID = 8693932471
ADMIN_ID = 8693932471

YOUR_USERNAME = "@FLEXYxBOSS"
UPDATE_CHANNEL = "@SKY_DROGON"

FREE_USER_LIMIT = 1
SUBSCRIBED_USER_LIMIT = 3
ADMIN_LIMIT = 20
OWNER_LIMIT = float('inf')

# --- Directories ---
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

UPLOAD_BOTS_DIR = os.path.join(BASE_DIR, 'upload_bots')
IROTECH_DIR = os.path.join(BASE_DIR, 'inf')
DATABASE_PATH = os.path.join(IROTECH_DIR, 'bot_data.db')

# Create folders automatically
os.makedirs(UPLOAD_BOTS_DIR, exist_ok=True)
os.makedirs(IROTECH_DIR, exist_ok=True)

# --- Start Telegram Bot ---
bot = telebot.TeleBot(TOKEN, parse_mode="Markdown")

print("✅ Bot Config Loaded Successfully")

bot = telebot.TeleBot(TOKEN)

# --- Data structures ---
bot_scripts = {}
user_subscriptions = {}
user_files = {}
active_users = set()
admin_ids = {ADMIN_ID, OWNER_ID}
banned_users = set()
user_limits = {}
bot_locked = False

# Manual Modules Installation System
pending_modules = {}
manual_install_requests = {}

# Mandatory Channels/Groups
mandatory_channels = {}

# Pending ZIP files for approval
pending_zip_files = {}

# Type Command Storage - NEW FEATURE
type_commands = {}  # {user_id: {'pattern': str, 'response': str, 'enabled': bool}}

# Security Settings
SECURITY_CONFIG = {
    'blocked_modules': ['os.system', 'os', 'zipfile', 'subprocess.Popen', 'subprocess', 'eval', 'exec', 'compile', '__import__'],
    'max_file_size': 20 * 1024 * 1024,
    'max_script_runtime': 3600,
    'allowed_extensions': ['.py', '.js'],
    'blocked_imports': ['shutil.rmtree', 'subprocess', 'os.remove', 'os.unlink']
}

# Logging Setup
logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Command Button Layouts
COMMAND_BUTTONS_LAYOUT_USER_SPEC = [
    ["📢 Updates Channel"],
    ["📤 Upload File", "📂 Check Files"],
    ["⚡ Bot Speed", "📊 Statistics"],
    ["💬 Type Command", "📞 Contact Owner"],  # NEW: Type Command button
    ["📦 Manual Install", "🆘 Help"]
]

ADMIN_COMMAND_BUTTONS_LAYOUT_USER_SPEC = [
    ["📢 Updates Channel"],
    ["📤 Upload File", "📂 Check Files"],
    ["⚡ Bot Speed", "📊 Statistics"],
    ["💳 Subscriptions", "📢 Broadcast"],
    ["🔒 Lock Bot", "🟢 Running All Code"],
    ["👑 Admin Panel", "💬 Type Command"],  # NEW: Type Command button
    ["📢 Channel Add", "🛠️ Manual Install"],
    ["👥 User Management", "⚙️ Settings"]
]

# --- Database Setup ---
DB_LOCK = threading.Lock()

def init_db():
    logger.info(f"Initializing database at: {DATABASE_PATH}")
    try:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS subscriptions
                     (user_id INTEGER PRIMARY KEY, expiry TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS user_files
                     (user_id INTEGER, file_name TEXT, file_type TEXT,
                      PRIMARY KEY (user_id, file_name))''')
        c.execute('''CREATE TABLE IF NOT EXISTS active_users
                     (user_id INTEGER PRIMARY KEY, join_date TEXT, last_seen TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS admins
                     (user_id INTEGER PRIMARY KEY, added_by INTEGER, added_date TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS banned_users
                     (user_id INTEGER PRIMARY KEY, reason TEXT, banned_by INTEGER, ban_date TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS user_limits
                     (user_id INTEGER PRIMARY KEY, file_limit INTEGER, set_by INTEGER, set_date TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS mandatory_channels
                     (channel_id TEXT PRIMARY KEY, 
                      channel_username TEXT,
                      channel_name TEXT,
                      added_by INTEGER,
                      added_date TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS install_logs
                     (id INTEGER PRIMARY KEY AUTOINCREMENT,
                      user_id INTEGER,
                      module_name TEXT,
                      package_name TEXT,
                      status TEXT,
                      log TEXT,
                      install_date TEXT)''')
        # NEW TABLE: Type Commands
        c.execute('''CREATE TABLE IF NOT EXISTS type_commands
                     (user_id INTEGER,
                      pattern TEXT,
                      response TEXT,
                      enabled INTEGER DEFAULT 1,
                      created_date TEXT,
                      PRIMARY KEY (user_id, pattern))''')
        
        c.execute('INSERT OR IGNORE INTO admins (user_id, added_by, added_date) VALUES (?, ?, ?)', 
                  (OWNER_ID, OWNER_ID, datetime.now().isoformat()))
        if ADMIN_ID != OWNER_ID:
            c.execute('INSERT OR IGNORE INTO admins (user_id, added_by, added_date) VALUES (?, ?, ?)', 
                      (ADMIN_ID, OWNER_ID, datetime.now().isoformat()))
        conn.commit()
        conn.close()
        logger.info("Database initialized successfully.")
    except Exception as e:
        logger.error(f"Database initialization error: {e}", exc_info=True)

def load_data():
    logger.info("Loading data from database...")
    try:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()

        c.execute('SELECT user_id, expiry FROM subscriptions')
        for user_id, expiry in c.fetchall():
            try:
                user_subscriptions[user_id] = {'expiry': datetime.fromisoformat(expiry)}
            except ValueError:
                logger.warning(f"Invalid expiry date format for user {user_id}: {expiry}")

        c.execute('SELECT user_id, file_name, file_type FROM user_files')
        for user_id, file_name, file_type in c.fetchall():
            if user_id not in user_files:
                user_files[user_id] = []
            user_files[user_id].append((file_name, file_type))

        c.execute('SELECT user_id FROM active_users')
        active_users.update(user_id for (user_id,) in c.fetchall())

        c.execute('SELECT user_id FROM admins')
        admin_ids.update(user_id for (user_id,) in c.fetchall())

        c.execute('SELECT user_id FROM banned_users')
        banned_users.update(user_id for (user_id,) in c.fetchall())

        c.execute('SELECT user_id, file_limit FROM user_limits')
        for user_id, file_limit in c.fetchall():
            user_limits[user_id] = file_limit

        c.execute('SELECT channel_id, channel_username, channel_name FROM mandatory_channels')
        for channel_id, channel_username, channel_name in c.fetchall():
            mandatory_channels[channel_id] = {
                'username': channel_username,
                'name': channel_name
            }

        # NEW: Load type commands
        c.execute('SELECT user_id, pattern, response, enabled FROM type_commands')
        for user_id, pattern, response, enabled in c.fetchall():
            if user_id not in type_commands:
                type_commands[user_id] = {}
            type_commands[user_id][pattern] = {
                'response': response,
                'enabled': bool(enabled)
            }

        conn.close()
        logger.info(f"Data loaded: {len(active_users)} users, {len(user_subscriptions)} subscriptions, {len(admin_ids)} admins, {sum(len(v) for v in type_commands.values())} type commands")
    except Exception as e:
        logger.error(f"Error loading data: {e}", exc_info=True)

init_db()
load_data()

# --- Type Command Functions (NEW) ---
def save_type_command(user_id, pattern, response):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            created_date = datetime.now().isoformat()
            c.execute('INSERT OR REPLACE INTO type_commands (user_id, pattern, response, enabled, created_date) VALUES (?, ?, ?, ?, ?)',
                      (user_id, pattern, response, 1, created_date))
            conn.commit()
            if user_id not in type_commands:
                type_commands[user_id] = {}
            type_commands[user_id][pattern] = {'response': response, 'enabled': True}
            return True
        except Exception as e:
            logger.error(f"Error saving type command: {e}")
            return False
        finally:
            conn.close()

def delete_type_command(user_id, pattern):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            c.execute('DELETE FROM type_commands WHERE user_id = ? AND pattern = ?', (user_id, pattern))
            conn.commit()
            if user_id in type_commands and pattern in type_commands[user_id]:
                del type_commands[user_id][pattern]
            return True
        except Exception as e:
            logger.error(f"Error deleting type command: {e}")
            return False
        finally:
            conn.close()

def toggle_type_command(user_id, pattern, enabled):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            c.execute('UPDATE type_commands SET enabled = ? WHERE user_id = ? AND pattern = ?', 
                      (1 if enabled else 0, user_id, pattern))
            conn.commit()
            if user_id in type_commands and pattern in type_commands[user_id]:
                type_commands[user_id][pattern]['enabled'] = enabled
            return True
        except Exception as e:
            logger.error(f"Error toggling type command: {e}")
            return False
        finally:
            conn.close()

def get_user_type_commands(user_id):
    return type_commands.get(user_id, {})

def check_type_command(user_id, message_text):
    """Check if message matches any type command and return response"""
    user_cmds = type_commands.get(user_id, {})
    for pattern, cmd_data in user_cmds.items():
        if cmd_data.get('enabled', True):
            # Support wildcard * and exact matching
            if pattern.strip().lower() == message_text.strip().lower():
                return cmd_data['response']
            elif '*' in pattern:
                regex_pattern = pattern.replace('*', '.*')
                if re.match(regex_pattern, message_text.lower(), re.IGNORECASE):
                    return cmd_data['response']
    return None

# --- Helper Functions ---
def get_user_folder(user_id):
    user_folder = os.path.join(UPLOAD_BOTS_DIR, str(user_id))
    os.makedirs(user_folder, exist_ok=True)
    return user_folder

def get_user_file_limit(user_id):
    if user_id == OWNER_ID:
        return OWNER_LIMIT
    if user_id in admin_ids:
        return ADMIN_LIMIT
    if user_id in user_limits:
        return user_limits[user_id]
    if user_id in user_subscriptions and user_subscriptions[user_id]['expiry'] > datetime.now():
        return SUBSCRIBED_USER_LIMIT
    return FREE_USER_LIMIT

def get_user_file_count(user_id):
    return len(user_files.get(user_id, []))

def is_user_banned(user_id):
    return user_id in banned_users

def is_bot_running(script_owner_id, file_name):
    script_key = f"{script_owner_id}_{file_name}"
    script_info = bot_scripts.get(script_key)
    if script_info and script_info.get('process'):
        try:
            proc = psutil.Process(script_info['process'].pid)
            is_running = proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
            if not is_running:
                if 'log_file' in script_info and hasattr(script_info['log_file'], 'close'):
                    try:
                        script_info['log_file'].close()
                    except:
                        pass
                if script_key in bot_scripts:
                    del bot_scripts[script_key]
            return is_running
        except:
            if script_key in bot_scripts:
                del bot_scripts[script_key]
            return False
    return False

def kill_process_tree(process_info):
    try:
        if 'log_file' in process_info and hasattr(process_info['log_file'], 'close'):
            try:
                process_info['log_file'].close()
            except:
                pass

        process = process_info.get('process')
        if process and hasattr(process, 'pid') and process.pid:
            try:
                parent = psutil.Process(process.pid)
                children = parent.children(recursive=True)
                for child in children:
                    try:
                        child.terminate()
                    except:
                        try:
                            child.kill()
                        except:
                            pass
                parent.terminate()
                try:
                    parent.wait(timeout=1)
                except:
                    parent.kill()
            except:
                pass
    except:
        pass

# --- Ban/Unban Functions ---
def ban_user_db(user_id, reason, banned_by):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            ban_date = datetime.now().isoformat()
            c.execute('INSERT OR REPLACE INTO banned_users (user_id, reason, banned_by, ban_date) VALUES (?, ?, ?, ?)',
                      (user_id, reason, banned_by, ban_date))
            conn.commit()
            banned_users.add(user_id)
            return True
        except:
            return False
        finally:
            conn.close()

def unban_user_db(user_id):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            c.execute('DELETE FROM banned_users WHERE user_id = ?', (user_id,))
            conn.commit()
            banned_users.discard(user_id)
            return True
        except:
            return False
        finally:
            conn.close()

def set_user_limit_db(user_id, limit, set_by):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            set_date = datetime.now().isoformat()
            c.execute('INSERT OR REPLACE INTO user_limits (user_id, file_limit, set_by, set_date) VALUES (?, ?, ?, ?)',
                      (user_id, limit, set_by, set_date))
            conn.commit()
            user_limits[user_id] = limit
            return True
        except:
            return False
        finally:
            conn.close()

def remove_user_limit_db(user_id):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            c.execute('DELETE FROM user_limits WHERE user_id = ?', (user_id,))
            conn.commit()
            if user_id in user_limits:
                del user_limits[user_id]
            return True
        except:
            return False
        finally:
            conn.close()

def save_user_file(user_id, file_name, file_type='py'):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            c.execute('INSERT OR REPLACE INTO user_files (user_id, file_name, file_type) VALUES (?, ?, ?)',
                      (user_id, file_name, file_type))
            conn.commit()
            if user_id not in user_files:
                user_files[user_id] = []
            user_files[user_id] = [(fn, ft) for fn, ft in user_files[user_id] if fn != file_name]
            user_files[user_id].append((file_name, file_type))
        except:
            pass
        finally:
            conn.close()

def remove_user_file_db(user_id, file_name):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            c.execute('DELETE FROM user_files WHERE user_id = ? AND file_name = ?', (user_id, file_name))
            conn.commit()
            if user_id in user_files:
                user_files[user_id] = [f for f in user_files[user_id] if f[0] != file_name]
                if not user_files[user_id]:
                    del user_files[user_id]
        except:
            pass
        finally:
            conn.close()

def add_active_user(user_id):
    active_users.add(user_id)
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            join_date = datetime.now().isoformat()
            c.execute('INSERT OR REPLACE INTO active_users (user_id, join_date, last_seen) VALUES (?, ?, ?)', 
                      (user_id, join_date, join_date))
            conn.commit()
        except:
            pass
        finally:
            conn.close()

def save_subscription(user_id, expiry):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            expiry_str = expiry.isoformat()
            c.execute('INSERT OR REPLACE INTO subscriptions (user_id, expiry) VALUES (?, ?)', (user_id, expiry_str))
            conn.commit()
            user_subscriptions[user_id] = {'expiry': expiry}
        except:
            pass
        finally:
            conn.close()

def remove_subscription_db(user_id):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            c.execute('DELETE FROM subscriptions WHERE user_id = ?', (user_id,))
            conn.commit()
            if user_id in user_subscriptions:
                del user_subscriptions[user_id]
        except:
            pass
        finally:
            conn.close()

def add_admin_db(admin_id, added_by):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            added_date = datetime.now().isoformat()
            c.execute('INSERT OR IGNORE INTO admins (user_id, added_by, added_date) VALUES (?, ?, ?)', 
                      (admin_id, added_by, added_date))
            conn.commit()
            admin_ids.add(admin_id)
        except:
            pass
        finally:
            conn.close()

def remove_admin_db(admin_id):
    if admin_id == OWNER_ID:
        return False
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            c.execute('DELETE FROM admins WHERE user_id = ?', (admin_id,))
            conn.commit()
            removed = c.rowcount > 0
            if removed:
                admin_ids.discard(admin_id)
            return removed
        except:
            return False
        finally:
            conn.close()

def save_mandatory_channel(channel_id, channel_username, channel_name, added_by):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            added_date = datetime.now().isoformat()
            c.execute('INSERT OR REPLACE INTO mandatory_channels (channel_id, channel_username, channel_name, added_by, added_date) VALUES (?, ?, ?, ?, ?)',
                      (channel_id, channel_username, channel_name, added_by, added_date))
            conn.commit()
            mandatory_channels[channel_id] = {
                'username': channel_username,
                'name': channel_name
            }
            return True
        except:
            return False
        finally:
            conn.close()

def remove_mandatory_channel_db(channel_id):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            c.execute('DELETE FROM mandatory_channels WHERE channel_id = ?', (channel_id,))
            conn.commit()
            if channel_id in mandatory_channels:
                del mandatory_channels[channel_id]
            return True
        except:
            return False
        finally:
            conn.close()

def save_install_log(user_id, module_name, package_name, status, log):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
        c = conn.cursor()
        try:
            install_date = datetime.now().isoformat()
            c.execute('INSERT INTO install_logs (user_id, module_name, package_name, status, log, install_date) VALUES (?, ?, ?, ?, ?, ?)',
                      (user_id, module_name, package_name, status, log, install_date))
            conn.commit()
        except:
            pass
        finally:
            conn.close()

# --- Mandatory Channels Functions ---
def is_user_member(user_id, channel_id):
    try:
        chat_member = bot.get_chat_member(channel_id, user_id)
        return chat_member.status in ['member', 'administrator', 'creator']
    except:
        return False

def check_mandatory_subscription(user_id):
    if not mandatory_channels:
        return True, []
    not_joined = []
    for channel_id, channel_info in mandatory_channels.items():
        if not is_user_member(user_id, channel_id):
            not_joined.append((channel_id, channel_info))
    if not_joined:
        return False, not_joined
    return True, []

def create_subscription_check_message(not_joined_channels):
    message = "📢 **Important: Join Our Channels First:**\n\n"
    markup = types.InlineKeyboardMarkup()
    for channel_id, channel_info in not_joined_channels:
        channel_username = channel_info.get('username', '')
        channel_name = channel_info.get('name', 'Channel')
        if channel_username:
            channel_link = f"https://t.me/{channel_username.replace('@', '')}"
        else:
            channel_link = f"https://t.me/c/{channel_id.replace('-100', '')}"
        message += f"• {channel_name}\n"
        markup.add(types.InlineKeyboardButton(f"Join {channel_name}", url=channel_link))
    markup.add(types.InlineKeyboardButton("✅ Verify Subscription", callback_data='check_subscription_status'))
    return message, markup

# --- Menu Creation ---
def create_main_menu_inline(user_id):
    markup = types.InlineKeyboardMarkup(row_width=2)
    buttons = [
        types.InlineKeyboardButton('📢 Updates Channel', url=f'https://t.me/{UPDATE_CHANNEL.replace("@", "")}'),
        types.InlineKeyboardButton('📤 Upload File', callback_data='upload'),
        types.InlineKeyboardButton('📂 Check Files', callback_data='check_files'),
        types.InlineKeyboardButton('⚡ Bot Speed', callback_data='speed'),
        types.InlineKeyboardButton('💬 Type Command', callback_data='type_command_menu'),  # NEW
        types.InlineKeyboardButton('📦 Manual Install', callback_data='manual_install'),
        types.InlineKeyboardButton('📞 Contact Owner', url=f'https://t.me/{YOUR_USERNAME.replace("@", "")}')
    ]

    if user_id in admin_ids:
        admin_buttons = [
            types.InlineKeyboardButton('💳 Subscriptions', callback_data='subscription'),
            types.InlineKeyboardButton('📊 Statistics', callback_data='stats'),
            types.InlineKeyboardButton('🔒 Lock Bot' if not bot_locked else '🔓 Unlock Bot',
                                     callback_data='lock_bot' if not bot_locked else 'unlock_bot'),
            types.InlineKeyboardButton('📢 Broadcast', callback_data='broadcast'),
            types.InlineKeyboardButton('👑 Admin Panel', callback_data='admin_panel'),
            types.InlineKeyboardButton('🟢 Run All Scripts', callback_data='run_all_scripts'),
            types.InlineKeyboardButton('📢 Channel Add', callback_data='manage_mandatory_channels'),
            types.InlineKeyboardButton('👥 User Management', callback_data='user_management'),
            types.InlineKeyboardButton('🛠️ Admin Install', callback_data='admin_install'),
            types.InlineKeyboardButton('⚙️ Settings', callback_data='admin_settings')
        ]
        markup.add(buttons[0])
        markup.add(buttons[1], buttons[2])
        markup.add(buttons[3], admin_buttons[0])
        markup.add(admin_buttons[1], admin_buttons[3])
        markup.add(admin_buttons[2], admin_buttons[5])
        markup.add(admin_buttons[6], admin_buttons[8])
        markup.add(admin_buttons[7], admin_buttons[9])
        markup.add(admin_buttons[4])
        markup.add(buttons[4], buttons[5])  # Type Command and Manual Install
        markup.add(buttons[6])
    else:
        markup.add(buttons[0])
        markup.add(buttons[1], buttons[2])
        markup.add(buttons[3], buttons[4])
        markup.add(buttons[5])
        markup.add(types.InlineKeyboardButton('📊 Statistics', callback_data='stats'))
        markup.add(buttons[6])
    return markup

def create_reply_keyboard_main_menu(user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    layout_to_use = ADMIN_COMMAND_BUTTONS_LAYOUT_USER_SPEC if user_id in admin_ids else COMMAND_BUTTONS_LAYOUT_USER_SPEC
    for row_buttons_text in layout_to_use:
        markup.add(*[types.KeyboardButton(text) for text in row_buttons_text])
    return markup

def create_type_command_menu(user_id):
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.row(
        types.InlineKeyboardButton("➕ Add Command", callback_data='add_type_command'),
        types.InlineKeyboardButton("📋 My Commands", callback_data='list_type_commands')
    )
    markup.row(
        types.InlineKeyboardButton("🔧 Manage Commands", callback_data='manage_type_commands'),
        types.InlineKeyboardButton("🔙 Back", callback_data='back_to_main')
    )
    return markup

def create_control_buttons(script_owner_id, file_name, is_running=True):
    markup = types.InlineKeyboardMarkup(row_width=2)
    if is_running:
        markup.row(
            types.InlineKeyboardButton("🔴 Stop", callback_data=f'stop_{script_owner_id}_{file_name}'),
            types.InlineKeyboardButton("🔄 Restart", callback_data=f'restart_{script_owner_id}_{file_name}')
        )
        markup.row(
            types.InlineKeyboardButton("🗑️ Delete", callback_data=f'delete_{script_owner_id}_{file_name}'),
            types.InlineKeyboardButton("📜 Logs", callback_data=f'logs_{script_owner_id}_{file_name}')
        )
    else:
        markup.row(
            types.InlineKeyboardButton("🟢 Start", callback_data=f'start_{script_owner_id}_{file_name}'),
            types.InlineKeyboardButton("🗑️ Delete", callback_data=f'delete_{script_owner_id}_{file_name}')
        )
        markup.row(
            types.InlineKeyboardButton("📜 View Logs", callback_data=f'logs_{script_owner_id}_{file_name}')
        )
    markup.add(types.InlineKeyboardButton("🔙 Back to Files", callback_data='check_files'))
    return markup

def create_admin_panel():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.row(
        types.InlineKeyboardButton('➕ Add Admin', callback_data='add_admin'),
        types.InlineKeyboardButton('➖ Remove Admin', callback_data='remove_admin')
    )
    markup.row(types.InlineKeyboardButton('📋 List Admins', callback_data='list_admins'))
    markup.row(types.InlineKeyboardButton('🔙 Back to Main', callback_data='back_to_main'))
    return markup

def create_user_management_menu():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.row(
        types.InlineKeyboardButton('🚫 Ban User', callback_data='ban_user'),
        types.InlineKeyboardButton('✅ Unban User', callback_data='unban_user')
    )
    markup.row(
        types.InlineKeyboardButton('📊 User Info', callback_data='user_info'),
        types.InlineKeyboardButton('👥 All Users', callback_data='all_users')
    )
    markup.row(
        types.InlineKeyboardButton('🔧 Set User Limit', callback_data='set_user_limit'),
        types.InlineKeyboardButton('🗑️ Remove User Limit', callback_data='remove_user_limit')
    )
    markup.row(
        types.InlineKeyboardButton('📂 Browse Users with Files', callback_data='browse_users_files')
    )
    markup.row(types.InlineKeyboardButton('🔙 Back to Main', callback_data='back_to_main'))
    return markup

def create_subscription_menu():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.row(
        types.InlineKeyboardButton('➕ Add Subscription', callback_data='add_subscription'),
        types.InlineKeyboardButton('➖ Remove Subscription', callback_data='remove_subscription')
    )
    markup.row(types.InlineKeyboardButton('🔍 Check Subscription', callback_data='check_subscription'))
    markup.row(types.InlineKeyboardButton('🔙 Back to Main', callback_data='back_to_main'))
    return markup

def create_admin_settings_menu():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.row(
        types.InlineKeyboardButton('📊 System Info', callback_data='system_info'),
        types.InlineKeyboardButton('📈 Bot Performance', callback_data='bot_performance')
    )
    markup.row(
        types.InlineKeyboardButton('🧹 Cleanup Files', callback_data='cleanup_files'),
        types.InlineKeyboardButton('📋 Installation Logs', callback_data='install_logs')
    )
    markup.row(types.InlineKeyboardButton('🔙 Back to Main', callback_data='back_to_main'))
    return markup

def create_mandatory_channels_menu():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.row(
        types.InlineKeyboardButton('➕ Add Channel', callback_data='add_mandatory_channel'),
        types.InlineKeyboardButton('➖ Remove Channel', callback_data='remove_mandatory_channel')
    )
    markup.row(types.InlineKeyboardButton('📋 List Channels', callback_data='list_mandatory_channels'))
    markup.row(types.InlineKeyboardButton('🔙 Back to Main', callback_data='back_to_main'))
    return markup

# --- Security Check Functions (Simplified) ---
def check_code_security(file_path, file_type):
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        
        dangerous_patterns = [
            r'\bos\.system\b', r'\bexec\b', r'\beval\b', r'\bsubprocess\b',
            r'\b__import__\b', r'\bcompile\b', r'\bos\.remove\b', r'\bshutil\.rmtree\b'
        ]
        
        for pattern in dangerous_patterns:
            if re.search(pattern, content, re.IGNORECASE):
                return False, f"Code contains dangerous command"
        return True, "Code is safe"
    except:
        return True, "Could not scan"

def scan_zip_security(zip_path):
    try:
        dangerous_patterns = [r'\bos\.system\b', r'\bexec\b', r'\beval\b', r'\bsubprocess\b']
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            for file_info in zip_ref.infolist():
                if file_info.filename.endswith(('.py', '.js')):
                    with zip_ref.open(file_info.filename) as f:
                        try:
                            content = f.read().decode('utf-8', errors='ignore')
                            for pattern in dangerous_patterns:
                                if re.search(pattern, content, re.IGNORECASE):
                                    return False, f"Dangerous code in {file_info.filename}"
                        except:
                            continue
        return True, "Archive is safe"
    except:
        return True, "Could not scan"

# --- Module Installation ---
TELEGRAM_MODULES = {
    'telebot': 'pyTelegramBotAPI',
    'requests': 'requests',
    'bs4': 'beautifulsoup4',
    'pillow': 'Pillow',
    'cv2': 'opencv-python',
    'yaml': 'PyYAML',
    'dotenv': 'python-dotenv',
    'psutil': 'psutil',
    'telethon': 'telethon',  # NEW: for Telethon support
    'asyncio': None,
    'pytz': 'pytz',
}

def attempt_install_pip(module_name, message, manual_request=False):
    package_name = TELEGRAM_MODULES.get(module_name.lower(), module_name)
    if package_name is None:
        return False, "Core module - no installation needed"
    
    try:
        bot.reply_to(message, f"🔄 Installing `{package_name}`...", parse_mode='Markdown')
        command = [sys.executable, '-m', 'pip', 'install', package_name]
        result = subprocess.run(command, capture_output=True, text=True, check=False, encoding='utf-8', errors='ignore')
        
        if result.returncode == 0:
            success_msg = f"✅ Package `{package_name}` installed successfully."
            bot.reply_to(message, success_msg, parse_mode='Markdown')
            save_install_log(message.from_user.id, module_name, package_name, "success", result.stdout)
            return True, result.stdout
        else:
            error_msg = f"❌ Failed to install `{package_name}`"
            bot.reply_to(message, error_msg, parse_mode='Markdown')
            save_install_log(message.from_user.id, module_name, package_name, "failed", result.stderr)
            return False, result.stderr
    except Exception as e:
        error_msg = f"❌ Error: {str(e)}"
        bot.reply_to(message, error_msg)
        save_install_log(message.from_user.id, module_name, package_name, "error", error_msg)
        return False, error_msg

def attempt_install_npm(module_name, user_folder, message, manual_request=False):
    try:
        bot.reply_to(message, f"🔄 Installing Node package `{module_name}`...", parse_mode='Markdown')
        command = ['npm', 'install', module_name]
        result = subprocess.run(command, capture_output=True, text=True, check=False, cwd=user_folder, encoding='utf-8', errors='ignore')
        
        if result.returncode == 0:
            success_msg = f"✅ Node package `{module_name}` installed."
            bot.reply_to(message, success_msg, parse_mode='Markdown')
            save_install_log(message.from_user.id, module_name, module_name, "success", result.stdout)
            return True, result.stdout
        else:
            error_msg = f"❌ Failed to install Node package `{module_name}`"
            bot.reply_to(message, error_msg, parse_mode='Markdown')
            save_install_log(message.from_user.id, module_name, module_name, "failed", result.stderr)
            return False, result.stderr
    except FileNotFoundError:
        error_msg = "❌ 'npm' not found"
        bot.reply_to(message, error_msg)
        return False, error_msg
    except Exception as e:
        error_msg = f"❌ Error: {str(e)}"
        bot.reply_to(message, error_msg)
        return False, error_msg

def manual_install_module_init(message):
    user_id = message.from_user.id
    if is_user_banned(user_id):
        bot.reply_to(message, "❌ You are banned from using this bot.")
        return
    
    is_subscribed, not_joined = check_mandatory_subscription(user_id)
    if not is_subscribed and user_id not in admin_ids:
        subscription_message, markup = create_subscription_check_message(not_joined)
        bot.reply_to(message, subscription_message, reply_markup=markup, parse_mode='Markdown')
        return
    
    if bot_locked and user_id not in admin_ids:
        bot.reply_to(message, "⚠️ Bot locked by admin.")
        return
    
    msg = bot.reply_to(message, "📦 Send module name to install (e.g., `requests`)\nFor Node.js: `npm:module_name`\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_manual_install_module)

def process_manual_install_module(message):
    user_id = message.from_user.id
    if is_user_banned(user_id):
        bot.reply_to(message, "❌ You are banned.")
        return
    
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "❌ Installation cancelled.")
        return
    
    module_name = message.text.strip()
    
    if module_name.lower().startswith('npm:'):
        module_name = module_name[4:].strip()
        user_folder = get_user_folder(user_id)
        attempt_install_npm(module_name, user_folder, message, manual_request=True)
    else:
        attempt_install_pip(module_name, message, manual_request=True)

# --- Script Running Functions ---
def run_script(script_path, script_owner_id, user_folder, file_name, message_obj_for_reply, attempt=1):
    max_attempts = 2
    if attempt > max_attempts:
        bot.reply_to(message_obj_for_reply, f"❌ Failed to run '{file_name}' after {max_attempts} attempts.")
        return

    script_key = f"{script_owner_id}_{file_name}"
    logger.info(f"Running Python script: {script_path}")

    try:
        if not os.path.exists(script_path):
            bot.reply_to(message_obj_for_reply, f"❌ Script '{file_name}' not found!")
            remove_user_file_db(script_owner_id, file_name)
            return

        if attempt == 1:
            check_command = [sys.executable, script_path]
            check_proc = None
            try:
                check_proc = subprocess.Popen(check_command, cwd=user_folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='ignore')
                stdout, stderr = check_proc.communicate(timeout=5)
                if check_proc.returncode != 0 and stderr:
                    match = re.search(r"ModuleNotFoundError: No module named '(.+?)'", stderr)
                    if match:
                        module_name = match.group(1)
                        success, _ = attempt_install_pip(module_name, message_obj_for_reply)
                        if success:
                            bot.reply_to(message_obj_for_reply, f"🔄 Retrying '{file_name}'...")
                            time.sleep(2)
                            threading.Thread(target=run_script, args=(script_path, script_owner_id, user_folder, file_name, message_obj_for_reply, attempt + 1)).start()
                            return
            except subprocess.TimeoutExpired:
                if check_proc:
                    check_proc.kill()
            except:
                pass
            finally:
                if check_proc and check_proc.poll() is None:
                    check_proc.kill()

        log_file_path = os.path.join(user_folder, f"{os.path.splitext(file_name)[0]}.log")
        log_file = open(log_file_path, 'w', encoding='utf-8', errors='ignore')
        
        process = subprocess.Popen(
            [sys.executable, script_path], cwd=user_folder, stdout=log_file, stderr=log_file,
            stdin=subprocess.PIPE, encoding='utf-8', errors='ignore'
        )
        
        bot_scripts[script_key] = {
            'process': process, 'log_file': log_file, 'file_name': file_name,
            'script_owner_id': script_owner_id, 'start_time': datetime.now(), 'type': 'py'
        }
        bot.reply_to(message_obj_for_reply, f"✅ Python script '{file_name}' started! (PID: {process.pid})")
        
    except Exception as e:
        bot.reply_to(message_obj_for_reply, f"❌ Error: {str(e)}")

def run_js_script(script_path, script_owner_id, user_folder, file_name, message_obj_for_reply, attempt=1):
    max_attempts = 2
    if attempt > max_attempts:
        bot.reply_to(message_obj_for_reply, f"❌ Failed to run '{file_name}' after {max_attempts} attempts.")
        return

    script_key = f"{script_owner_id}_{file_name}"
    logger.info(f"Running JS script: {script_path}")

    try:
        if not os.path.exists(script_path):
            bot.reply_to(message_obj_for_reply, f"❌ Script '{file_name}' not found!")
            remove_user_file_db(script_owner_id, file_name)
            return

        if attempt == 1:
            check_command = ['node', script_path]
            check_proc = None
            try:
                check_proc = subprocess.Popen(check_command, cwd=user_folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='ignore')
                stdout, stderr = check_proc.communicate(timeout=5)
                if check_proc.returncode != 0 and stderr:
                    match = re.search(r"Cannot find module '(.+?)'", stderr)
                    if match:
                        module_name = match.group(1)
                        if not module_name.startswith('.') and not module_name.startswith('/'):
                            success, _ = attempt_install_npm(module_name, user_folder, message_obj_for_reply)
                            if success:
                                bot.reply_to(message_obj_for_reply, f"🔄 Retrying '{file_name}'...")
                                time.sleep(2)
                                threading.Thread(target=run_js_script, args=(script_path, script_owner_id, user_folder, file_name, message_obj_for_reply, attempt + 1)).start()
                                return
            except subprocess.TimeoutExpired:
                if check_proc:
                    check_proc.kill()
            except:
                pass
            finally:
                if check_proc and check_proc.poll() is None:
                    check_proc.kill()

        log_file_path = os.path.join(user_folder, f"{os.path.splitext(file_name)[0]}.log")
        log_file = open(log_file_path, 'w', encoding='utf-8', errors='ignore')
        
        process = subprocess.Popen(
            ['node', script_path], cwd=user_folder, stdout=log_file, stderr=log_file,
            stdin=subprocess.PIPE, encoding='utf-8', errors='ignore'
        )
        
        bot_scripts[script_key] = {
            'process': process, 'log_file': log_file, 'file_name': file_name,
            'script_owner_id': script_owner_id, 'start_time': datetime.now(), 'type': 'js'
        }
        bot.reply_to(message_obj_for_reply, f"✅ JS script '{file_name}' started! (PID: {process.pid})")
        
    except Exception as e:
        bot.reply_to(message_obj_for_reply, f"❌ Error: {str(e)}")

# --- File Handling ---
def handle_py_file(file_path, script_owner_id, user_folder, file_name, message):
    try:
        save_user_file(script_owner_id, file_name, 'py')
        threading.Thread(target=run_script, args=(file_path, script_owner_id, user_folder, file_name, message)).start()
    except Exception as e:
        bot.reply_to(message, f"❌ Error: {str(e)}")

def handle_js_file(file_path, script_owner_id, user_folder, file_name, message):
    try:
        save_user_file(script_owner_id, file_name, 'js')
        threading.Thread(target=run_js_script, args=(file_path, script_owner_id, user_folder, file_name, message)).start()
    except Exception as e:
        bot.reply_to(message, f"❌ Error: {str(e)}")

def process_zip_file(zip_path, user_id, user_folder, file_name_zip, message, temp_dir=None):
    cleanup_temp = False
    if temp_dir is None:
        temp_dir = tempfile.mkdtemp(prefix=f"user_{user_id}_zip_")
        cleanup_temp = True
        
    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(temp_dir)

        extracted_items = os.listdir(temp_dir)
        py_files = [f for f in extracted_items if f.endswith('.py')]
        js_files = [f for f in extracted_items if f.endswith('.js')]
        req_file = 'requirements.txt' if 'requirements.txt' in extracted_items else None
        pkg_json = 'package.json' if 'package.json' in extracted_items else None

        if req_file:
            req_path = os.path.join(temp_dir, req_file)
            bot.reply_to(message, f"🔄 Installing Python deps...")
            try:
                command = [sys.executable, '-m', 'pip', 'install', '-r', req_path]
                subprocess.run(command, capture_output=True, text=True, check=True, encoding='utf-8', errors='ignore')
                bot.reply_to(message, f"✅ Python deps installed.")
            except:
                bot.reply_to(message, f"⚠️ Some deps may have failed.")

        if pkg_json:
            bot.reply_to(message, f"🔄 Installing Node deps...")
            try:
                command = ['npm', 'install']
                subprocess.run(command, capture_output=True, text=True, check=True, cwd=temp_dir, encoding='utf-8', errors='ignore')
                bot.reply_to(message, f"✅ Node deps installed.")
            except:
                bot.reply_to(message, f"⚠️ Node deps may have failed.")

        main_script_name = None
        file_type = None
        preferred_py = ['main.py', 'bot.py', 'app.py', 'telegram_bot.py']
        preferred_js = ['index.js', 'main.js', 'bot.js', 'app.js']
        
        for p in preferred_py:
            if p in py_files:
                main_script_name = p
                file_type = 'py'
                break
        if not main_script_name:
            for p in preferred_js:
                if p in js_files:
                    main_script_name = p
                    file_type = 'js'
                    break
        if not main_script_name:
            if py_files:
                main_script_name = py_files[0]
                file_type = 'py'
            elif js_files:
                main_script_name = js_files[0]
                file_type = 'js'

        if not main_script_name:
            bot.reply_to(message, "❌ No `.py` or `.js` script found!")
            return

        for item_name in os.listdir(temp_dir):
            src_path = os.path.join(temp_dir, item_name)
            dest_path = os.path.join(user_folder, item_name)
            if os.path.exists(dest_path):
                if os.path.isdir(dest_path):
                    shutil.rmtree(dest_path)
                else:
                    os.remove(dest_path)
            shutil.move(src_path, dest_path)

        save_user_file(user_id, main_script_name, file_type)
        main_script_path = os.path.join(user_folder, main_script_name)
        bot.reply_to(message, f"✅ Files extracted. Starting `{main_script_name}`...", parse_mode='Markdown')

        if file_type == 'py':
            threading.Thread(target=run_script, args=(main_script_path, user_id, user_folder, main_script_name, message)).start()
        elif file_type == 'js':
            threading.Thread(target=run_js_script, args=(main_script_path, user_id, user_folder, main_script_name, message)).start()
             
    except Exception as e:
        bot.reply_to(message, f"❌ Error: {str(e)}")
    finally:
        if cleanup_temp and temp_dir and os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
            except:
                pass

def handle_zip_file(downloaded_file_content, file_name_zip, message):
    user_id = message.from_user.id
    user_folder = get_user_folder(user_id)
    temp_dir = None
    
    try:
        temp_dir = tempfile.mkdtemp(prefix=f"user_{user_id}_zip_")
        zip_path = os.path.join(temp_dir, file_name_zip)
        with open(zip_path, 'wb') as new_file:
            new_file.write(downloaded_file_content)
        
        is_safe, security_msg = scan_zip_security(zip_path)
        if not is_safe:
            security_warning_msg = f"🚨 File needs approval:\n👤 User: {user_id}\n📁 File: {file_name_zip}\n⚠️ Reason: {security_msg}"
            markup = types.InlineKeyboardMarkup()
            markup.row(
                types.InlineKeyboardButton("✅ Approve", callback_data=f"approve_zip_{user_id}_{file_name_zip}"),
                types.InlineKeyboardButton("❌ Reject", callback_data=f"reject_zip_{user_id}_{file_name_zip}")
            )
            for admin_id in admin_ids:
                try:
                    bot.send_message(admin_id, security_warning_msg, reply_markup=markup)
                except:
                    pass
            
            if user_id not in pending_zip_files:
                pending_zip_files[user_id] = {}
            pending_zip_files[user_id][file_name_zip] = downloaded_file_content
            
            bot.reply_to(message, f"⏳ File under security review. You will be notified upon approval.")
            return

        process_zip_file(zip_path, user_id, user_folder, file_name_zip, message, temp_dir)
        
    except Exception as e:
        bot.reply_to(message, f"❌ Error: {str(e)}")
    finally:
        if temp_dir and os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
            except:
                pass

# --- Command Handlers ---
@bot.message_handler(commands=['start'])
def command_send_welcome(message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    user_name = message.from_user.first_name

    if is_user_banned(user_id):
        bot.send_message(chat_id, "❌ You are banned from using this bot.")
        return

    is_subscribed, not_joined = check_mandatory_subscription(user_id)
    if not is_subscribed and user_id not in admin_ids:
        subscription_message, markup = create_subscription_check_message(not_joined)
        bot.send_message(chat_id, subscription_message, reply_markup=markup, parse_mode='Markdown')
        return

    if bot_locked and user_id not in admin_ids:
        bot.send_message(chat_id, "⚠️ Bot locked by admin. Try later.")
        return

    if user_id not in active_users:
        add_active_user(user_id)

    file_limit = get_user_file_limit(user_id)
    current_files = get_user_file_count(user_id)
    limit_str = str(file_limit) if file_limit != float('inf') else "Unlimited"
    
    if user_id == OWNER_ID:
        user_status = "👑 Owner"
    elif user_id in admin_ids:
        user_status = "🛡️ Admin"
    elif user_id in user_subscriptions:
        expiry_date = user_subscriptions[user_id].get('expiry')
        if expiry_date and expiry_date > datetime.now():
            user_status = "⭐ Premium"
        else:
            user_status = "🆓 Free User"
            remove_subscription_db(user_id)
    else:
        user_status = "🆓 Free User"

    welcome_msg_text = (f"〽️ Welcome, {user_name}!\n\n🆔 Your User ID: `{user_id}`\n"
                        f"🔰 Your Status: {user_status}\n"
                        f"📁 Files Uploaded: {current_files} / {limit_str}\n"
                        f"💬 Type Commands Active: {len(get_user_type_commands(user_id))}\n\n"
                        f"🤖 Host & run Python (`.py`) or JS (`.js`) scripts.\n"
                        f"📦 Manual module installation available\n"
                        f"💬 Create custom auto-reply commands!\n\n"
                        f"👇 Use buttons or type commands.")
    
    main_reply_markup = create_reply_keyboard_main_menu(user_id)
    bot.send_message(chat_id, welcome_msg_text, reply_markup=main_reply_markup, parse_mode='Markdown')

@bot.message_handler(commands=['help'])
def command_help(message):
    help_text = """
🤖 **Hosting Bot Help Guide**

**📌 Basic Commands:**
• /start - Start the bot
• /help - Show help message

**📁 File Management:**
• Upload `.py` or `.js` files directly
• Upload `.zip` archives with multiple files

**💬 Type Commands (NEW):**
• Create custom auto-reply commands
• Example: When someone types "hi", bot replies "Hello!"
• Supports wildcard `*` (e.g., "hello *")
• Manage via "💬 Type Command" button

**📦 Module Installation:**
• Auto-install missing Python/Node modules
• Manual install via "📦 Manual Install" button

**Support:** @dark_edits_999
"""
    bot.reply_to(message, help_text, parse_mode='Markdown')

# NEW: Message handler for Type Commands (auto-reply)
@bot.message_handler(
    func=lambda message: (
        message.text
        and not message.text.startswith('/')
        and message.text not in [
            "📤 Upload File",
            "📂 Check Files",
            "⚡ Bot Speed",
            "📊 Statistics",
            "💬 Type Command",
            "📞 Contact Owner",
            "📦 Manual Install",
            "🆘 Help",
            "💳 Subscriptions",
            "📢 Broadcast",
            "🔒 Lock Bot",
            "🟢 Running All Code",
            "👑 Admin Panel",
            "📢 Channel Add",
            "👥 User Management",
            "🛠️ Manual Install",
            "⚙️ Settings"
        ]
    ),
    content_types=['text']
)
def handle_type_commands(message):
    user_id = message.from_user.id

    if is_user_banned(user_id):
        return

    response = check_type_command(user_id, message.text)

    if response:
        bot.reply_to(message, response)

@bot.message_handler(func=lambda message: message.text in ["📢 Updates Channel", "/updateschannel"])
def updates_channel(message):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton('📢 Updates Channel', url=f'https://t.me/{UPDATE_CHANNEL.replace("@", "")}'))
    bot.reply_to(message, "Visit our Updates Channel:", reply_markup=markup)

@bot.message_handler(func=lambda message: message.text in ["📤 Upload File", "/uploadfile"])
def upload_file(message):
    user_id = message.from_user.id
    if is_user_banned(user_id):
        bot.reply_to(message, "❌ You are banned.")
        return
    
    is_subscribed, not_joined = check_mandatory_subscription(user_id)
    if not is_subscribed and user_id not in admin_ids:
        subscription_message, markup = create_subscription_check_message(not_joined)
        bot.reply_to(message, subscription_message, reply_markup=markup, parse_mode='Markdown')
        return
        
    if bot_locked and user_id not in admin_ids:
        bot.reply_to(message, "⚠️ Bot locked.")
        return

    file_limit = get_user_file_limit(user_id)
    current_files = get_user_file_count(user_id)
    if current_files >= file_limit:
        limit_str = str(file_limit) if file_limit != float('inf') else "Unlimited"
        bot.reply_to(message, f"⚠️ File limit ({current_files}/{limit_str}) reached.")
        return
    bot.reply_to(message, "📤 Send your Python (`.py`), JS (`.js`), or ZIP (`.zip`) file.")

@bot.message_handler(func=lambda message: message.text in ["📂 Check Files", "/checkfiles"])
def check_files(message):
    user_id = message.from_user.id
    if is_user_banned(user_id):
        bot.reply_to(message, "❌ You are banned.")
        return
    
    is_subscribed, not_joined = check_mandatory_subscription(user_id)
    if not is_subscribed and user_id not in admin_ids:
        subscription_message, markup = create_subscription_check_message(not_joined)
        bot.reply_to(message, subscription_message, reply_markup=markup, parse_mode='Markdown')
        return
        
    user_files_list = user_files.get(user_id, [])
    if not user_files_list:
        bot.reply_to(message, "📂 Your files:\n\n(No files uploaded yet)")
        return
    
    markup = types.InlineKeyboardMarkup(row_width=1)
    for file_name, file_type in sorted(user_files_list):
        is_running = is_bot_running(user_id, file_name)
        status_icon = "🟢 Running" if is_running else "🔴 Stopped"
        btn_text = f"{file_name} ({file_type}) - {status_icon}"
        markup.add(types.InlineKeyboardButton(btn_text, callback_data=f'file_{user_id}_{file_name}'))
    bot.reply_to(message, "📂 Your files:\nClick to manage.", reply_markup=markup, parse_mode='Markdown')

@bot.message_handler(func=lambda message: message.text in ["⚡ Bot Speed", "/botspeed"])
def bot_speed(message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if is_user_banned(user_id):
        bot.reply_to(message, "❌ You are banned.")
        return
    
    is_subscribed, not_joined = check_mandatory_subscription(user_id)
    if not is_subscribed and user_id not in admin_ids:
        subscription_message, markup = create_subscription_check_message(not_joined)
        bot.reply_to(message, subscription_message, reply_markup=markup, parse_mode='Markdown')
        return
        
    start_time = time.time()
    wait_msg = bot.reply_to(message, "🏃 Testing speed...")
    response_time = round((time.time() - start_time) * 1000, 2)
    status = "🔓 Unlocked" if not bot_locked else "🔒 Locked"
    speed_msg = f"⚡ Bot Speed & Status:\n\n⏱️ Response Time: {response_time} ms\n🚦 Bot Status: {status}"
    bot.edit_message_text(speed_msg, chat_id, wait_msg.message_id)

@bot.message_handler(func=lambda message: message.text in ["📊 Statistics", "/statistics", "/status"])
def statistics(message):
    user_id = message.from_user.id
    
    if is_user_banned(user_id):
        bot.reply_to(message, "❌ You are banned.")
        return
    
    is_subscribed, not_joined = check_mandatory_subscription(user_id)
    if not is_subscribed and user_id not in admin_ids:
        subscription_message, markup = create_subscription_check_message(not_joined)
        bot.reply_to(message, subscription_message, reply_markup=markup, parse_mode='Markdown')
        return
        
    total_users = len(active_users)
    total_files = sum(len(files) for files in user_files.values())
    running_bots = len(bot_scripts)
    total_type_commands = sum(len(cmds) for cmds in type_commands.values())
    
    stats_msg = (f"📊 Bot Statistics:\n\n"
                 f"👥 Total Users: {total_users}\n"
                 f"🚫 Banned Users: {len(banned_users)}\n"
                 f"📂 Total Files: {total_files}\n"
                 f"🟢 Running Bots: {running_bots}\n"
                 f"💬 Type Commands: {total_type_commands}\n"
                 f"🔒 Bot Status: {'🔴 Locked' if bot_locked else '🟢 Unlocked'}")
    bot.reply_to(message, stats_msg)

@bot.message_handler(func=lambda message: message.text in ["💬 Type Command", "/typecommand"])
def type_command_menu_handler(message):
    user_id = message.from_user.id
    
    if is_user_banned(user_id):
        bot.reply_to(message, "❌ You are banned.")
        return
    
    is_subscribed, not_joined = check_mandatory_subscription(user_id)
    if not is_subscribed and user_id not in admin_ids:
        subscription_message, markup = create_subscription_check_message(not_joined)
        bot.reply_to(message, subscription_message, reply_markup=markup, parse_mode='Markdown')
        return
    
    bot.reply_to(message, "💬 **Type Command Manager**\n\nCreate custom auto-reply commands.\nWhen someone types a specific word/phrase, bot will auto-reply!", 
                 reply_markup=create_type_command_menu(user_id), parse_mode='Markdown')

@bot.message_handler(func=lambda message: message.text in ["📞 Contact Owner", "/contactowner"])
def contact_owner(message):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton('📞 Contact Owner', url=f'https://t.me/{YOUR_USERNAME.replace("@", "")}'))
    bot.reply_to(message, "Click to contact Owner:", reply_markup=markup)

@bot.message_handler(func=lambda message: message.text in ["📦 Manual Install", "/manualinstall"])
def manual_install(message):
    manual_install_module_init(message)

@bot.message_handler(func=lambda message: message.text in ["🆘 Help"])
def help_command(message):
    command_help(message)

# --- Admin Command Handlers ---
@bot.message_handler(func=lambda message: message.text in ["💳 Subscriptions", "/subscriptions"])
def subscriptions_panel(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin permissions required.")
        return
    bot.reply_to(message, "💳 Subscription Management", reply_markup=create_subscription_menu())

@bot.message_handler(func=lambda message: message.text in ["📢 Broadcast", "/broadcast"])
def broadcast_init(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin permissions required.")
        return
    msg = bot.reply_to(message, "📢 Send message to broadcast.\n/cancel to abort.")
    bot.register_next_step_handler(msg, process_broadcast_message)

def process_broadcast_message(message):
    user_id = message.from_user.id
    if user_id not in admin_ids:
        bot.reply_to(message, "⚠️ Not authorized.")
        return
    if message.text and message.text.lower() == '/cancel':
        bot.reply_to(message, "Broadcast cancelled.")
        return

    broadcast_content = message.text
    if not broadcast_content:
        bot.reply_to(message, "⚠️ Cannot broadcast empty message.")
        return

    target_count = len(active_users)
    markup = types.InlineKeyboardMarkup()
    markup.row(types.InlineKeyboardButton("✅ Confirm", callback_data=f"confirm_broadcast_{message.message_id}"),
               types.InlineKeyboardButton("❌ Cancel", callback_data="cancel_broadcast"))

    preview_text = broadcast_content[:500]
    bot.reply_to(message, f"⚠️ Confirm Broadcast to **{target_count}** users:\n\n{preview_text}", 
                 reply_markup=markup, parse_mode='Markdown')

@bot.message_handler(func=lambda message: message.text in ["🔒 Lock Bot", "/lockbot"])
def toggle_lock_bot(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin permissions required.")
        return
    global bot_locked
    bot_locked = not bot_locked
    status = "locked" if bot_locked else "unlocked"
    bot.reply_to(message, f"🔒 Bot has been {status}.")

@bot.message_handler(func=lambda message: message.text in ["🟢 Running All Code", "/runningallcode"])
def run_all_scripts(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin permissions required.")
        return

    bot.reply_to(message, "⏳ Starting all scripts...")
    started_count = 0
    
    for target_user_id, files_for_user in list(user_files.items()):
        if not files_for_user:
            continue
        user_folder = get_user_folder(target_user_id)
        for file_name, file_type in files_for_user:
            if not is_bot_running(target_user_id, file_name):
                file_path = os.path.join(user_folder, file_name)
                if os.path.exists(file_path):
                    if file_type == 'py':
                        threading.Thread(target=run_script, args=(file_path, target_user_id, user_folder, file_name, message)).start()
                        started_count += 1
                    elif file_type == 'js':
                        threading.Thread(target=run_js_script, args=(file_path, target_user_id, user_folder, file_name, message)).start()
                        started_count += 1
                    time.sleep(0.5)
    
    bot.reply_to(message, f"✅ Started {started_count} scripts.")

@bot.message_handler(func=lambda message: message.text in ["👑 Admin Panel", "/adminpanel"])
def admin_panel(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin permissions required.")
        return
    bot.reply_to(message, "👑 Admin Panel", reply_markup=create_admin_panel())

@bot.message_handler(func=lambda message: message.text in ["📢 Channel Add", "/managechannels"])
def manage_mandatory_channels(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin permissions required.")
        return
    bot.reply_to(message, "📢 Manage Mandatory Channels", reply_markup=create_mandatory_channels_menu())

@bot.message_handler(func=lambda message: message.text in ["👥 User Management", "/usermanagement"])
def user_management(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin permissions required.")
        return
    bot.reply_to(message, "👥 User Management", reply_markup=create_user_management_menu())

@bot.message_handler(func=lambda message: message.text in ["🛠️ Manual Install", "/admininstall"])
def admin_install(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin permissions required.")
        return
    msg = bot.reply_to(message, "🛠️ Enter user ID and module name (e.g., `123456789 requests`)\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_admin_install)

def process_admin_install(message):
    admin_id = message.from_user.id
    if admin_id not in admin_ids:
        bot.reply_to(message, "⚠️ Not authorized.")
        return
        
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "❌ Installation cancelled.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "⚠️ Format: `user_id module_name`")
            return
            
        user_id = int(parts[0])
        module_name = ' '.join(parts[1:])
        
        if module_name.lower().startswith('npm:'):
            module_name = module_name[4:].strip()
            user_folder = get_user_folder(user_id)
            success, log = attempt_install_npm(module_name, user_folder, message, manual_request=True)
        else:
            success, log = attempt_install_pip(module_name, message, manual_request=True)
        
        if success:
            try:
                bot.send_message(user_id, f"📦 Admin installed module `{module_name}` for you.")
            except:
                pass
    except:
        bot.reply_to(message, "⚠️ Invalid user ID.")

@bot.message_handler(func=lambda message: message.text in ["⚙️ Settings", "/adminsettings"])
def admin_settings(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin permissions required.")
        return
    bot.reply_to(message, "⚙️ Admin Settings", reply_markup=create_admin_settings_menu())

# --- Document Handler ---
@bot.message_handler(content_types=['document'])
def handle_file_upload(message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if is_user_banned(user_id):
        bot.reply_to(message, "❌ You are banned.")
        return
    
    is_subscribed, not_joined = check_mandatory_subscription(user_id)
    if not is_subscribed and user_id not in admin_ids:
        subscription_message, markup = create_subscription_check_message(not_joined)
        bot.reply_to(message, subscription_message, reply_markup=markup, parse_mode='Markdown')
        return

    doc = message.document
    file_name = doc.file_name
    if not file_name:
        bot.reply_to(message, "⚠️ No file name.")
        return
        
    file_ext = os.path.splitext(file_name)[1].lower()
    if file_ext not in ['.py', '.js', '.zip']:
        bot.reply_to(message, "⚠️ Only `.py`, `.js`, `.zip` allowed.")
        return

    if bot_locked and user_id not in admin_ids:
        bot.reply_to(message, "⚠️ Bot locked.")
        return

    file_limit = get_user_file_limit(user_id)
    current_files = get_user_file_count(user_id)
    if current_files >= file_limit:
        limit_str = str(file_limit) if file_limit != float('inf') else "Unlimited"
        bot.reply_to(message, f"⚠️ File limit ({current_files}/{limit_str}) reached.")
        return

    try:
        download_msg = bot.reply_to(message, f"⏳ Downloading `{file_name}`...")
        file_info = bot.get_file(doc.file_id)
        downloaded_content = bot.download_file(file_info.file_path)
        bot.edit_message_text(f"✅ Downloaded. Processing...", chat_id, download_msg.message_id)
        
        user_folder = get_user_folder(user_id)

        if file_ext == '.zip':
            handle_zip_file(downloaded_content, file_name, message)
        else:
            file_path = os.path.join(user_folder, file_name)
            with open(file_path, 'wb') as f:
                f.write(downloaded_content)
            
            is_safe, security_msg = check_code_security(file_path, file_ext[1:])
            if not is_safe:
                security_warning_msg = f"🚨 File needs approval:\n👤 User: {user_id}\n📁 File: {file_name}\n⚠️ Reason: {security_msg}"
                markup = types.InlineKeyboardMarkup()
                markup.row(
                    types.InlineKeyboardButton("✅ Approve", callback_data=f"approve_file_{user_id}_{file_name}"),
                    types.InlineKeyboardButton("❌ Reject", callback_data=f"reject_file_{user_id}_{file_name}")
                )
                for admin_id in admin_ids:
                    try:
                        bot.send_message(admin_id, security_warning_msg, reply_markup=markup)
                    except:
                        pass
                bot.reply_to(message, f"⏳ File under security review.")
                return
                
            if file_ext == '.js':
                handle_js_file(file_path, user_id, user_folder, file_name, message)
            elif file_ext == '.py':
                handle_py_file(file_path, user_id, user_folder, file_name, message)
                
    except Exception as e:
        bot.reply_to(message, f"❌ Error: {str(e)}")

# --- Callback Query Handlers ---
@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    user_id = call.from_user.id
    data = call.data
    logger.info(f"Callback: {data} from {user_id}")

    if is_user_banned(user_id) and data not in ['back_to_main', 'check_subscription_status']:
        bot.answer_callback_query(call.id, "❌ You are banned.", show_alert=True)
        return

    if data not in ['check_subscription_status', 'back_to_main', 'manual_install', 'type_command_menu']:
        is_subscribed, not_joined = check_mandatory_subscription(user_id)
        if not is_subscribed and user_id not in admin_ids:
            subscription_message, markup = create_subscription_check_message(not_joined)
            bot.answer_callback_query(call.id)
            try:
                bot.edit_message_text(subscription_message, call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='Markdown')
            except:
                pass
            return

    if bot_locked and user_id not in admin_ids and data not in ['back_to_main', 'speed', 'stats', 'check_subscription_status', 'type_command_menu']:
        bot.answer_callback_query(call.id, "⚠️ Bot locked.", show_alert=True)
        return
        
    try:
        # User callbacks
        if data == 'upload':
            upload_callback(call)
        elif data == 'check_files':
            check_files_callback(call)
        elif data.startswith('file_'):
            file_control_callback(call)
        elif data.startswith('start_'):
            start_bot_callback(call)
        elif data.startswith('stop_'):
            stop_bot_callback(call)
        elif data.startswith('restart_'):
            restart_bot_callback(call)
        elif data.startswith('delete_'):
            delete_bot_callback(call)
        elif data.startswith('logs_'):
            logs_bot_callback(call)
        elif data == 'speed':
            speed_callback(call)
        elif data == 'back_to_main':
            back_to_main_callback(call)
        elif data == 'manual_install':
            manual_install_callback(call)
        elif data == 'type_command_menu':
            type_command_menu_callback(call)
        elif data == 'add_type_command':
            add_type_command_callback(call)
        elif data == 'list_type_commands':
            list_type_commands_callback(call)
        elif data == 'manage_type_commands':
            manage_type_commands_callback(call)
        elif data.startswith('toggle_cmd_'):
            toggle_type_command_callback(call)
        elif data.startswith('delete_cmd_'):
            delete_type_command_callback(call)
        elif data == 'stats':
            stats_callback(call)
        elif data == 'check_subscription_status':
            check_subscription_status_callback(call)
            
        # Admin callbacks
        elif data == 'subscription':
            admin_required_callback(call, subscription_callback)
        elif data == 'lock_bot':
            admin_required_callback(call, lock_bot_callback)
        elif data == 'unlock_bot':
            admin_required_callback(call, unlock_bot_callback)
        elif data == 'run_all_scripts':
            admin_required_callback(call, run_all_scripts_callback)
        elif data == 'broadcast':
            admin_required_callback(call, broadcast_callback)
        elif data == 'admin_panel':
            admin_required_callback(call, admin_panel_callback)
        elif data == 'add_admin':
            owner_required_callback(call, add_admin_callback)
        elif data == 'remove_admin':
            owner_required_callback(call, remove_admin_callback)
        elif data == 'list_admins':
            admin_required_callback(call, list_admins_callback)
        elif data == 'user_management':
            admin_required_callback(call, user_management_callback)
        elif data == 'ban_user':
            admin_required_callback(call, ban_user_callback)
        elif data == 'unban_user':
            admin_required_callback(call, unban_user_callback)
        elif data == 'user_info':
            admin_required_callback(call, user_info_callback)
        elif data == 'all_users':
            admin_required_callback(call, all_users_callback)
        elif data == 'set_user_limit':
            admin_required_callback(call, set_user_limit_callback)
        elif data == 'remove_user_limit':
            admin_required_callback(call, remove_user_limit_callback)
        elif data == 'admin_settings':
            admin_required_callback(call, admin_settings_callback)
        elif data == 'system_info':
            admin_required_callback(call, system_info_callback)
        elif data == 'bot_performance':
            admin_required_callback(call, bot_performance_callback)
        elif data == 'cleanup_files':
            admin_required_callback(call, cleanup_files_callback)
        elif data == 'install_logs':
            admin_required_callback(call, install_logs_callback)
        elif data == 'admin_install':
            admin_required_callback(call, admin_install_callback)
        elif data == 'manage_mandatory_channels':
            admin_required_callback(call, manage_mandatory_channels_callback)
        elif data == 'add_mandatory_channel':
            admin_required_callback(call, add_mandatory_channel_callback)
        elif data == 'remove_mandatory_channel':
            admin_required_callback(call, remove_mandatory_channel_callback)
        elif data == 'list_mandatory_channels':
            admin_required_callback(call, list_mandatory_channels_callback)
        elif data.startswith('remove_channel_'):
            admin_required_callback(call, process_remove_channel)
        elif data == 'browse_users_files':
            admin_required_callback(call, browse_users_files_callback)
        elif data.startswith('admin_view_user_files_'):
            admin_required_callback(call, admin_view_user_files_callback)
        elif data.startswith('admin_control_file_'):
            admin_required_callback(call, admin_control_file_callback)
        elif data.startswith('admin_start_'):
            admin_required_callback(call, admin_start_file_callback)
        elif data.startswith('admin_stop_'):
            admin_required_callback(call, admin_stop_file_callback)
        elif data.startswith('admin_restart_'):
            admin_required_callback(call, admin_restart_file_callback)
        elif data.startswith('admin_delete_'):
            admin_required_callback(call, admin_delete_file_callback)
        elif data.startswith('admin_logs_'):
            admin_required_callback(call, admin_logs_file_callback)
        elif data.startswith('confirm_broadcast_'):
            handle_confirm_broadcast(call)
        elif data == 'cancel_broadcast':
            handle_cancel_broadcast(call)
        elif data.startswith('approve_file_'):
            admin_required_callback(call, process_approve_file)
        elif data.startswith('reject_file_'):
            admin_required_callback(call, process_reject_file)
        elif data.startswith('approve_zip_'):
            admin_required_callback(call, process_approve_zip)
        elif data.startswith('reject_zip_'):
            admin_required_callback(call, process_reject_zip)
        else:
            bot.answer_callback_query(call.id, "Unknown action.")
            
    except Exception as e:
        logger.error(f"Callback error: {e}")
        bot.answer_callback_query(call.id, "Error occurred.", show_alert=True)

# --- Callback Functions Implementation ---
def admin_required_callback(call, func):
    if call.from_user.id not in admin_ids:
        bot.answer_callback_query(call.id, "⚠️ Admin only.", show_alert=True)
        return
    func(call)

def owner_required_callback(call, func):
    if call.from_user.id != OWNER_ID:
        bot.answer_callback_query(call.id, "⚠️ Owner only.", show_alert=True)
        return
    func(call)

def upload_callback(call):
    user_id = call.from_user.id
    file_limit = get_user_file_limit(user_id)
    current_files = get_user_file_count(user_id)
    if current_files >= file_limit:
        limit_str = str(file_limit) if file_limit != float('inf') else "Unlimited"
        bot.answer_callback_query(call.id, f"⚠️ File limit ({current_files}/{limit_str}) reached.", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "📤 Send your Python (`.py`), JS (`.js`), or ZIP (`.zip`) file.")

def check_files_callback(call):
    user_id = call.from_user.id
    user_files_list = user_files.get(user_id, [])
    if not user_files_list:
        bot.answer_callback_query(call.id, "⚠️ No files.", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    markup = types.InlineKeyboardMarkup(row_width=1)
    for file_name, file_type in sorted(user_files_list):
        is_running = is_bot_running(user_id, file_name)
        status_icon = "🟢 Running" if is_running else "🔴 Stopped"
        btn_text = f"{file_name} ({file_type}) - {status_icon}"
        markup.add(types.InlineKeyboardButton(btn_text, callback_data=f'file_{user_id}_{file_name}'))
    markup.add(types.InlineKeyboardButton("🔙 Back", callback_data='back_to_main'))
    bot.edit_message_text("📂 Your files:", call.message.chat.id, call.message.message_id, reply_markup=markup)

def file_control_callback(call):
    try:
        _, script_owner_id_str, file_name = call.data.split('_', 2)
        script_owner_id = int(script_owner_id_str)
        requesting_user_id = call.from_user.id

        if not (requesting_user_id == script_owner_id or requesting_user_id in admin_ids):
            bot.answer_callback_query(call.id, "⚠️ You can only manage your own files.", show_alert=True)
            return

        user_files_list = user_files.get(script_owner_id, [])
        if not any(f[0] == file_name for f in user_files_list):
            bot.answer_callback_query(call.id, "⚠️ File not found.", show_alert=True)
            return

        bot.answer_callback_query(call.id)
        is_running = is_bot_running(script_owner_id, file_name)
        file_type = next((f[1] for f in user_files_list if f[0] == file_name), '?')
        
        bot.edit_message_text(
            f"⚙️ Controls for: `{file_name}` ({file_type})\nStatus: {'🟢 Running' if is_running else '🔴 Stopped'}",
            call.message.chat.id, call.message.message_id,
            reply_markup=create_control_buttons(script_owner_id, file_name, is_running),
            parse_mode='Markdown'
        )
    except Exception as e:
        bot.answer_callback_query(call.id, "Error.", show_alert=True)

def start_bot_callback(call):
    try:
        _, script_owner_id_str, file_name = call.data.split('_', 2)
        script_owner_id = int(script_owner_id_str)
        requesting_user_id = call.from_user.id

        if not (requesting_user_id == script_owner_id or requesting_user_id in admin_ids):
            bot.answer_callback_query(call.id, "⚠️ Permission denied.", show_alert=True)
            return

        file_info = next((f for f in user_files.get(script_owner_id, []) if f[0] == file_name), None)
        if not file_info:
            bot.answer_callback_query(call.id, "⚠️ File not found.", show_alert=True)
            return

        if is_bot_running(script_owner_id, file_name):
            bot.answer_callback_query(call.id, "⚠️ Already running.", show_alert=True)
            return

        file_type = file_info[1]
        user_folder = get_user_folder(script_owner_id)
        file_path = os.path.join(user_folder, file_name)

        if not os.path.exists(file_path):
            bot.answer_callback_query(call.id, "⚠️ File missing.", show_alert=True)
            return

        bot.answer_callback_query(call.id, f"⏳ Starting...")
        
        if file_type == 'py':
            threading.Thread(target=run_script, args=(file_path, script_owner_id, user_folder, file_name, call.message)).start()
        elif file_type == 'js':
            threading.Thread(target=run_js_script, args=(file_path, script_owner_id, user_folder, file_name, call.message)).start()
            
    except Exception as e:
        bot.answer_callback_query(call.id, f"Error: {str(e)}", show_alert=True)

def stop_bot_callback(call):
    try:
        _, script_owner_id_str, file_name = call.data.split('_', 2)
        script_owner_id = int(script_owner_id_str)
        requesting_user_id = call.from_user.id

        if not (requesting_user_id == script_owner_id or requesting_user_id in admin_ids):
            bot.answer_callback_query(call.id, "⚠️ Permission denied.", show_alert=True)
            return

        script_key = f"{script_owner_id}_{file_name}"
        
        if script_key in bot_scripts:
            kill_process_tree(bot_scripts[script_key])
            del bot_scripts[script_key]
            bot.answer_callback_query(call.id, f"✅ Stopped {file_name}")
        else:
            bot.answer_callback_query(call.id, "⚠️ Not running.", show_alert=True)
            
    except Exception as e:
        bot.answer_callback_query(call.id, f"Error: {str(e)}", show_alert=True)

def restart_bot_callback(call):
    try:
        _, script_owner_id_str, file_name = call.data.split('_', 2)
        script_owner_id = int(script_owner_id_str)
        requesting_user_id = call.from_user.id

        if not (requesting_user_id == script_owner_id or requesting_user_id in admin_ids):
            bot.answer_callback_query(call.id, "⚠️ Permission denied.", show_alert=True)
            return

        script_key = f"{script_owner_id}_{file_name}"
        
        if script_key in bot_scripts:
            kill_process_tree(bot_scripts[script_key])
            del bot_scripts[script_key]
            time.sleep(1)
        
        # Start again
        start_bot_callback(call)
        
    except Exception as e:
        bot.answer_callback_query(call.id, f"Error: {str(e)}", show_alert=True)

def delete_bot_callback(call):
    try:
        _, script_owner_id_str, file_name = call.data.split('_', 2)
        script_owner_id = int(script_owner_id_str)
        requesting_user_id = call.from_user.id

        if not (requesting_user_id == script_owner_id or requesting_user_id in admin_ids):
            bot.answer_callback_query(call.id, "⚠️ Permission denied.", show_alert=True)
            return

        script_key = f"{script_owner_id}_{file_name}"
        
        if script_key in bot_scripts:
            kill_process_tree(bot_scripts[script_key])
            del bot_scripts[script_key]

        user_folder = get_user_folder(script_owner_id)
        file_path = os.path.join(user_folder, file_name)
        log_path = os.path.join(user_folder, f"{os.path.splitext(file_name)[0]}.log")
        
        if os.path.exists(file_path):
            os.remove(file_path)
        if os.path.exists(log_path):
            os.remove(log_path)
            
        remove_user_file_db(script_owner_id, file_name)
        bot.answer_callback_query(call.id, f"✅ Deleted {file_name}")
        bot.edit_message_text(f"🗑️ Deleted `{file_name}`", call.message.chat.id, call.message.message_id, parse_mode='Markdown')
        
    except Exception as e:
        bot.answer_callback_query(call.id, f"Error: {str(e)}", show_alert=True)

def logs_bot_callback(call):
    try:
        _, script_owner_id_str, file_name = call.data.split('_', 2)
        script_owner_id = int(script_owner_id_str)
        requesting_user_id = call.from_user.id

        if not (requesting_user_id == script_owner_id or requesting_user_id in admin_ids):
            bot.answer_callback_query(call.id, "⚠️ Permission denied.", show_alert=True)
            return

        user_folder = get_user_folder(script_owner_id)
        log_path = os.path.join(user_folder, f"{os.path.splitext(file_name)[0]}.log")
        
        if not os.path.exists(log_path):
            bot.answer_callback_query(call.id, "⚠️ No logs.", show_alert=True)
            return

        bot.answer_callback_query(call.id)
        
        with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
            log_content = f.read()[-3000:]  # Last 3000 chars
            
        if not log_content.strip():
            log_content = "(Log empty)"
            
        bot.send_message(call.message.chat.id, f"📜 Logs for `{file_name}`:\n```\n{log_content}\n```", parse_mode='Markdown')
        
    except Exception as e:
        bot.answer_callback_query(call.id, f"Error: {str(e)}", show_alert=True)

def speed_callback(call):
    start_time = time.time()
    bot.answer_callback_query(call.id)
    response_time = round((time.time() - start_time) * 1000, 2)
    status = "🔓 Unlocked" if not bot_locked else "🔒 Locked"
    speed_msg = f"⚡ Response Time: {response_time} ms\n🚦 Status: {status}"
    bot.edit_message_text(speed_msg, call.message.chat.id, call.message.message_id, reply_markup=create_main_menu_inline(call.from_user.id))

def back_to_main_callback(call):
    user_id = call.from_user.id
    file_limit = get_user_file_limit(user_id)
    current_files = get_user_file_count(user_id)
    limit_str = str(file_limit) if file_limit != float('inf') else "Unlimited"
    
    main_menu_text = f"〽️ Welcome back!\n📁 Files: {current_files} / {limit_str}\n👇 Use buttons:"
    bot.answer_callback_query(call.id)
    bot.edit_message_text(main_menu_text, call.message.chat.id, call.message.message_id,
                          reply_markup=create_main_menu_inline(user_id), parse_mode='Markdown')

def manual_install_callback(call):
    bot.answer_callback_query(call.id)
    manual_install_module_init(call.message)

# NEW: Type Command Callbacks
def type_command_menu_callback(call):
    bot.answer_callback_query(call.id)
    bot.edit_message_text("💬 **Type Command Manager**\n\nCreate custom auto-reply commands.\nWhen someone types a specific word/phrase, bot will auto-reply!", 
                          call.message.chat.id, call.message.message_id,
                          reply_markup=create_type_command_menu(call.from_user.id), parse_mode='Markdown')

def add_type_command_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, 
                           "📝 **Add Type Command**\n\n"
                           "Send command in format:\n"
                           "`pattern | response`\n\n"
                           "Example: `hi | Hello! How can I help you?`\n"
                           "Supports wildcard `*`: `hello * | Hi there!`\n\n"
                           "Type `/cancel` to cancel.")
    bot.register_next_step_handler(msg, process_add_type_command)

def process_add_type_command(message):
    user_id = message.from_user.id
    
    if message.text and message.text.lower() == '/cancel':
        bot.reply_to(message, "❌ Command creation cancelled.")
        return
    
    if '|' not in message.text:
        bot.reply_to(message, "⚠️ Invalid format. Use: `pattern | response`")
        return
    
    pattern, response = message.text.split('|', 1)
    pattern = pattern.strip().lower()
    response = response.strip()
    
    if not pattern or not response:
        bot.reply_to(message, "⚠️ Pattern and response cannot be empty!")
        return
    
    if save_type_command(user_id, pattern, response):
        bot.reply_to(message, f"✅ Type command added!\n\n📝 Pattern: `{pattern}`\n💬 Response: {response}", parse_mode='Markdown')
    else:
        bot.reply_to(message, "❌ Failed to add command.")

def list_type_commands_callback(call):
    user_id = call.from_user.id
    commands = get_user_type_commands(user_id)
    
    if not commands:
        bot.answer_callback_query(call.id, "No type commands yet!", show_alert=True)
        bot.edit_message_text("💬 **Your Type Commands**\n\nNo commands added yet.\nUse '➕ Add Command' to create one.", 
                              call.message.chat.id, call.message.message_id,
                              reply_markup=create_type_command_menu(user_id), parse_mode='Markdown')
        return
    
    commands_text = "💬 **Your Type Commands**\n\n"
    for pattern, cmd_data in commands.items():
        status = "✅ Active" if cmd_data.get('enabled', True) else "⛔ Disabled"
        commands_text += f"📝 `{pattern}`\n   💬 {cmd_data['response'][:50]}\n   {status}\n\n"
    
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🔙 Back", callback_data='type_command_menu'))
    
    bot.answer_callback_query(call.id)
    bot.edit_message_text(commands_text, call.message.chat.id, call.message.message_id,
                          reply_markup=markup, parse_mode='Markdown')

def manage_type_commands_callback(call):
    user_id = call.from_user.id
    commands = get_user_type_commands(user_id)
    
    if not commands:
        bot.answer_callback_query(call.id, "No commands to manage!", show_alert=True)
        list_type_commands_callback(call)
        return
    
    markup = types.InlineKeyboardMarkup(row_width=1)
    for pattern, cmd_data in commands.items():
        status_icon = "🟢" if cmd_data.get('enabled', True) else "🔴"
        markup.add(types.InlineKeyboardButton(f"{status_icon} {pattern}", callback_data=f'toggle_cmd_{pattern}'))
        markup.add(types.InlineKeyboardButton(f"🗑️ Delete: {pattern}", callback_data=f'delete_cmd_{pattern}'))
    markup.add(types.InlineKeyboardButton("🔙 Back", callback_data='type_command_menu'))
    
    bot.answer_callback_query(call.id)
    bot.edit_message_text("🔧 **Manage Commands**\n\nClick to toggle or delete:", 
                          call.message.chat.id, call.message.message_id,
                          reply_markup=markup, parse_mode='Markdown')

def toggle_type_command_callback(call):
    user_id = call.from_user.id
    pattern = call.data.replace('toggle_cmd_', '')
    
    commands = get_user_type_commands(user_id)
    if pattern not in commands:
        bot.answer_callback_query(call.id, "Command not found!", show_alert=True)
        return
    
    current_state = commands[pattern].get('enabled', True)
    new_state = not current_state
    
    if toggle_type_command(user_id, pattern, new_state):
        status = "enabled" if new_state else "disabled"
        bot.answer_callback_query(call.id, f"✅ Command {status}!")
    else:
        bot.answer_callback_query(call.id, "❌ Failed to toggle!", show_alert=True)
    
    manage_type_commands_callback(call)

def delete_type_command_callback(call):
    user_id = call.from_user.id
    pattern = call.data.replace('delete_cmd_', '')
    
    if delete_type_command(user_id, pattern):
        bot.answer_callback_query(call.id, f"✅ Deleted command: {pattern}")
    else:
        bot.answer_callback_query(call.id, "❌ Failed to delete!", show_alert=True)
    
    manage_type_commands_callback(call)

def stats_callback(call):
    bot.answer_callback_query(call.id)
    total_users = len(active_users)
    total_files = sum(len(files) for files in user_files.values())
    running_bots = len(bot_scripts)
    stats_msg = f"📊 Stats:\n👥 Users: {total_users}\n📂 Files: {total_files}\n🟢 Running: {running_bots}"
    bot.edit_message_text(stats_msg, call.message.chat.id, call.message.message_id, reply_markup=create_main_menu_inline(call.from_user.id))

def check_subscription_status_callback(call):
    user_id = call.from_user.id
    is_subscribed, not_joined = check_mandatory_subscription(user_id)
    if is_subscribed or user_id in admin_ids:
        bot.answer_callback_query(call.id, "✅ You are subscribed!", show_alert=True)
        back_to_main_callback(call)
    else:
        bot.answer_callback_query(call.id, "❌ Not subscribed yet!", show_alert=True)

# --- Admin Callback Functions (keep existing ones) ---
def subscription_callback(call):
    bot.answer_callback_query(call.id)
    bot.edit_message_text("💳 Subscription Management", call.message.chat.id, call.message.message_id, reply_markup=create_subscription_menu())

def lock_bot_callback(call):
    global bot_locked
    bot_locked = True
    bot.answer_callback_query(call.id, "🔒 Bot locked.")

def unlock_bot_callback(call):
    global bot_locked
    bot_locked = False
    bot.answer_callback_query(call.id, "🔓 Bot unlocked.")

def run_all_scripts_callback(call):
    bot.answer_callback_query(call.id, "⏳ Starting all scripts...")
    run_all_scripts(call.message)

def broadcast_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "📢 Send broadcast message.\n/cancel to abort.")
    bot.register_next_step_handler(msg, process_broadcast_message)

def admin_panel_callback(call):
    bot.answer_callback_query(call.id)
    bot.edit_message_text("👑 Admin Panel", call.message.chat.id, call.message.message_id, reply_markup=create_admin_panel())

def add_admin_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "👑 Enter user ID to add as admin.\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_add_admin)

def process_add_admin(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "⚠️ Owner only.")
        return
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "Cancelled.")
        return
    try:
        new_admin_id = int(message.text.strip())
        if new_admin_id == OWNER_ID:
            bot.reply_to(message, "⚠️ Owner is already owner.")
            return
        add_admin_db(new_admin_id, OWNER_ID)
        bot.reply_to(message, f"✅ User `{new_admin_id}` is now admin.")
        try:
            bot.send_message(new_admin_id, "🎉 You are now an admin!")
        except:
            pass
    except:
        bot.reply_to(message, "⚠️ Invalid user ID.")

def remove_admin_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "👑 Enter admin ID to remove.\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_remove_admin)

def process_remove_admin(message):
    if message.from_user.id != OWNER_ID:
        bot.reply_to(message, "⚠️ Owner only.")
        return
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "Cancelled.")
        return
    try:
        admin_id = int(message.text.strip())
        if admin_id == OWNER_ID:
            bot.reply_to(message, "⚠️ Cannot remove owner.")
            return
        if remove_admin_db(admin_id):
            bot.reply_to(message, f"✅ Removed admin `{admin_id}`.")
            try:
                bot.send_message(admin_id, "ℹ️ You are no longer an admin.")
            except:
                pass
        else:
            bot.reply_to(message, "❌ Failed to remove.")
    except:
        bot.reply_to(message, "⚠️ Invalid ID.")

def list_admins_callback(call):
    bot.answer_callback_query(call.id)
    admin_list = "\n".join(f"- `{aid}` {'(Owner)' if aid == OWNER_ID else ''}" for aid in sorted(admin_ids))
    bot.edit_message_text(f"👑 Admins:\n{admin_list}", call.message.chat.id, call.message.message_id, parse_mode='Markdown')

def user_management_callback(call):
    bot.answer_callback_query(call.id)
    bot.edit_message_text("👥 User Management", call.message.chat.id, call.message.message_id, reply_markup=create_user_management_menu())

def ban_user_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "🚫 Enter user ID to ban and reason (e.g., `123456789 Spam`)\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_ban_user)

def process_ban_user(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin only.")
        return
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "Cancelled.")
        return
    try:
        parts = message.text.split()
        if len(parts) < 2:
            bot.reply_to(message, "⚠️ Format: `user_id reason`")
            return
        user_id = int(parts[0])
        reason = ' '.join(parts[1:])
        if user_id == OWNER_ID or user_id in admin_ids:
            bot.reply_to(message, "⚠️ Cannot ban owner/admin.")
            return
        if ban_user_db(user_id, reason, message.from_user.id):
            bot.reply_to(message, f"✅ Banned user `{user_id}`\nReason: {reason}")
            # Stop all scripts of banned user
            for file_name, _ in user_files.get(user_id, []):
                script_key = f"{user_id}_{file_name}"
                if script_key in bot_scripts:
                    kill_process_tree(bot_scripts[script_key])
                    del bot_scripts[script_key]
            try:
                bot.send_message(user_id, f"🚫 You are banned.\nReason: {reason}")
            except:
                pass
        else:
            bot.reply_to(message, "❌ Failed to ban.")
    except:
        bot.reply_to(message, "⚠️ Invalid user ID.")

def unban_user_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "✅ Enter user ID to unban\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_unban_user)

def process_unban_user(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin only.")
        return
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "Cancelled.")
        return
    try:
        user_id = int(message.text.strip())
        if user_id not in banned_users:
            bot.reply_to(message, f"ℹ️ User `{user_id}` is not banned.")
            return
        if unban_user_db(user_id):
            bot.reply_to(message, f"✅ Unbanned user `{user_id}`.")
            try:
                bot.send_message(user_id, "✅ Your ban has been lifted.")
            except:
                pass
        else:
            bot.reply_to(message, "❌ Failed to unban.")
    except:
        bot.reply_to(message, "⚠️ Invalid ID.")

def user_info_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "👤 Enter user ID to get info\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_user_info)

def process_user_info(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin only.")
        return
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "Cancelled.")
        return
    try:
        user_id = int(message.text.strip())
        
        if user_id == OWNER_ID:
            status = "👑 Owner"
        elif user_id in admin_ids:
            status = "🛡️ Admin"
        elif user_id in banned_users:
            status = "🚫 Banned"
        elif user_id in user_subscriptions:
            expiry = user_subscriptions[user_id].get('expiry')
            if expiry and expiry > datetime.now():
                days_left = (expiry - datetime.now()).days
                status = f"⭐ Premium (expires in {days_left} days)"
            else:
                status = "🆓 Free (expired)"
        else:
            status = "🆓 Free User"
        
        file_count = get_user_file_count(user_id)
        file_limit = get_user_file_limit(user_id)
        running = sum(1 for fn, _ in user_files.get(user_id, []) if is_bot_running(user_id, fn))
        type_cmd_count = len(get_user_type_commands(user_id))
        
        info_text = (f"👤 **User Info**\n"
                     f"🆔 ID: `{user_id}`\n"
                     f"🔰 Status: {status}\n"
                     f"📁 Files: {file_count}/{file_limit if file_limit != float('inf') else '∞'}\n"
                     f"🤖 Running: {running}\n"
                     f"💬 Type Commands: {type_cmd_count}")
        
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("📂 View Files", callback_data=f'admin_view_user_files_{user_id}'))
        markup.add(types.InlineKeyboardButton("🔙 Back", callback_data='user_management'))
        
        bot.reply_to(message, info_text, reply_markup=markup, parse_mode='Markdown')
    except:
        bot.reply_to(message, "⚠️ Invalid user ID.")

def all_users_callback(call):
    bot.answer_callback_query(call.id)
    if not active_users:
        bot.edit_message_text("👥 No active users.", call.message.chat.id, call.message.message_id)
        return
    
    user_list = list(active_users)[:50]
    users_text = "👥 **Active Users:**\n\n"
    for uid in user_list:
        status = "👑" if uid == OWNER_ID else "🛡️" if uid in admin_ids else "⭐" if uid in user_subscriptions else "🆓"
        users_text += f"{status} `{uid}`\n"
    if len(active_users) > 50:
        users_text += f"\n... and {len(active_users) - 50} more"
    
    bot.edit_message_text(users_text, call.message.chat.id, call.message.message_id, parse_mode='Markdown')

def set_user_limit_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "🔧 Enter user ID and limit (e.g., `123456789 10`)\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_set_user_limit)

def process_set_user_limit(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin only.")
        return
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "Cancelled.")
        return
    try:
        parts = message.text.split()
        if len(parts) != 2:
            bot.reply_to(message, "⚠️ Format: `user_id limit`")
            return
        user_id = int(parts[0])
        limit = int(parts[1])
        if set_user_limit_db(user_id, limit, message.from_user.id):
            bot.reply_to(message, f"✅ Set limit {limit} for user `{user_id}`")
            try:
                bot.send_message(user_id, f"⚙️ Your file limit has been set to {limit}")
            except:
                pass
        else:
            bot.reply_to(message, "❌ Failed to set limit.")
    except:
        bot.reply_to(message, "⚠️ Invalid input.")

def remove_user_limit_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "🗑️ Enter user ID to remove custom limit\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_remove_user_limit)

def process_remove_user_limit(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin only.")
        return
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "Cancelled.")
        return
    try:
        user_id = int(message.text.strip())
        if user_id not in user_limits:
            bot.reply_to(message, f"ℹ️ User `{user_id}` has no custom limit.")
            return
        if remove_user_limit_db(user_id):
            bot.reply_to(message, f"✅ Removed custom limit for user `{user_id}`")
        else:
            bot.reply_to(message, "❌ Failed to remove limit.")
    except:
        bot.reply_to(message, "⚠️ Invalid ID.")

def admin_settings_callback(call):
    bot.answer_callback_query(call.id)
    bot.edit_message_text("⚙️ Admin Settings", call.message.chat.id, call.message.message_id, reply_markup=create_admin_settings_menu())

def system_info_callback(call):
    bot.answer_callback_query(call.id)
    import platform
    info = (f"🤖 **System Info**\n"
            f"Python: {platform.python_version()}\n"
            f"Platform: {platform.platform()}\n"
            f"Users: {len(active_users)}\n"
            f"Running: {len(bot_scripts)}\n"
            f"Files: {sum(len(f) for f in user_files.values())}\n"
            f"Type Commands: {sum(len(v) for v in type_commands.values())}")
    bot.edit_message_text(info, call.message.chat.id, call.message.message_id, parse_mode='Markdown')

def bot_performance_callback(call):
    bot.answer_callback_query(call.id)
    perf = (f"📈 **Performance**\n"
            f"Running Scripts: {len(bot_scripts)}\n"
            f"Total Files: {sum(len(f) for f in user_files.values())}\n"
            f"Active Users: {len(active_users)}\n"
            f"Banned: {len(banned_users)}")
    bot.edit_message_text(perf, call.message.chat.id, call.message.message_id, parse_mode='Markdown')

def cleanup_files_callback(call):
    bot.answer_callback_query(call.id, "🧹 Cleaning...")
    cleaned = 0
    for user_dir in os.listdir(UPLOAD_BOTS_DIR):
        user_path = os.path.join(UPLOAD_BOTS_DIR, user_dir)
        if os.path.isdir(user_path) and not os.listdir(user_path):
            try:
                os.rmdir(user_path)
                cleaned += 1
            except:
                pass
    bot.edit_message_text(f"🧹 Cleaned {cleaned} empty directories.", call.message.chat.id, call.message.message_id)

def install_logs_callback(call):
    bot.answer_callback_query(call.id)
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH)
        c = conn.cursor()
        c.execute('SELECT user_id, module_name, status, install_date FROM install_logs ORDER BY install_date DESC LIMIT 15')
        logs = c.fetchall()
        conn.close()
    
    if not logs:
        bot.edit_message_text("📋 No install logs.", call.message.chat.id, call.message.message_id)
        return
    
    log_text = "📋 **Recent Install Logs:**\n\n"
    for user_id, module, status, date in logs:
        icon = "✅" if status == "success" else "❌"
        log_text += f"{icon} `{user_id}`: {module}\n"
    bot.edit_message_text(log_text, call.message.chat.id, call.message.message_id, parse_mode='Markdown')

def admin_install_callback(call):
    bot.answer_callback_query(call.id)
    admin_install(call.message)

def manage_mandatory_channels_callback(call):
    bot.answer_callback_query(call.id)
    bot.edit_message_text("📢 Mandatory Channels", call.message.chat.id, call.message.message_id, reply_markup=create_mandatory_channels_menu())

def add_mandatory_channel_callback(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "📢 Send channel ID or username (e.g., @channel or -100123456789)\n/cancel to cancel")
    bot.register_next_step_handler(msg, process_add_channel)

def process_add_channel(message):
    if message.from_user.id not in admin_ids:
        bot.reply_to(message, "⚠️ Admin only.")
        return
    if message.text.lower() == '/cancel':
        bot.reply_to(message, "Cancelled.")
        return
    
    channel_identifier = message.text.strip()
    try:
        chat = bot.get_chat(channel_identifier)
        channel_id = str(chat.id)
        channel_username = f"@{chat.username}" if chat.username else ""
        channel_name = chat.title
        
        # Check if bot is admin
        bot_member = bot.get_chat_member(channel_id, bot.get_me().id)
        if bot_member.status not in ['administrator', 'creator']:
            bot.reply_to(message, "❌ Bot must be admin in the channel!")
            return
            
        if save_mandatory_channel(channel_id, channel_username, channel_name, message.from_user.id):
            bot.reply_to(message, f"✅ Added mandatory channel: {channel_name}")
        else:
            bot.reply_to(message, "❌ Failed to add channel.")
    except Exception as e:
        bot.reply_to(message, f"❌ Error: {str(e)}")

def remove_mandatory_channel_callback(call):
    if not mandatory_channels:
        bot.answer_callback_query(call.id, "No channels.", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    markup = types.InlineKeyboardMarkup()
    for channel_id, info in mandatory_channels.items():
        markup.add(types.InlineKeyboardButton(f"🗑️ {info['name']}", callback_data=f'remove_channel_{channel_id}'))
    markup.add(types.InlineKeyboardButton("🔙 Back", callback_data='manage_mandatory_channels'))
    bot.edit_message_text("Select channel to remove:", call.message.chat.id, call.message.message_id, reply_markup=markup)

def process_remove_channel(call):
    channel_id = call.data.replace('remove_channel_', '')
    if channel_id in mandatory_channels:
        channel_name = mandatory_channels[channel_id]['name']
        if remove_mandatory_channel_db(channel_id):
            bot.answer_callback_query(call.id, f"✅ Removed {channel_name}")
            bot.edit_message_text(f"✅ Removed channel: {channel_name}", call.message.chat.id, call.message.message_id)
        else:
            bot.answer_callback_query(call.id, "❌ Failed to remove.")
    else:
        bot.answer_callback_query(call.id, "Channel not found.")

def list_mandatory_channels_callback(call):
    bot.answer_callback_query(call.id)
    if not mandatory_channels:
        text = "📢 No mandatory channels."
    else:
        text = "📢 **Mandatory Channels:**\n\n"
        for info in mandatory_channels.values():
            text += f"• {info['name']}\n  {info['username'] or 'No username'}\n\n"
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode='Markdown', reply_markup=create_mandatory_channels_menu())

# --- Admin File Management Callbacks (Owner/Admin can manage any user's files) ---
def browse_users_files_callback(call):
    users_with_files = [uid for uid, files in user_files.items() if files]
    if not users_with_files:
        bot.answer_callback_query(call.id, "No users with files.", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    markup = types.InlineKeyboardMarkup(row_width=2)
    for uid in sorted(users_with_files)[:30]:
        file_count = len(user_files.get(uid, []))
        markup.add(types.InlineKeyboardButton(f"👤 {uid} ({file_count} files)", callback_data=f'admin_view_user_files_{uid}'))
    markup.add(types.InlineKeyboardButton("🔙 Back", callback_data='user_management'))
    bot.edit_message_text("📂 **Select user to manage files:**", call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='Markdown')

def admin_view_user_files_callback(call):
    user_id = int(call.data.split('_')[-1])
    user_files_list = user_files.get(user_id, [])
    if not user_files_list:
        bot.answer_callback_query(call.id, f"No files for user {user_id}", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    markup = types.InlineKeyboardMarkup(row_width=1)
    for file_name, file_type in sorted(user_files_list):
        is_running = is_bot_running(user_id, file_name)
        status_icon = "🟢" if is_running else "🔴"
        markup.add(types.InlineKeyboardButton(f"{status_icon} {file_name} ({file_type})", callback_data=f'admin_control_file_{user_id}_{file_name}'))
    markup.add(types.InlineKeyboardButton("🔙 Back", callback_data='browse_users_files'))
    bot.edit_message_text(f"📂 **Files of User `{user_id}`:**", call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='Markdown')

def admin_control_file_callback(call):
    parts = call.data.split('_')
    user_id = int(parts[3])
    file_name = '_'.join(parts[4:])
    
    is_running = is_bot_running(user_id, file_name)
    file_type = next((f[1] for f in user_files.get(user_id, []) if f[0] == file_name), '?')
    
    markup = types.InlineKeyboardMarkup(row_width=2)
    if is_running:
        markup.row(
            types.InlineKeyboardButton("🔴 Stop", callback_data=f'admin_stop_{user_id}_{file_name}'),
            types.InlineKeyboardButton("🔄 Restart", callback_data=f'admin_restart_{user_id}_{file_name}')
        )
        markup.row(
            types.InlineKeyboardButton("🗑️ Delete", callback_data=f'admin_delete_{user_id}_{file_name}'),
            types.InlineKeyboardButton("📜 Logs", callback_data=f'admin_logs_{user_id}_{file_name}')
        )
    else:
        markup.row(
            types.InlineKeyboardButton("🟢 Start", callback_data=f'admin_start_{user_id}_{file_name}'),
            types.InlineKeyboardButton("🗑️ Delete", callback_data=f'admin_delete_{user_id}_{file_name}')
        )
        markup.row(
            types.InlineKeyboardButton("📜 Logs", callback_data=f'admin_logs_{user_id}_{file_name}')
        )
    markup.add(types.InlineKeyboardButton("🔙 Back", callback_data=f'admin_view_user_files_{user_id}'))
    
    bot.answer_callback_query(call.id)
    bot.edit_message_text(
        f"⚙️ **Admin Controls**\n👤 User: `{user_id}`\n📁 File: `{file_name}` ({file_type})\nStatus: {'🟢 Running' if is_running else '🔴 Stopped'}",
        call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='Markdown')

def admin_start_file_callback(call):
    parts = call.data.split('_')
    user_id = int(parts[2])
    file_name = '_'.join(parts[3:])
    
    file_info = next((f for f in user_files.get(user_id, []) if f[0] == file_name), None)
    if not file_info:
        bot.answer_callback_query(call.id, "File not found.", show_alert=True)
        return
    
    if is_bot_running(user_id, file_name):
        bot.answer_callback_query(call.id, "Already running.", show_alert=True)
        return
    
    file_type = file_info[1]
    user_folder = get_user_folder(user_id)
    file_path = os.path.join(user_folder, file_name)
    
    if not os.path.exists(file_path):
        bot.answer_callback_query(call.id, "File missing.", show_alert=True)
        return
    
    bot.answer_callback_query(call.id, f"Starting {file_name}...")
    
    if file_type == 'py':
        threading.Thread(target=run_script, args=(file_path, user_id, user_folder, file_name, call.message)).start()
    else:
        threading.Thread(target=run_js_script, args=(file_path, user_id, user_folder, file_name, call.message)).start()
    
    time.sleep(1.5)
    # Refresh the control panel
    admin_control_file_callback(call)

def admin_stop_file_callback(call):
    parts = call.data.split('_')
    user_id = int(parts[2])
    file_name = '_'.join(parts[3:])
    
    script_key = f"{user_id}_{file_name}"
    
    if script_key in bot_scripts:
        kill_process_tree(bot_scripts[script_key])
        del bot_scripts[script_key]
        bot.answer_callback_query(call.id, f"✅ Stopped {file_name}")
    else:
        bot.answer_callback_query(call.id, "Not running.", show_alert=True)
    
    time.sleep(0.5)
    admin_control_file_callback(call)

def admin_restart_file_callback(call):
    parts = call.data.split('_')
    user_id = int(parts[2])
    file_name = '_'.join(parts[3:])
    
    script_key = f"{user_id}_{file_name}"
    
    if script_key in bot_scripts:
        kill_process_tree(bot_scripts[script_key])
        del bot_scripts[script_key]
        time.sleep(1)
    
    # Start again
    admin_start_file_callback(call)

def admin_delete_file_callback(call):
    parts = call.data.split('_')
    user_id = int(parts[2])
    file_name = '_'.join(parts[3:])
    
    script_key = f"{user_id}_{file_name}"
    
    if script_key in bot_scripts:
        kill_process_tree(bot_scripts[script_key])
        del bot_scripts[script_key]
    
    user_folder = get_user_folder(user_id)
    file_path = os.path.join(user_folder, file_name)
    log_path = os.path.join(user_folder, f"{os.path.splitext(file_name)[0]}.log")
    
    if os.path.exists(file_path):
        os.remove(file_path)
    if os.path.exists(log_path):
        os.remove(log_path)
    
    remove_user_file_db(user_id, file_name)
    bot.answer_callback_query(call.id, f"✅ Deleted {file_name}")
    bot.edit_message_text(f"🗑️ Deleted `{file_name}` for user `{user_id}`", call.message.chat.id, call.message.message_id, parse_mode='Markdown')

def admin_logs_file_callback(call):
    parts = call.data.split('_')
    user_id = int(parts[2])
    file_name = '_'.join(parts[3:])
    
    user_folder = get_user_folder(user_id)
    log_path = os.path.join(user_folder, f"{os.path.splitext(file_name)[0]}.log")
    
    if not os.path.exists(log_path):
        bot.answer_callback_query(call.id, "No logs.", show_alert=True)
        return
    
    bot.answer_callback_query(call.id)
    
    try:
        with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
            log_content = f.read()[-3000:]
        if not log_content.strip():
            log_content = "(Log empty)"
        bot.send_message(call.message.chat.id, f"📜 Logs for `{file_name}` (User `{user_id}`):\n```\n{log_content}\n```", parse_mode='Markdown')
    except:
        bot.send_message(call.message.chat.id, f"❌ Error reading log.")

# --- Broadcast Handlers ---
def handle_confirm_broadcast(call):
    user_id = call.from_user.id
    if user_id not in admin_ids:
        bot.answer_callback_query(call.id, "Admin only.", show_alert=True)
        return
    
    original_message = call.message.reply_to_message
    if not original_message or not original_message.text:
        bot.answer_callback_query(call.id, "No message to broadcast.", show_alert=True)
        return
    
    broadcast_text = original_message.text
    bot.answer_callback_query(call.id, "🚀 Broadcasting...")
    bot.edit_message_text(f"📢 Broadcasting to {len(active_users)} users...", call.message.chat.id, call.message.message_id)
    
    threading.Thread(target=execute_broadcast, args=(broadcast_text, call.message.chat.id)).start()

def handle_cancel_broadcast(call):
    bot.answer_callback_query(call.id, "Broadcast cancelled.")
    bot.delete_message(call.message.chat.id, call.message.message_id)

def execute_broadcast(broadcast_text, admin_chat_id):
    sent = 0
    failed = 0
    for user_id in list(active_users):
        try:
            bot.send_message(user_id, broadcast_text, parse_mode='Markdown')
            sent += 1
        except:
            failed += 1
        time.sleep(0.05)
    
    bot.send_message(admin_chat_id, f"✅ Broadcast complete!\nSent: {sent}\nFailed: {failed}")

# --- Security Approval Callbacks ---
def process_approve_file(call):
    parts = call.data.split('_')
    user_id = int(parts[2])
    file_name = '_'.join(parts[3:])
    
    user_folder = get_user_folder(user_id)
    file_path = os.path.join(user_folder, file_name)
    
    if not os.path.exists(file_path):
        bot.answer_callback_query(call.id, "File not found.", show_alert=True)
        return
    
    file_ext = os.path.splitext(file_name)[1].lower()
    
    if file_ext == '.js':
        handle_js_file(file_path, user_id, user_folder, file_name, call.message)
    else:
        handle_py_file(file_path, user_id, user_folder, file_name, call.message)
    
    bot.answer_callback_query(call.id, "✅ File approved!")
    bot.edit_message_text(f"✅ Approved: {file_name}", call.message.chat.id, call.message.message_id)
    
    try:
        bot.send_message(user_id, f"✅ Your file `{file_name}` has been approved.")
    except:
        pass

def process_reject_file(call):
    parts = call.data.split('_')
    user_id = int(parts[2])
    file_name = '_'.join(parts[3:])
    
    user_folder = get_user_folder(user_id)
    file_path = os.path.join(user_folder, file_name)
    
    if os.path.exists(file_path):
        os.remove(file_path)
    
    bot.answer_callback_query(call.id, "❌ File rejected!")
    bot.edit_message_text(f"❌ Rejected: {file_name}", call.message.chat.id, call.message.message_id)
    
    try:
        bot.send_message(user_id, f"❌ Your file `{file_name}` was rejected for security reasons.")
    except:
        pass

def process_approve_zip(call):
    parts = call.data.split('_')
    user_id = int(parts[2])
    file_name = '_'.join(parts[3:])
    
    if user_id in pending_zip_files and file_name in pending_zip_files[user_id]:
        file_content = pending_zip_files[user_id][file_name]
        user_folder = get_user_folder(user_id)
        temp_dir = None
        
        try:
            temp_dir = tempfile.mkdtemp()
            zip_path = os.path.join(temp_dir, file_name)
            with open(zip_path, 'wb') as f:
                f.write(file_content)
            
            process_zip_file(zip_path, user_id, user_folder, file_name, call.message, temp_dir)
            
            del pending_zip_files[user_id][file_name]
            if not pending_zip_files[user_id]:
                del pending_zip_files[user_id]
            
            bot.answer_callback_query(call.id, "✅ Archive approved!")
            bot.edit_message_text(f"✅ Approved archive: {file_name}", call.message.chat.id, call.message.message_id)
            
            try:
                bot.send_message(user_id, f"✅ Your archive `{file_name}` has been approved.")
            except:
                pass
        except Exception as e:
            bot.answer_callback_query(call.id, f"Error: {str(e)}", show_alert=True)
        finally:
            if temp_dir and os.path.exists(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)
    else:
        bot.answer_callback_query(call.id, "File not found.", show_alert=True)

def process_reject_zip(call):
    parts = call.data.split('_')
    user_id = int(parts[2])
    file_name = '_'.join(parts[3:])
    
    if user_id in pending_zip_files and file_name in pending_zip_files[user_id]:
        del pending_zip_files[user_id][file_name]
        if not pending_zip_files[user_id]:
            del pending_zip_files[user_id]
    
    bot.answer_callback_query(call.id, "❌ Archive rejected!")
    bot.edit_message_text(f"❌ Rejected archive: {file_name}", call.message.chat.id, call.message.message_id)
    
    try:
        bot.send_message(user_id, f"❌ Your archive `{file_name}` was rejected for security reasons.")
    except:
        pass

# --- Cleanup ---
def cleanup():
    logger.warning("Shutting down, cleaning up processes...")
    for key in list(bot_scripts.keys()):
        if key in bot_scripts:
            kill_process_tree(bot_scripts[key])
    logger.warning("Cleanup complete.")

atexit.register(cleanup)

# --- Node.js Check ---
def ensure_node_installed():
    if shutil.which('node') and shutil.which('npm'):
        logger.info("Node.js and npm found.")
        return True
    logger.warning("Node.js/npm not found. JS scripts may not work.")
    return False

# --- Main Execution ---
if __name__ == '__main__':

    ensure_node_installed()

    logger.info("=" * 50)
    logger.info("🤖 Hosting Bot Starting...")
    logger.info(f"👑 Owner ID: {OWNER_ID}")
    logger.info(f"🛡️ Admins Loaded: {len(admin_ids)}")
    logger.info(f"📢 Mandatory Channels: {len(mandatory_channels)}")
    logger.info("=" * 50)

    # Kill old webhook/session
    try:
        bot.remove_webhook()
        time.sleep(2)
    except Exception as e:
        print(f"Webhook cleanup error: {e}")

    # Start Flask Keep Alive
    keep_alive()

    print("✅ Bot Started Successfully")

    while True:
        try:
            bot.infinity_polling(
                timeout=60,
                long_polling_timeout=30,
                skip_pending=True
            )

        except KeyboardInterrupt:
            print("🛑 Bot Stopped Manually")
            break

        except Exception as e:
            logger.error(f"❌ Polling Error: {e}")

            try:
                time.sleep(10)
            except:
                pass