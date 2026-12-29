"""Мозг Лизы: общение с LLM (OpenRouter / OpenAI / любая OpenAI-совместимая API)."""
import asyncio
import json
import logging

import openai
from openai import AsyncOpenAI

import config
from persona import SYSTEM_PROMPT

log = logging.getLogger(__name__)

_client: AsyncOpenAI | None = None

# статусы, на которые имеет смысл повторить запрос
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            base_url=config.LLM_BASE_URL,
            api_key=config.LLM_API_KEY or "missing",
            timeout=20,      # таймаут на HTTP-запрос (меньше — быстрее fallback при сбое API)
            max_retries=0,   # повторы делаем сами, с экспоненциальной паузой
        )
    return _client


def _thinking_kwargs() -> dict:
    """Параметры отключения «размышлений» модели (LLM_THINKING=0 — быстрый чат)."""
    if config.LLM_THINKING:
        return {}
    # так умеют модели на NVIDIA NIM (Qwen и др.)
    return {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}


async def _call_with_retry(make_request):
    """До 3 попыток; при 429/5xx и сетевых сбоях (включая таймаут) — пауза 1с, 2с.
    Последний сбой пробрасываем — bot.py выдаст запасную фразу."""
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            return await make_request()
        except openai.APIStatusError as e:
            if e.status_code not in RETRYABLE_STATUS:
                raise
            last_exc = e
        except openai.APIConnectionError as e:  # включает и APITimeoutError
            last_exc = e
        if attempt == 2:
            assert last_exc is not None
            raise last_exc
        pause = 2 ** attempt  # 1, 2, 4 секунды
        log.warning(
            "LLM не ответила (попытка %d/3: %s: %s) — жду %d с и повторяю",
            attempt + 1, type(last_exc).__name__, last_exc, pause,
        )
        await asyncio.sleep(pause)


def build_system_prompt(name: str, facts: list[str]) -> str:
    memory_block = f"Тебя зовут {name}.\n\n" if name else ""
    if facts:
        listed = "\n".join(f"- {f}" for f in facts)
        memory_block += f"Что ты помнишь о человеке:\n{listed}\n"
    else:
        memory_block += "Ты пока почти ничего не знаешь о человеке — узнавай его в разговоре.\n"
    return SYSTEM_PROMPT.format(memory_block=memory_block)


async def chat(history: list[tuple[str, str]], system_prompt: str) -> str:
    """Спрашивает у модели ответ. history — список (роль, текст). Бросает исключение при сбое."""
    messages = [{"role": "system", "content": system_prompt}]
    messages += [{"role": role, "content": content} for role, content in history]
    response = await _call_with_retry(lambda: client().chat.completions.create(
        model=config.LLM_MODEL,
        messages=messages,
        temperature=1.0,        # [ИЗМЕНЕНО] 0.95 -> 1.0: смелее и разнообразнее
        top_p=0.95,
        presence_penalty=0.7,   # [ИЗМЕНЕНО] 0.6 -> 0.7
        frequency_penalty=0.4,  # [ИЗМЕНЕНО] 0.35 -> 0.4
        max_tokens=700,
        **_thinking_kwargs(),
    ))
    text = (response.choices[0].message.content or "").strip()
    # некоторые модели-«думатели» оставляют размышления в тексте — срезаем их
    if "</think>" in text:
        text = text.split("</think>")[-1].strip()
    if not text:
        raise RuntimeError("пустой ответ модели")
    return text


FACTS_PROMPT = """\
Ниже — фрагмент переписки Лизы с человеком. Выпиши устойчивые факты о человеке \
(имя, возраст, город, работа, учёба, увлечения, вкусы, важные события), \
которых Лизе стоит помнить. Только то, что реально сказано человеком, без выдумок. \
Кратко, каждая строка — один факт, например: "Имя: Алекс", "Любит рок", "Работает программистом".
Верни JSON-массив строк. Если фактов нет — верни [].

Переписка:
{dialogue}
"""


async def extract_facts(dialogue: str) -> list[str]:
    """Раз в N сообщений Лиза «осмысливает» разговор и сохраняет факты."""
    response = await _call_with_retry(lambda: client().chat.completions.create(
        model=config.LLM_MODEL,
        messages=[{"role": "user", "content": FACTS_PROMPT.format(dialogue=dialogue)}],
        temperature=0.1,
        max_tokens=250,
        **_thinking_kwargs(),
    ))
    raw = response.choices[0].message.content or ""
    start, end = raw.find("["), raw.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return [str(x).strip() for x in data if str(x).strip()][:8]


async def extract_facts_safe(dialogue: str) -> list[str]:
    try:
        return await extract_facts(dialogue)
    except asyncio.CancelledError:
        raise
    except Exception as e:  # фоновая задача: любые сбои просто пропускаем
        log.warning("Не удалось извлечь факты: %s", e)
        return []
