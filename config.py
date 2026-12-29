"""Настройки Лизы. Секреты лежат в файле .env (рядом), остальное можно менять здесь."""
from pathlib import Path

from dotenv import load_dotenv
import os

load_dotenv(Path(__file__).parent / ".env")

# --- Telegram ---
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()

# --- Мозг (LLM) ---
LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1").strip().rstrip("/")
LLM_API_KEY: str = os.getenv("LLM_API_KEY", "").strip()
LLM_MODEL: str = os.getenv("LLM_MODEL", "deepseek/deepseek-chat-v3.1:free").strip()

# «Размышления» модели (reasoning). 1 = включены (медленнее, глубже),
# 0 = отключены (быстрее — обычный чат). Для NVIDIA NIM/Qwen шлём enable_thinking=false
LLM_THINKING: bool = os.getenv("LLM_THINKING", "0") == "1"

# --- Память ---
DB_PATH: Path = Path(__file__).parent / "liza_memory.db"
CONTEXT_LIMIT: int = int(os.getenv("CONTEXT_LIMIT", "24"))   # сообщений в краткосрочной памяти
FACTS_LIMIT: int = int(os.getenv("FACTS_LIMIT", "40"))       # максимум фактов о человеке

# --- Сообщения первой (когда собеседник пропал) ---
POKE_ENABLED: bool = os.getenv("POKE_ENABLED", "1") == "1"
POKE_HOURS: float = float(os.getenv("POKE_HOURS", "4"))
POKE_CHECK_EVERY_SEC: int = 300  # как часто проверять пропажу (5 минут)

# --- Прочее ---
REPLY_MAX_CHARS: int = 4000        # лимит Telegram ~4096, режем с запасом
FACTS_EVERY_N_MSGS: int = 12       # раз в N сообщений Лиза «осмысливает» диалог и запоминает факты
