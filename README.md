# job-radar

Локальный анализатор рынка IT-вакансий Польши.

Сбор вакансий JustJoin использует JSON API сайта, обходит категории и страницы
и делает паузу 1,2 секунды между запросами.

```bash
cd ~/Projects/job-radar
uv sync
cp .env.example .env
uv run job-radar init
uv run job-radar collect
uv run job-radar serve
uv run pytest
```

По умолчанию данные хранятся в `data/jobs.sqlite`. Для Neon укажите
`DATABASE_URL` в `.env`; переменные сбора и их значения по умолчанию находятся
в `.env.example`. Отчёты хранятся в `reports/`, логи — в `logs/`.
Сервер слушает только `127.0.0.1:8765`.

Основные команды:

```bash
uv run job-radar collect [--force]
uv run job-radar serve
uv run job-radar status
uv run job-radar report --view "Весь рынок" --days 30
uv run job-radar desktop-link
uv run job-radar schedule install --time 18:00
uv run job-radar schedule uninstall
uv run job-radar schedule status
```

Источники настраиваются как классы `Source` в `src/job_radar/sources`.
Группы добавляются в `config/groups.yaml`, синонимы навыков — в
`config/skill_aliases.yaml`, типы компаний — в `config/companies.yaml`.
