import logging
import os
import re
from pathlib import Path

from telethon import TelegramClient
from telethon.tl.types import User

logging.getLogger('telethon').setLevel(logging.ERROR)

BASE_DIR = Path(__file__).resolve().parent
SESSION_PATH = BASE_DIR / 'session.session'
ENV_PATH = BASE_DIR / '.env'


def load_env():
    env = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            env[key.strip()] = value.strip().strip('"').strip("'")
    return env


env = load_env()
API_ID = int(env.get('API_ID', 0))
API_HASH = env.get('API_HASH', '')

if not API_ID or not API_HASH:
    raise RuntimeError('API_ID and API_HASH not found in .env file in this directory.')


async def main():
    client = TelegramClient(str(SESSION_PATH), API_ID, API_HASH)
    await client.connect()

    if not await client.is_user_authorized():
        print('This account is not logged in.')
        return

    me = await client.get_me()
    logged_phone = str(getattr(me, 'phone', '') or '').strip() or str(getattr(me, 'username', '') or '').strip()

    def normalize_phone(value):
        return re.sub(r'\D', '', str(value or ''))

    def extract_otp(text):
        if not text:
            return None
        matches = re.findall(r'(?<!\d)\d{4,6}(?!\d)', text)
        if not matches:
            return None
        for match in reversed(matches):
            if len(match) in (4, 5, 6):
                return match
        return matches[-1]

    target_hint = 'telegram'
    target_number = normalize_phone('+42777')

    dialogs = await client.get_dialogs(limit=200)
    target_dialog = None
    for dialog in dialogs:
        entity = dialog.entity
        title = getattr(dialog, 'title', None) or getattr(entity, 'first_name', None) or getattr(entity, 'username', None) or ''
        phone = getattr(entity, 'phone', None) or ''

        if target_hint in title.lower() or normalize_phone(phone) == target_number:
            target_dialog = dialog
            break

    if target_dialog is None:
        contacts = await client.get_contacts()
        for contact in contacts:
            full_name = ' '.join(filter(None, [getattr(contact, 'first_name', None), getattr(contact, 'last_name', None)])).strip()
            phone = getattr(contact, 'phone', None) or ''
            username = getattr(contact, 'username', None) or ''
            if target_hint in (full_name + ' ' + username).lower() or normalize_phone(phone) == target_number:
                try:
                    target_entity = await client.get_entity(contact.id)
                    target_dialog = type('TmpDialog', (), {'entity': target_entity})()
                    break
                except Exception:
                    continue

    if target_dialog is None:
        try:
            target_entity = await client.get_entity(target_number)
            target_dialog = type('TmpDialog', (), {'entity': target_entity})()
        except Exception:
            print('No Telegram notification chat/contact found for this account.')
            await client.disconnect()
            return

    entity = target_dialog.entity
    try:
        messages = await client.get_messages(entity, limit=20)
        if not messages:
            print('No messages found in the Telegram chat.')
            await client.disconnect()
            return

        latest = None
        for msg in messages:
            text = msg.message or msg.raw_text or ''
            if not text:
                continue
            if 'login code' in text.lower() or 'code' in text.lower() and extract_otp(text):
                latest = msg
                break

        if latest is None:
            print(f'Mobile -> {logged_phone} -> OTP -> No login code found in the Telegram chat.')
            await client.disconnect()
            return

        text = latest.message or latest.raw_text or ''
        otp = extract_otp(text)
        date_str = latest.date.strftime('%d-%b-%Y, %H:%M') if getattr(latest, 'date', None) else 'N/A'
        print(date_str.upper())
        print(f'Mob: {logged_phone}')
        print(f'OTP:  {otp}')
    except Exception as e:
        print(f'Error reading Telegram chat: {e}')
    finally:
        await client.disconnect()


if __name__ == '__main__':
    import asyncio
    asyncio.run(main())
