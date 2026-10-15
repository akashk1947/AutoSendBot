import asyncio
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from telethon import TelegramClient

try:
    from dotenv import load_dotenv
except ImportError:
    import subprocess
    subprocess.check_call(['pip', 'install', 'python-dotenv'])
    from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent
SERVICE_ID = 777000
LOGIN_KEYWORDS = (
    'login',
    'log in',
    'sign in',
    'your code',
    'code',
    'otp',
    'telegram code',
)


def normalize_phone(phone):
    if not phone:
        return ''
    return re.sub(r'\D', '', phone)


def natural_sort_key(name):
    match = re.search(r'(\d+)', name)
    if match:
        return (0, int(match.group(1)))
    return (1, name.lower())


def iter_batch_dirs(base_dir):
    batch_dirs = sorted(
        [p for p in base_dir.iterdir() if p.is_dir() and 'batch' in p.name.lower()],
        key=lambda p: natural_sort_key(p.name),
    )
    if batch_dirs:
        return batch_dirs

    if any(p.is_dir() and p.name.lower().startswith('bot') for p in base_dir.iterdir()):
        return [base_dir]

    return []


def iter_bot_dirs(batch_dir):
    return sorted(
        [p for p in batch_dir.iterdir() if p.is_dir() and p.name.lower().startswith('bot')],
        key=lambda p: natural_sort_key(p.name),
    )


def load_bot_credentials(bot_dir):
    bot_env = bot_dir / '.env'
    global_env = ROOT_DIR / '.env'

    bot_values = {}
    if bot_env.exists():
        load_dotenv(bot_env, override=False)
        bot_values = {
            'PHONE': os.getenv('PHONE'),
            'API_ID': os.getenv('API_ID'),
            'API_HASH': os.getenv('API_HASH'),
        }

    global_values = {}
    if global_env.exists():
        load_dotenv(global_env, override=False)
        global_values = {
            'API_ID': os.getenv('API_ID'),
            'API_HASH': os.getenv('API_HASH'),
        }

    phone = (bot_values.get('PHONE') or '').strip() or os.getenv('PHONE', '').strip()
    api_id = (bot_values.get('API_ID') or global_values.get('API_ID') or os.getenv('API_ID', '')).strip()
    api_hash = (bot_values.get('API_HASH') or global_values.get('API_HASH') or os.getenv('API_HASH', '')).strip()

    return phone, api_id, api_hash


def extract_code_from_text(text):
    if not text:
        return None
    text = text.strip()
    if not text:
        return None

    matches = re.findall(r'(?<!\d)\d{4,6}(?!\d)', text)
    if not matches:
        return None

    for match in reversed(matches):
        if len(match) in (4, 5, 6):
            return match
    return matches[-1]


async def get_recent_login_otp(client, phone, minutes=10):
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    recent_candidates = []

    for chat_id in (SERVICE_ID, 'me'):
        try:
            messages = await client.get_messages(chat_id, limit=50)
        except Exception:
            continue

        for message in messages:
            if not message or not message.date:
                continue

            msg_time = message.date
            if msg_time.tzinfo is None:
                msg_time = msg_time.replace(tzinfo=timezone.utc)
            else:
                msg_time = msg_time.astimezone(timezone.utc)

            if msg_time < cutoff:
                continue

            text = (message.text or '').strip()
            if not text:
                continue

            lower_text = text.lower()
            if not any(keyword in lower_text for keyword in LOGIN_KEYWORDS):
                continue

            otp = extract_code_from_text(text)
            if not otp:
                continue

            recent_candidates.append((msg_time, otp, text))

    if not recent_candidates:
        return None

    recent_candidates.sort(key=lambda item: item[0])
    return recent_candidates[-1]


async def check_bot(bot_dir):
    phone, api_id, api_hash = load_bot_credentials(bot_dir)
    phone_number = normalize_phone(phone)

    if not api_id or not api_hash:
        return None

    session_candidates = [
        bot_dir / 'session',
        bot_dir / 'session.session',
        *list(bot_dir.glob('*.session')),
    ]
    session_path = next((candidate for candidate in session_candidates if candidate.exists()), None)
    if not session_path:
        return None

    client = TelegramClient(str(session_path), int(api_id), api_hash)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return None

        result = await get_recent_login_otp(client, phone_number)
        if not result:
            return None

        msg_time, otp, _ = result
        return phone_number or phone, otp, msg_time
    except Exception:
        return None
    finally:
        await client.disconnect()


async def main():
    batch_dirs = iter_batch_dirs(ROOT_DIR)
    if not batch_dirs:
        print('No Batch folders found in the current directory.')
        return

    found = False
    for batch_dir in batch_dirs:
        bot_dirs = iter_bot_dirs(batch_dir)
        if not bot_dirs:
            print(f'No bot folders found in {batch_dir.name}.')
            continue

        for bot_dir in bot_dirs:
            result = await check_bot(bot_dir)
            if not result:
                continue

            phone_number, otp, msg_time = result
            print(f"{batch_dir.name}/{bot_dir.name}: {phone_number} otp to login is : {otp}  (at {msg_time.strftime('%Y-%m-%d %H:%M:%S %Z')})")
            found = True

    if not found:
        print('No login OTP was received by any bot in the last 10 minutes.')


if __name__ == '__main__':
    asyncio.run(main())