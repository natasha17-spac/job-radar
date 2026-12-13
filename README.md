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

