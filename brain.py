"""Мозг Лизы: общение с LLM (OpenRouter / OpenAI / любая OpenAI-совместимая API)."""
import asyncio
import json
import logging

from openai import AsyncOpenAI

import config
from persona import SYSTEM_PROMPT

log = logging.getLogger(__name__)

_client: AsyncOpenAI | None = None


def client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            base_url=config.LLM_BASE_URL,
            api_key=config.LLM_API_KEY or "missing",
            timeout=90,
            max_retries=1,
        )
    return _client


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
    response = await client().chat.completions.create(
        model=config.LLM_MODEL,
        messages=messages,
        temperature=0.95,
        top_p=0.95,
        presence_penalty=0.6,
        frequency_penalty=0.35,
        max_tokens=700,
    )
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
    response = await client().chat.completions.create(
        model=config.LLM_MODEL,
        messages=[{"role": "user", "content": FACTS_PROMPT.format(dialogue=dialogue)}],
        temperature=0.1,
        max_tokens=250,
    )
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
