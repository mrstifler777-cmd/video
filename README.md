# Automated TikTok Video Creation

Этот репозиторий содержит прототип пайплайна, который автоматически:

1. Генерирует сценарий и список шотов через OpenAI (ChatGPT).
2. Получает для каждого шота визуал через OpenAI Images (или рисует заглушку, если ключа нет).
3. Синтезирует озвучку при помощи ElevenLabs (или создаёт тихую дорожку локально).
4. Собирает вертикальный ролик 1080x1920 в MoviePy.
5. По желанию публикует ролик в TikTok через Commercial Content Posting API.

## Быстрый старт

### Автоматический скрипт

1. Сделайте файл исполняемым (нужно один раз): `chmod +x scripts/run_pipeline.sh`.
2. Запустите:

   ```bash
   ./scripts/run_pipeline.sh "Тестовая тема" /tmp/demo.mp4 "Подпись"
   ```

   Скрипт сам установит зависимости, предупредит об отсутствующих API ключах и по умолчанию добавит `--skip-upload`. Чтобы пробовать загрузку в TikTok, задайте `SKIP_UPLOAD=0 ./scripts/run_pipeline.sh ...` и заранее экспортируйте токены.

### Ручной запуск

1. Установите зависимости:

   ```bash
   pip install -r requirements.txt
   ```

2. Экспортируйте нужные ключи (минимум `OPENAI_API_KEY`).

   ```bash
   export OPENAI_API_KEY="sk-..."
   export ELEVENLABS_API_KEY="..."           # опционально
   export ELEVENLABS_VOICE_ID="21m00Tcm4TlvDq8ikWAM"  # по умолчанию
   export TIKTOK_ACCESS_TOKEN="..."          # потребуется для загрузки
   export TIKTOK_OPEN_ID="..."
   ```

3. Запустите генерацию ролика:

   ```bash
   python -m src.main "Тренды ИИ ноября"
   ```

   Используйте `--skip-upload`, чтобы не отправлять видео в TikTok во время локальной отладки.

4. Готовый `output.mp4` появится по пути, указанному в `--output` (по умолчанию `/workspace/output.mp4`).

## Файлы

- `src/automation/video_pipeline.py` — основной пайплайн: сценарий → визуалы → озвучка → монтаж → TikTok.
- `src/main.py` — CLI-обвязка.
- `scripts/run_pipeline.sh` — упрощённый установщик зависимостей и раннер.
- `requirements.txt` — список зависимостей.

## Ограничения

- Для полноценной работы нужны актуальные токены OpenAI, ElevenLabs и TikTok.
- Текущая версия создаёт простые клипы из статичных сцен. Можно расширить анимацией, субтитрами и другими спецэффектами.
- В TikTok API необходимо получить разрешение на Commercial Content Posting и настроить refresh токены.
