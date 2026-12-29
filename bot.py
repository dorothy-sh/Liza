"""Лиза — флиртующий Telegram-бот с памятью.

Запуск:  ./run.sh   или   .venv/bin/python bot.py
Настройки: файл .env (скопируй из .env.example) и config.py
Характер:  persona.py
"""
import asyncio
import logging
import random
import time

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

import brain
import config
from memory import Memory
from persona import FALLBACK_REPLIES, FLOOD_REPLY, POKE_FACT_PREFIX, POKE_PHRASES

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("liza")

memory = Memory()
router = Router()

HELP_TEXT = (
    "Я Лиза 😏 И у меня отличная память:\n"
    "• помню всю нашу переписку — можно продолжать с того места;\n"
    "• запоминаю факты о тебе, когда ты о себе рассказываешь;\n"
    "• сама напишу первой, если пропадёшь 😉\n\n"
    "Команды:\n"
    "/memory — что я о тебе помню\n"
    "/reset — забыть всё и начать с чистого листа\n"
    "/help — эта подсказка"
)


# антифлуд: время последнего сообщения от каждого пользователя (монотонные часы)
_last_msg_at: dict[int, float] = {}
# блокировки на пользователя: его сообщения обрабатываются строго по очереди
_user_locks: dict[int, asyncio.Lock] = {}
# ссылки на фоновые задачи, чтобы их не собрал сборщик мусора
_bg_tasks: set[asyncio.Task] = set()


def _lock_for(user_id: int) -> asyncio.Lock:
    """Лениво создаёт блокировку для конкретного пользователя."""
    lock = _user_locks.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        _user_locks[user_id] = lock
    return lock


def split_for_telegram(text: str) -> list[str]:
    """Нарезка длинного текста для Telegram: сначала по абзацам, затем по строкам,
    затем по предложениям — и только в крайнем случае по длине.
    Каждый кусок <= REPLY_MAX_CHARS, пустые отбрасываются."""
    limit = config.REPLY_MAX_CHARS
    if len(text) <= limit:
        return [text] if text.strip() else []

    def hard_cut(chunk: str) -> list[str]:
        # крайний случай: режем по длине, стараясь не рвать слово
        parts: list[str] = []
        while len(chunk) > limit:
            cut = chunk.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit
            parts.append(chunk[:cut].rstrip())
            chunk = chunk[cut:].lstrip()
        parts.append(chunk)
        return parts

    chunks: list[str] = [text]
    for sep in ("\n\n", "\n", ". ", "! ", "? "):
        if all(len(c) <= limit for c in chunks):
            break
        refined: list[str] = []
        for chunk in chunks:
            if len(chunk) <= limit:
                refined.append(chunk)
                continue
            pieces = chunk.split(sep)
            if sep not in ("\n\n", "\n") and len(pieces) > 1:
                # ". " / "! " / "? ": возвращаем знак препинания на место
                pieces = [p + sep.strip() for p in pieces[:-1]] + [pieces[-1]]
            refined.extend(pieces)
        chunks = refined

    result: list[str] = []
    for chunk in chunks:
        result.extend(hard_cut(chunk))
    return [p.strip() for p in result if p.strip()]


async def ensure_name_fact(message: Message) -> None:
    fu = message.from_user
    if fu and fu.first_name and not await memory.user_name(fu.id):
        await memory.add_fact(fu.id, f"Имя: {fu.first_name}")


async def learn_about(user_id: int) -> None:
    """Фоновое «осмысление»: раз в N сообщений выписываем факты о человеке."""
    recent = await memory.recent_messages(user_id, 16)
    dialogue = "\n".join(f"{'Он' if role == 'user' else 'Лиза'}: {text}" for role, text in recent)
    for fact in await brain.extract_facts_safe(dialogue):
        added = await memory.add_fact(user_id, fact)
        if added:
            log.info("Запомнила факт (%s): %s", user_id, fact)


# ---------------- команды ----------------

@router.message(CommandStart())
async def cmd_start(message: Message):
    await ensure_name_fact(message)
    await message.answer(
        "Привет 😏 Я Лиза.\n"
        "Мне сказали, ты неплохо держишься в разговоре… проверим? "
        "Расскажи о себе что-нибудь — у меня память цепкая, я всё запомню 😈"
    )


@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(HELP_TEXT)


@router.message(Command("memory"))
async def cmd_memory(message: Message):
    facts = await memory.facts(message.from_user.id)
    if facts:
        listing = "\n".join(f"• {f}" for f in facts)
        await message.answer(f"Вот что я о тебе помню 😏:\n{listing}")
    else:
        await message.answer("Пока ты для меня загадка 😏 Расскажи о себе — я запомню.")


@router.message(Command("reset"))
async def cmd_reset(message: Message):
    await memory.wipe(message.from_user.id)
    await ensure_name_fact(message)
    await message.answer("Всё забыла… как будто и не было 😏 Начнём с чистого листа?")


# ---------------- обычные сообщения ----------------

@router.message(F.chat.type == "private", F.text, ~F.text.startswith("/"))
async def on_text(message: Message, bot: Bot):
    uid = message.from_user.id
    text = message.text.strip()

    # антифлуд: если сообщение пришло меньше чем через 1.5 сек после предыдущего
    now = time.monotonic()
    prev = _last_msg_at.get(uid, 0.0)
    _last_msg_at[uid] = now
    if now - prev < 1.5:
        await message.answer(FLOOD_REPLY)
        return

    # слишком длинное сообщение обрезаем
    if len(text) > 4000:
        text = text[:4000]

    # сообщения одного пользователя обрабатываем по очереди
    async with _lock_for(uid):
        await ensure_name_fact(message)
        await memory.add_message(uid, "user", text)
        count = await memory.count_user_messages(uid)

        # «печатает…» на всё время ожидания ответа модели (индикатор живёт ~5 c — обновляем)
        async def keep_typing():
            try:
                while True:
                    await bot.send_chat_action(message.chat.id, ChatAction.TYPING)
                    await asyncio.sleep(4)
            except asyncio.CancelledError:
                raise

        typing_task = asyncio.create_task(keep_typing())

        history = await memory.recent_messages(uid, config.CONTEXT_LIMIT)
        name = await memory.user_name(uid, (message.from_user.first_name or "").strip())
        facts = await memory.facts(uid)

        try:
            reply = await brain.chat(history, brain.build_system_prompt(name, facts))
        except Exception as e:
            log.error("Модель не ответила (%s: %s) — отвечаю запасной фразой", type(e).__name__, e)
            reply = random.choice(FALLBACK_REPLIES)
        finally:
            typing_task.cancel()

        await memory.add_message(uid, "assistant", reply)
        for chunk in split_for_telegram(reply):
            await message.answer(chunk)

        # периодическое «осмысление» диалога — Лиза выписывает факты о человеке
        if count and count % config.FACTS_EVERY_N_MSGS == 0:
            t = asyncio.create_task(learn_about(uid))
            _bg_tasks.add(t)
            t.add_done_callback(_bg_tasks.discard)


@router.message(F.chat.type == "private", F.sticker)
async def on_sticker(message: Message):
    await message.answer(random.choice([
        "Стикеры вместо слов? Хитро… мне нравится 😏",
        "Красиво. Но словами у тебя получается загадочнее 😈",
        "Сохранила. При случае припомню 😉",
    ]))


@router.message(F.chat.type == "private", F.photo)
async def on_photo(message: Message):
    await message.answer("Ого, что у нас тут… надо же было чем-то меня удивить 😏")


@router.message(F.chat.type == "private")
async def on_other(message: Message):
    await message.answer("Это я не так поняла… или ты не так послал? Напиши словами 😏")


# ---------------- пишет первой ----------------

async def poke_loop(bot: Bot):
    """Если человек молчит долго — Лиза вспоминает о нём сама."""
    while True:
        try:
            await asyncio.sleep(config.POKE_CHECK_EVERY_SEC)
            for uid in await memory.users_to_poke(config.POKE_HOURS):
                text = random.choice(POKE_PHRASES)
                fact = await memory.random_fact(uid)
                if fact:
                    text += POKE_FACT_PREFIX + fact
                try:
                    await bot.send_message(uid, text)
                    log.info("Написала первой: %s", uid)
                except Exception as e:
                    log.warning("Не смогла написать %s: %s", uid, e)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Сбой в цикле напоминаний")


# ---------------- запуск ----------------

async def main():
    if not config.BOT_TOKEN:
        raise SystemExit(
            "Нет BOT_TOKEN.\nСкопируй .env.example в .env и впиши туда токен от @BotFather."
        )
    if not config.LLM_API_KEY:
        log.warning(
            "LLM_API_KEY не задан: Лиза будет отвечать только запасными фразами. "
            "Получи бесплатный ключ на https://openrouter.ai/keys и впиши в .env"
        )

    await memory.init()

    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=None))
    dp = Dispatcher()
    dp.include_router(router)

    poker = asyncio.create_task(poke_loop(bot)) if config.POKE_ENABLED else None

    log.info("Лиза проснулась. Модель: %s (%s)", config.LLM_MODEL, config.LLM_BASE_URL)
    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    finally:
        if poker:
            poker.cancel()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit) as e:
        if isinstance(e, SystemExit) and e.code:
            print(e.code)
        print("Лиза ушла спать 😴")
