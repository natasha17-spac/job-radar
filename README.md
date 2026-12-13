# job-radar

Локальный анализатор рынка IT-вакансий Польши.

```bash
cd ~/Projects/job-radar
uv sync
uv run job-radar collect
uv run job-radar serve
uv run pytest
```

Данные хранятся в `data/jobs.sqlite`, отчёты в `reports/`, логи в `logs/`.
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
