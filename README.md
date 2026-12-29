<div align="center">
  <img src="assets/banner-liza.svg" width="100%" alt="Liza.exe — flirty telegram bot"/>
</div>

<div align="center">
  <img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=21&duration=3000&pause=900&color=FF2E97&center=true&vCenter=true&width=680&lines=%D0%9B%D0%B8%D0%B7%D0%B0%20%E2%80%94%20%D0%B8%D0%B3%D1%80%D0%B8%D0%B2%D1%8B%D0%B9%20Telegram-%D0%B1%D0%BE%D1%82%20%D1%81%20%D0%BF%D0%B0%D0%BC%D1%8F%D1%82%D1%8C%D1%8E;aiogram%203%20%C2%B7%20SQLite%20%C2%B7%20LLM%20%C2%B7%20NVIDIA%20NIM;%D0%BE%D0%BD%D0%B0%20%D0%BF%D0%BE%D0%BC%D0%BD%D0%B8%D1%82%20%D0%B2%D1%81%D1%91%2C%20%D1%87%D1%82%D0%BE%20%D1%82%D1%8B%20%D1%80%D0%B0%D1%81%D1%81%D0%BA%D0%B0%D0%B7%D0%B0%D0%BB;Press%20DEL%20to%20enter%20SETUP%E2%80%A6" alt="typing"/>
</div>

<a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-ff2e97?style=for-the-badge&labelColor=0d0b14&logo=python&logoColor=ff66cc" alt="Python"/></a>
<a href="https://docs.aiogram.dev"><img src="https://img.shields.io/badge/aiogram%203-b026ff?style=for-the-badge&labelColor=0d0b14&logo=telegram&logoColor=ff66cc" alt="aiogram 3"/></a>
<a href="https://sqlite.org"><img src="https://img.shields.io/badge/SQLite-ff2e97?style=for-the-badge&labelColor=0d0b14&logo=sqlite&logoColor=ff66cc" alt="SQLite"/></a>
<a href="https://platform.openai.com/docs"><img src="https://img.shields.io/badge/OpenAI--compatible%20API-b026ff?style=for-the-badge&labelColor=0d0b14&logo=openai&logoColor=ff66cc" alt="OpenAI-compatible API"/></a>
<a href="https://build.nvidia.com"><img src="https://img.shields.io/badge/NVIDIA%20NIM-ff2e97?style=for-the-badge&labelColor=0d0b14&logo=nvidia&logoColor=ff66cc" alt="NVIDIA NIM"/></a>
<a href="https://www.gnu.org/software/bash/"><img src="https://img.shields.io/badge/Bash-b026ff?style=for-the-badge&labelColor=0d0b14&logo=gnubash&logoColor=ff66cc" alt="Bash"/></a>
<a href="https://www.kernel.org"><img src="https://img.shields.io/badge/Linux-ff2e97?style=for-the-badge&labelColor=0d0b14&logo=linux&logoColor=ff66cc" alt="Linux"/></a>
<a href="https://geany.org"><img src="https://img.shields.io/badge/Geany-b026ff?style=for-the-badge&labelColor=0d0b14&logoColor=ff66cc" alt="Geany"/></a>

---

## 💋 Что умеет

- 🧠 **Память** — помнит всю переписку (SQLite) и выписывает факты о тебе: имя, вкусы, работу, увлечения.
- 😏 **Характер** — игривая, раскованная, говорит двусмысленно и с намёком. Характер целиком в `persona.py` — меняешь текст, получаешь другого человека.
- 💌 **Пишет первой** — пропал на несколько часов? Лиза сама напомнит о себе (даже со ссылкой на то, что ты рассказывал).
- 🛟 **Не молчит** — если LLM недоступна, отвечает запасными фразами и восстанавливается сама (ретраи с backoff на 429/5xx).

## 🗺️ Архитектура

```mermaid
flowchart LR
    U([👤 Пользователь]) <--> T["bot.py<br/>aiogram 3"]
    T --> B["brain.py<br/>LLM-клиент + ретраи"]
    B <--> API[("LLM API<br/>NVIDIA NIM / OpenRouter")]
    T --> M["memory.py<br/>SQLite"]
    M --> DB[("liza_memory.db")]
    T -.->|"poke_loop:<br/>пишет первой"| U
    B -.->|"каждые N сообщений:<br/>извлечение фактов"| M
```

```text
$ liza --boot
Memory Test ................. 65536K OK
liza_memory.db .............. mounted
Floppy disk(s) fail (40)    # на память Лизы это не влияет
Liza.exe loaded ............. OK
```

## ⌨️ Команды

| Команда  | Что делает                             |
|----------|----------------------------------------|
| `/start` | знакомство                             |
| `/memory`| что Лиза о тебе запомнила              |
| `/reset` | забыть всё, начать с чистого листа     |
| `/help`  | подсказка                              |

## 🚀 Быстрый старт

```bash
cp .env.example .env        # впиши BOT_TOKEN и LLM_API_KEY
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
chmod +x run.sh
./run.sh
```

## ⚙️ Переменные `.env`

| Переменная      | Зачем                                                              |
|-----------------|--------------------------------------------------------------------|
| `BOT_TOKEN`     | токен бота от [@BotFather](https://t.me/BotFather)                 |
| `LLM_API_KEY`   | ключ LLM: `nvapi-…` с [build.nvidia.com](https://build.nvidia.com) или ключ [OpenRouter](https://openrouter.ai/keys) |
| `LLM_BASE_URL`  | для NVIDIA: `https://integrate.api.nvidia.com/v1` · для OpenRouter: `https://openrouter.ai/api/v1` |
| `LLM_MODEL`     | модель, например `qwen/qwen4-35b-a3b` (NVIDIA) или любая `:free` у OpenRouter |
| `LLM_THINKING`  | `1` — «размышления» модели включить (медленнее), `0` — отключить (быстрее) |
| `CONTEXT_LIMIT` | сколько последних сообщений Лиза держит в голове                   |
| `FACTS_LIMIT`   | максимум фактов о человеке                                         |
| `POKE_ENABLED`  | `1` — может писать первой, `0` — нет                               |
| `POKE_HOURS`    | через сколько часов молчания написать первой                       |

## 🔒 Безопасность

- `.env` (токены) и `liza_memory.db` (личная память) **никогда не коммитятся** — `.gitignore` уже настроен.
- Ключи храни только в `.env`; в репозитории лежит только шаблон `.env.example`.
- Лиза флиртует и шутит намёками, но откровенный контент не пишет (блок «Границы» в `persona.py`). 18+, но по-доброму.

## 📂 Файлы

| Файл         | Зачем                                        |
|--------------|----------------------------------------------|
| `bot.py`     | запуск, команды, антифлуд, логика Telegram   |
| `persona.py` | характер Лизы — редактируй и меняй личность  |
| `brain.py`   | LLM-клиент: ретраи, таймауты, извлечение фактов |
| `memory.py`  | долговременная память (SQLite)               |
| `config.py`  | настройки и лимиты                           |

---

<div align="center">

**Press DEL to enter SETUP… Лиза ушла спать 😴**

<sub>neon catgirl hacker · aiogram 3 · CRT forever</sub>

</div>
