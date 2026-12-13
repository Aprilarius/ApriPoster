<div align="center">
  <img src="docs/assets/cover.jpg" alt="ApriPoster — VK to Telegram Autoposter" width="100%" />

  <h1>ApriPoster</h1>
  <p><strong>Лёгкий и портативный автопостер ВКонтакте → Telegram с предмодерацией в 1 тап, умной фильтрацией и веб-панелью без Node.js</strong></p>

  <p>
    <img src="https://img.shields.io/badge/version-1.0.0-38bdf8?style=flat-square" alt="Version 1.0.0" />
    <img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+" />
    <img src="https://img.shields.io/badge/FastAPI-HTMX-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI + HTMX" />
    <img src="https://img.shields.io/badge/aiogram-3.x-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="aiogram 3" />
    <img src="https://img.shields.io/badge/license-MIT-22c55e?style=flat-square" alt="MIT License" />
  </p>

  <p>
    <a href="https://aprilarius.github.io/ApriPoster/">🌐 Страница проекта (GitHub Pages)</a> •
    <a href="#скриншоты">📸 Скриншоты</a> •
    <a href="#быстрый-старт">🚀 Быстрый старт</a> •
    <a href="CHANGELOG.md">📋 Changelog</a>
  </p>
</div>

---

## Зачем ApriPoster?

**ApriPoster** создан для админов, которые ведут каналы одновременно во ВКонтакте и Telegram. Он забирает посты из **любых открытых пабликов и страниц ВК** (как своих, так и чужих), аккуратно очищает их от ВК-разметки и отправляет вам в бота на предмодерацию или в очередь по расписанию.

### Ключевые возможности
- **Строгий фильтр контента:** переносит **только** текст, фото (1–10 шт. в максимальном разрешении) и текст + фото. Репосты (`copy_history`), реклама (`marked_as_ads`) и посты с видео, музыкой, опросами, клипами или документами **пропускаются автоматически**.
- **Безопасный запуск «когда нужно»:** если программа не включалась несколько дней, при старте она не завалит канал сотнями старых постов — работают окна свежести (`max_age_hours`), лимит (`fetch_limit`) и двойная дедупликация (по ID и по SHA-256 хэшу контента).
- **Предмодерация в 1 тап в Telegram:**
  - `✅ Опубликовать` • `🕒 В очередь` • `⏰ +1ч` / `⏰ +3ч` • `✏️ Править` • `❌ Пропустить` • `🔗 Пост в ВК`
  - **Без API-ключей:** кнопка `✏️ Править` позволяет отредактировать текст встроенным **AI-редактором самого Telegram** перед отправкой боту.
  - **Опциональный AI-адаптер:** можно подключить OpenAI / OpenRouter / Gemini API для кнопки `✨ AI-рерайт` и автосжатия длинных подписей.
- **Решение проблемы лимита 1024 символа:**
  - `hidden_link` (скрытая ссылка-превью для 1 фото до 4096 симв.),
  - `split_message` (альбом + текст следом),
  - `ai_compress` (если настроен AI-ключ).
- **Умная очистка текста и песочница:** удаление `[club123|упоминаний]`, `#хештег@группа`, обрезка «хвостов», стоп-слова, замены `Найти => Заменить` и `re:регулярка`.
- **Веб-панель без Node.js (`FastAPI + Jinja2 + HTMX`):** работает в одном процессе с ботом (~50–100 МБ RAM), подходит для Windows ПК, старого Android (Termux) и VPS (Docker).

---

## Скриншоты

<table>
  <tr>
    <td width="50%">
      <strong>Потоки ВК → Telegram и статистика</strong><br />
      <img src="docs/assets/dashboard.png" alt="Dashboard" />
    </td>
    <td width="50%">
      <strong>Очередь, миниатюры и точное время</strong><br />
      <img src="docs/assets/queue.png" alt="Queue" />
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>Настройка фильтров, замен и песочница</strong><br />
      <img src="docs/assets/pipeline_form.png" alt="Pipeline Settings" />
    </td>
    <td width="50%">
      <strong>Диагностика и JSON-бэкап (ПК ↔ Termux)</strong><br />
      <img src="docs/assets/settings.png" alt="Settings & Backup" />
    </td>
  </tr>
</table>

---

## Архитектура

```mermaid
flowchart LR
    VK["VK API v5.199\n(wall.get)"] --> Filter["Фильтр и очистка\n(Только текст + фото,\nбез репостов/рекламы)"]
    Filter --> Dedup["Дедупликация\n(SQLite: ID + content_hash)"]
    Dedup --> Mod["Предмодерация в боте\n(aiogram 3)"]
    Dedup --> Queue["Очередь и расписание\n(интервалы, тихие часы)"]
    Mod --> Pub["Telegram Publisher\n(1024-char стратегии)"]
    Queue --> Pub
    Pub --> TG["Telegram-канал"]
    Web["Web UI\n(FastAPI + HTMX)"] -.-> Dedup
    Web -.-> Queue
```

---

## Быстрый старт

### 1. Подготовка `.env`
Скопируйте `.env.example` в `.env` и заполните:
- `TG_BOT_TOKEN` — токен от `@BotFather` (бота нужно добавить админом в ваш Telegram-канал).
- `ADMIN_TG_IDS` — ваш числовой Telegram ID (можно узнать у `@userinfobot`).
- `VK_TOKEN` — сервисный или пользовательский токен ВК.

### 2. Запуск на Windows
Дважды кликните **`start.bat`** (или запустите в терминале):
```bat
start.bat
```
Веб-панель откроется на `http://127.0.0.1:8000`.

### 3. Запуск на старом Android (Termux)
Установите **Termux** из F-Droid:
```bash
pkg update && pkg install python git
git clone https://github.com/Aprilarius/ApriPoster.git
cd ApriPoster
cp .env.example .env
# заполните .env (для доступа по Wi-Fi укажите WEB_HOST=0.0.0.0 и WEB_AUTH_PASSWORD)
bash start.sh
```

### 4. Запуск в Docker (VPS 24/7)
```bash
cp .env.example .env
# задайте токены и WEB_AUTH_PASSWORD в .env
docker compose up -d --build
```

---

## Безопасность
- **Fail-closed бот:** если `ADMIN_TG_IDS` пуст, бот отклоняет все входящие сообщения и команды.
- **Защита Web UI:** при заданном `WEB_AUTH_PASSWORD` включается HTTP Basic Auth (рекомендуется для `WEB_HOST=0.0.0.0` и Docker).
- **Защита от SSRF и утечек:** валидация публичных URL перед загрузкой фото (лимит 15 МБ), редактирование токенов в логах `/logs` и алертах, лимит 2 МБ на импорт JSON.

---

## Лицензия
Распространяется под лицензией [MIT](LICENSE).
