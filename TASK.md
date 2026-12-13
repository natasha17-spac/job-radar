# job-radar — ТЗ для агента (версия 2)

Репозиторий: https://github.com/natasha17-spac/job-radar

Это полное техническое задание. Выполняй его **строго по шагам, по порядку**. После каждого шага — коммит, короткий отчёт и **остановка до моего ответа**. Не начинай следующий шаг, пока я не напишу «дальше».

---

## 0. Правила работы (прочитать первыми)

1. **Никаких выдуманных данных в базе и в тестах источников.** Тестовые файлы (fixtures) — только реальные ответы сайтов, сохранённые тобой. Если данные не получилось достать — остановись и честно напиши, что пробовал и что не вышло.
2. **Не угадывать поля.** Не вытаскивать название или компанию из URL, не парсить HTML-карточки, если у сайта есть JSON. Нет поля → `unknown`, в интерфейсе «не указано».
3. **«Тесты зелёные» ≠ готово.** Каждый шаг закрывается проверкой из раздела «Готово, когда», с реальными цифрами и примерами, которые я могу сверить с сайтом.
4. **Не делать несколько шагов сразу.** Один шаг → коммит → отчёт → стоп.
5. **Заглушки в UI** разрешены только на шаге 7 и только при включённом флаге `DEMO_DATA=1`, с заметной плашкой «Демо-данные» на экране.
6. Секреты (`DATABASE_URL`) — только в `.env` (в `.gitignore`) и в GitHub Secrets. Никогда не коммитить.
7. Вежливый сбор: не чаще 1 запроса в 1–2 секунды на сайт, честный User-Agent (`job-radar/1.0 (personal research)`), без обхода капч. LinkedIn и сайты с логином — не трогать.
8. Отчёт после шага: что сделано, какие команды запустить, что проверить, известные проблемы. Коротко.

### Ошибки прошлой попытки — не повторять
- Сборщик брал одну HTML-страницу и получил 50 вакансий вместо тысяч.
- Название и компания «угадывались» из URL (`company = "nest"`).
- Модули нормализации были написаны, но не вызывались при сборе → зарплаты и навыки пустые.
- Графики с одной точкой и захардкоженными нулями, кнопки без обработчиков.
- Тестовые данные были выдуманы; тест закреплял неверное поведение («B2B, Permanent» → `b2b` вместо `any`).

---

## 1. Что строим (коротко)

Сервис, который:
1. **Автоматически по расписанию** (GitHub Actions) собирает IT-вакансии с польских сайтов и пишет их в **PostgreSQL (Neon)**.
2. Считает ежедневные метрики по **«инструментам»** — специальностям и их наборам (Python, Go, Rust, Frontend, AI, «React+»…).
3. Показывает их в **локальной веб-панели в стиле торгового терминала** (как TradingView): справа список инструментов с изменениями, в центре большой график выбранной метрики, внизу кнопки периода, справа снизу карточка инструмента, события, сезонность.
4. Хранит мои настройки (инструменты, виды, уведомления) в той же базе.
5. По запросу экспортирует автономный HTML-снимок.

Источники по порядку: **justjoin.it → nofluffjobs.com → theprotocol.it**. Позже (отдельно): it.pracuj.pl.

---

## 2. Стек и библиотеки (не менять без согласования)

**Бэкенд (Python 3.12+)**
| Назначение | Библиотека |
|---|---|
| Зависимости, запуск | `uv` |
| HTTP-запросы | `httpx` |
| Браузер (только поиск API и сайты с защитой) | `playwright` |
| База (одинаковый код для Postgres и SQLite) | `SQLAlchemy 2` (Core), `alembic` для миграций |
| Драйвер Postgres | `psycopg[binary]` 3 |
| Настройки из env/.env | `pydantic-settings` |
| Модели данных | `pydantic` 2 |
| CLI | `typer` |
| Веб-сервер | `fastapi`, `uvicorn`, `jinja2` |
| Конфиги | `pyyaml` |
| Тесты | `pytest`, `pytest-httpx`, `freezegun` |
| Линтер/формат | `ruff` |

**Фронтенд (без сборщика: без webpack/vite/npm-сборки)**
| Назначение | Библиотека |
|---|---|
| Главный график (свечи, линия, «объём», перекрестие, масштаб) | **TradingView Lightweight Charts** v4.2.x, standalone production build |
| Второстепенные графики (доли, столбики, сезонность) | **Apache ECharts** v5.5.x |
| Интерактивность | ванильный JS (ES-модули), без фреймворков |

- Обе библиотеки скачать с зафиксированной версией в `web/static/vendor/` (работа без интернета).
- **Лицензия Lightweight Charts требует атрибуции**: в углу графика или в подвале ссылка «Charts by TradingView» на https://www.tradingview.com/.

**Инфраструктура**
- База в облаке: **Neon** (бесплатный Postgres). Локально без `DATABASE_URL` — SQLite `data/jobs.sqlite`.
- Расписание: **GitHub Actions**.
- Панель запускается локально: `job-radar serve` → http://127.0.0.1:8765, читает ту же базу (Neon).

---

## 3. Структура репозитория

```
job-radar/
  .github/workflows/
    collect.yml          # сбор по расписанию + кнопка ручного запуска
    ci.yml               # ruff + pytest на каждый push/PR
    keepalive.yml        # не дать GitHub отключить расписание
  alembic/ + alembic.ini
  config/
    instruments.yaml     # стартовые инструменты (загружаются в БД при init)
    skill_aliases.yaml   # синонимы навыков
    companies.yaml       # компания → тип
    languages.yaml       # распознавание языков (English, Polish, German…)
  docs/
    sources/justjoin.md  # как найден API, какие поля, пример запроса
    metrics.md           # определение каждой метрики
  src/job_radar/
    config.py            # pydantic-settings
    db/                  # engine, таблицы (SQLAlchemy Core), репозитории
    sources/             # base.py, justjoin.py, nofluff.py, theprotocol.py
    normalize/           # salary, contract, seniority, location, skills,
                         # languages, company_type, dedupe, instruments
    fx.py                # курсы NBP
    collect.py           # оркестрация сбора
    schedule.py          # логика «пора ли собирать»
    closing.py           # закрытие вакансий
    metrics.py           # расчёт daily_metrics
    events.py            # генерация «новостей»
    alerts.py            # проверка уведомлений
    export.py            # HTML-снимок
    cli.py
    web/
      app.py             # FastAPI: страницы + JSON API
      templates/         # terminal.html, settings.html, export.html
      static/
        css/app.css
        js/              # main.js, chart.js, watchlist.js, details.js,
                         # settings.js, api.js, format.js
        vendor/          # lightweight-charts.standalone.production.js, echarts.min.js
  tests/
    fixtures/<source>/   # РЕАЛЬНЫЕ ответы сайтов
  .env.example
  pyproject.toml
  README.md
```

---

## 4. Модель данных

Экономим место (лимит Neon Free — 1 ГБ): **полные тексты описаний не храним**, только извлечённые поля и `description_hash`. Ежедневные «снимки» всех вакансий не храним — активность считается по `first_seen` / `last_seen` / `closed_at`.

| Таблица | Поля |
|---|---|
| `offers` | `id` (`<source>:<external_id>`), `source`, `url`, `title`, `company`, `company_type` (`product/outsource/agency/body_leasing/unknown`), `seniority` (`junior/mid/senior/lead/unknown`), `work_mode` (`remote/hybrid/office/unknown`), `ad_language` (`pl/en/other/unknown`), `description_hash`, `first_seen`, `last_seen`, `closed_at` (nullable), `missed_runs` (int), `dedupe_key` |
| `offer_locations` | `offer_id`, `city`, `country`, `is_poland` (bool) |
| `salaries` | `offer_id`, `contract` (`b2b/uop/zlecenie/dzielo/any/unknown`), `min_raw`, `max_raw`, `currency`, `period` (`month/hour/day/year`), `gross_net` (`gross/net/net_plus_vat/unknown`), `min_pln_month`, `max_pln_month`, `min_pln_hour`, `max_pln_hour` |
| `skills` | `offer_id`, `skill` (нормализованный), `raw_skill`, `kind` (`required/nice`), `level` (nullable) |
| `offer_languages` | `offer_id`, `language` (`english/polish/german/…`), `level` (`A1…C2/native/unknown`), `required` (bool) |
| `instruments` | `id`, `ticker` (`PY`, `GO`, `REACT+`…), `name`, `section` (`Языки/Направления/Мои корзины`), `rules_json`, `position`, `visible`, `color` |
| `offer_instruments` | `offer_id`, `instrument_id` (пересчитывается при изменении правил) |
| `daily_metrics` | `date`, `instrument_id`, `metric` (ключ, см. §6), `segment` (`all/junior/mid/senior/lead`), `value`, `p10`, `p25`, `p75`, `p90`, `n`; уникальный ключ (date, instrument_id, metric, segment) |
| `runs` | `id`, `source`, `started_at`, `finished_at`, `trigger` (`schedule/manual/local`), `offers_count`, `status` (`ok/failed/suspicious/skipped`), `error` |
| `fx_rates` | `date`, `currency`, `rate_pln` |
| `events` | `id`, `date`, `instrument_id` (nullable), `kind`, `text`, `payload_json` |
| `alerts` | `id`, `instrument_id`, `metric`, `segment`, `condition` (`above/below/change_pct_up/change_pct_down`), `threshold`, `window_days`, `active`, `last_triggered_at` |
| `alert_hits` | `id`, `alert_id`, `date`, `value`, `seen` (bool) |
| `settings` | `key`, `value_json` (последний инструмент, метрика, таймфрейм, тема и т.п.) |

Индексы: `offers(last_seen)`, `offers(closed_at)`, `offer_instruments(instrument_id)`, `daily_metrics(instrument_id, metric, date)`.

---

## 5. Правила нормализации

1. **Уровень.** Поле сайта → иначе по названию (`junior`; `mid`, `regular` → `mid`; `senior`; `lead`, `principal`, `head`, `staff` → `lead`) → иначе `unknown`.
2. **Контракт.** `b2b`; `uop` (umowa o pracę, permanent, employment contract); `zlecenie` (mandate); `dzielo`. Если сайт пишет «Any» или несколько контрактов **без отдельных вилок** → `any`. Если у каждого контракта своя вилка → отдельная строка в `salaries` на каждый.
3. **Брутто/нетто.** Как указано на сайте. B2B без пометки → `net_plus_vat`. UoP без пометки → `gross` (так принято на польских сайтах; отметь это в `docs/metrics.md`).
4. **Деньги.** Перевод в PLN по курсу NBP (`https://api.nbp.pl/api/exchangerates/rates/a/{code}/?format=json`, таблица A) на дату сбора, кэш в `fx_rates`. Месяц = час × 168 = день × 21 = год / 12. Час = месяц / 168. **Никогда не смешивать** B2B и UoP, брутто и нетто в одной цифре.
5. **Локация.** Каждый город отдельной строкой, флаг `is_poland`. Вакансии только за границей по умолчанию исключаются из всех метрик (фильтр «Польша / за границей» в настройках).
6. **Навыки.** Через `skill_aliases.yaml` (минимум: `Amazon EKS→EKS`, `REST APIs→REST API`, `Anthropic Claude→Claude`, `Golang→Go`, `ReactJS/React.js→React`, `Node→Node.js`, `TS→TypeScript`, `k8s→Kubernetes`). Отдельно хранить `required` и `nice`.
7. **Языки.** Из поля языков сайта, если есть; иначе по ключевым словам в описании (`languages.yaml`: `english`, `angielski`, `polish`, `polski`, `german`, `niemiecki`…) + уровень (`B2`, `C1`, `fluent`, `komunikatywny`…). `ad_language` — язык самого объявления (определить по названию/описанию).
8. **Тип компании.** Сначала `companies.yaml` (заполнить стартовый список: EPAM, emagine, Link Group, Scalo, DCG, Antal, Hays, Michael Page, Experis, Sii, Capgemini, Accenture, Luxoft, SoftServe, Software Mind, Spyrosoft, 10Clouds, STX Next, Netguru, Allegro, Revolut, Booksy, DocPlanner и т.п. — тип ставь только там, где уверен). Иначе по ключевым словам в описании: агентство («dla naszego klienta», «on behalf of our client», «agencja», «recruitment agency»); аутсорс/body leasing («software house», «projekty dla klientów», «outsourcing», «body leasing»); продукт («nasz produkt», «our product», «our platform»). Иначе `unknown`. Вариант с LLM — не сейчас.
9. **Дубли.** `dedupe_key` = нормализованная компания + нормализованное название (без города, без «(k/m)», «- remote» и т.п.) + основная вилка. Метрики считаются по **уникальным** вакансиям; число объявлений — отдельная метрика.
10. **Закрытие.** После успешного сбора источника: вакансии этого источника, которых нет в сборе, получают `missed_runs += 1`; при `missed_runs >= 2` → `closed_at` = дата первого пропущенного сбора. Если вакансия вернулась — `missed_runs = 0`, `closed_at = NULL` (переоткрытие отметить в `events`).
11. **Подозрительный сбор.** Если источник вернул на 40%+ меньше вакансий, чем в прошлый успешный сбор → `status = suspicious`, закрытия по этому источнику **не проставлять**, метрики за день не пересчитывать по этому источнику.

---

## 6. Метрики (ключи для `daily_metrics`)

Считаются для каждого инструмента и каждого сегмента уровня (`all/junior/mid/senior/lead`), по уникальным вакансиям в Польше (если не включено иное).

| Ключ | Что это | Тип графика |
|---|---|---|
| `active` | активные уникальные вакансии на дату | линия; свечи на недельном/месячном интервале |
| `ads` | активные объявления (с дублями) | линия |
| `new` | новые за день | столбики «объём» (зелёные) |
| `closed` | закрытые за день | столбики «объём» (красные) |
| `salary_b2b_month` | медиана B2B, PLN/мес, + p10/p25/p75/p90 | свеча-разброс |
| `salary_b2b_hour` | то же в PLN/час | свеча-разброс |
| `salary_uop_month` | медиана UoP брутто, PLN/мес | свеча-разброс |
| `salary_disclosed_share` | % вакансий с указанной зарплатой | линия, % |
| `junior_share` | % junior | линия, % |
| `remote_share` | % удалённых | линия, % |
| `agency_share` | % от агентств | линия, % |
| `ai_mention_share` | % вакансий (вне инструмента AI), где упоминаются AI/LLM/GenAI/агенты | линия, % |
| `skill_share:<skill>` | % вакансий инструмента, где требуется навык (топ-30 навыков инструмента) | линия, % |
| `lang_share:<language>` | % вакансий, где требуется язык (english, polish, german) | линия, % |
| `avg_open_days` | средний срок жизни закрытых за последние 30 дней вакансий | линия, дни |

Правило: если `n < 10` — значение сохраняем, но в UI показываем серым с подписью «мало данных (n=…)».

---

## 7. Инструменты

`rules_json`:
```json
{
  "skills_any": ["React"],          
  "title_any": ["frontend", "front-end", "react"],
  "title_none": ["backend"],
  "match": "any",                    
  "include": ["FRONT", "FULLSTACK"],
  "seniority": ["junior","mid","senior","lead"]
}
```
- `match: any` — достаточно навыка или слова в названии; `all` — нужно и то и другое.
- `include` — корзина из других инструментов (объединение).
- Слово `Go` искать только как навык (`Go`/`Golang`), не в тексте.

Стартовый набор (`config/instruments.yaml`):
- **Языки:** PY (Python), GO, RUST, JAVA, TS (JavaScript/TypeScript), PHP, NET (.NET/C#), KOTLIN, SWIFT, CPP.
- **Направления:** FRONT, BACK, FULLSTACK, AI (AI/ML/LLM/Data Science/MLOps), DATA (Data Engineer/Analyst), DEVOPS (DevOps/SRE/Platform), QA, MOBILE, SECURITY.
- **Мои корзины:** REACT+ (React + Fullstack с React), ALL (весь рынок).

---

## 8. UI — торговый терминал

Тёмная и светлая тема (по системе + переключатель). Шрифт: системный. Цвета: рост `#089981`, падение `#F23645` (как в TradingView), акцент синий `#2962FF`. Плотная информативная вёрстка, ширина от 1280 px (ноутбук), минимум 1024 px.

### 8.1. Раскладка
```
┌────────────────────── Верхняя панель ──────────────────────────────┐
│ [Тикер ▾]  Метрика [Число вакансий ▾]  Сегмент [Все ▾]  Интервал    │
│ [1Д|1Н|1М]  Тип [Линия|Свечи]  [+ Сравнить]  [🔔]  [Экспорт] [⚙]  │
├──────────────────────────────────────────────┬──────────────────────┤
│ Заголовок: «Python · Число вакансий · 1Д»     │ СПИСОК ИНСТРУМЕНТОВ  │
│ ОТКР 1 204  МАКС 1 260  МИН 1 190  ЗАКР 1 238 │ Инстр. Знач. Изм. %  │
│ +34 (+2,8%)                                   │ ▾ Языки              │
│                                               │  PY   1238 +34 +2,8% │
│        ГЛАВНЫЙ ГРАФИК (Lightweight Charts)    │  GO    212  −3 −1,4% │
│        шкала значений справа                  │ ▾ Направления        │
│                                               │  FRONT 980 …         │
│ ─── «объём»: новые (зел.) / закрытые (красн.) │ ▾ Мои корзины        │
│                                               ├──────────────────────┤
│                                               │ КАРТОЧКА ИНСТРУМЕНТА │
├───────────────────────────────────────────────│ события · сезонность │
│ [1Н 1М 3М 6М 1Г Всё]        обновлено: дата   │                      │
└───────────────────────────────────────────────┴──────────────────────┘
```
Ширина правой колонки — 340 px, перетаскиваемая граница (сохраняется в `settings`).

### 8.2. Главный график
- Lightweight Charts, шкала справа, перекрестие, масштаб колесом, перетаскивание.
- **Линия/область** для количественных и процентных метрик на интервале 1Д.
- **Свечи** на интервалах 1Н и 1М (считать на сервере из дневных значений): open = первое значение периода, close = последнее, high = максимум, low = минимум. Цвет — рост/падение.
- **Свеча-разброс для зарплат**: свечи, где `low = p10`, `open = p25`, `close = p75`, `high = p90`; поверх — линия медианы. Цвет свечи: зелёный, если медиана выросла к прошлой точке, иначе красный. В подсказке явно: «p25–p75, медиана, n».
- **Панель «объём»** под графиком (гистограмма, отдельная шкала, ~20% высоты): новые — зелёные столбики вверх, закрытые — красные. Показывать для метрик `active`/`ads`.
- **Подсказка при наведении**: дата, значение, изменение к предыдущей точке, `n`, новые/закрытые за день.
- **Режим «Сравнить»**: до 4 инструментов на одном графике в % изменения от первой видимой точки (каждый своим цветом из `instruments.color`, легенда сверху).
- **Клик по точке/свече** → выезжающая снизу панель со списком вакансий, появившихся и закрытых в этот день/период (название, компания, уровень, зарплата, ссылка).
- Строка над графиком: ОТКР/МАКС/МИН/ЗАКР за видимый период + изменение абс. и %.
- Атрибуция «Charts by TradingView».

### 8.3. Нижняя панель
- Кнопки периода: **1Н, 1М, 3М, 6М, 1Г, Всё** — меняют видимый диапазон (никаких календарей).
- Справа: «Данные обновлены: <дата последнего успешного сбора>, источники: justjoin ✓ nofluff ✓ …» (значок ⚠ у suspicious/failed с подсказкой).

### 8.4. Список инструментов (справа сверху)
- Сворачиваемые секции: Языки / Направления / Мои корзины.
- Колонки: тикер + название (подсказкой), **последнее значение выбранной метрики**, изменение абс., изменение % — к предыдущей точке выбранного интервала. Рост зелёным, падение красным.
- Сортировка кликом по заголовку колонки; клик по строке — открыть инструмент на графике; клавиши ↑/↓ — переключение.
- Кнопка «+» — создать инструмент/корзину (модальное окно с редактором правил §7 и предпросмотром «сейчас подходит N вакансий»).
- Меню «⋯» у строки: изменить, скрыть, удалить, цвет.

### 8.5. Карточка инструмента (справа снизу)
1. Тикер, название, большое текущее значение выбранной метрики, изменение за день/неделю/месяц.
2. Мини-таблица: активные уникальные / объявления / новые за 7 дней / закрытые за 7 дней / доля с зарплатой.
3. Медианы зарплат: строки junior/mid/senior/lead × колонки B2B/мес, B2B/час, UoP брутто (серым, если n < 10).
4. Топ-10 требований (горизонтальные бары ECharts, % вакансий, required/nice разными оттенками), клик по навыку → открыть метрику `skill_share:<навык>` на главном графике.
5. Языки: % english / polish / german.
6. Доли (маленькие донаты ECharts): контракты, тип компании, режим работы, уровни.
7. Топ-5 компаний по числу уникальных вакансий (+ доля с зарплатой).
8. **События** (как «Новости»): последние 5 из `events` для этого инструмента.
9. **Сезонность**: в какие дни недели публикуют больше всего новых вакансий (ECharts, столбики). Когда данных > 1 года — по месяцам.

### 8.6. Уведомления (🔔)
- Создание: инструмент, метрика, сегмент, условие (выше/ниже порога или изменение на X% за N дней).
- Проверяются после каждого сбора; срабатывания пишутся в `alert_hits` и выводятся счётчиком на колокольчике + в сводке GitHub Actions (job summary).

### 8.7. Страница настроек
1. Инструменты: список, порядок перетаскиванием, видимость, редактирование правил (тот же редактор, что в 8.4).
2. Значения по умолчанию: инструмент, метрика, интервал, период, тема.
3. Фильтры по умолчанию для всех метрик: Польша/за границей, исключать агентства (да/нет), источники.
4. Компании с типом `unknown`, отсортированные по числу вакансий, — выпадающий список типа у каждой; сохраняется в БД (таблица/настройка переопределяет `companies.yaml`).
5. Статус сбора: последние 20 запусков (`runs`), их статус и ошибки.
6. Справка: текущие значения `COLLECT_EVERY_DAYS` / `COLLECT_HOUR_UTC` (только показать; меняются в GitHub).

### 8.8. Состояние
- Выбранный инструмент, метрика, сегмент, интервал, период → в URL (`?i=PY&m=active&s=all&tf=1D&r=3M`) и в `settings` (последнее состояние открывается при запуске).

---

## 9. JSON API (FastAPI)

| Метод | Путь | Ответ |
|---|---|---|
| GET | `/api/instruments` | список инструментов по секциям |
| POST/PUT/DELETE | `/api/instruments[/{id}]` | CRUD; после сохранения — пересчёт `offer_instruments` и метрик этого инструмента |
| POST | `/api/instruments/preview` | `{rules}` → сколько вакансий подходит сейчас + 5 примеров |
| GET | `/api/watchlist?metric=&segment=&tf=` | для каждого инструмента: last, change, change_pct |
| GET | `/api/series?instrument=&metric=&segment=&tf=1D\|1W\|1M` | точки `{time, value}` или `{time, open, high, low, close, median, n}` + volume `{time, new, closed}` |
| GET | `/api/compare?instruments=PY,GO,RUST&metric=&tf=` | серии в % от первой точки |
| GET | `/api/instrument/{ticker}/details` | всё для карточки 8.5 |
| GET | `/api/offers?instrument=&date_from=&date_to=&status=new\|closed` | список вакансий для панели по клику |
| GET/POST/DELETE | `/api/alerts` | уведомления |
| GET/PUT | `/api/settings` | настройки |
| GET | `/api/status` | последние запуски, дата последнего успешного сбора |
| POST | `/api/export` | создать HTML-снимок, вернуть путь |

Все ответы — pydantic-модели. Сервер слушает только `127.0.0.1`.

---

## 10. CLI (`job-radar …`)

| Команда | Что делает |
|---|---|
| `init` | миграции + загрузка `instruments.yaml` и `companies.yaml` в БД |
| `discover justjoin` | Playwright открывает сайт, записывает сетевые запросы с JSON в `docs/sources/justjoin.md` и `tests/fixtures/justjoin/` |
| `collect [--source X] [--if-due] [--force]` | сбор → нормализация → закрытия → метрики → события → уведомления |
| `recompute [--from DATE]` | пересчитать `offer_instruments` и `daily_metrics` |
| `serve [--port 8765]` | запустить панель и открыть браузер |
| `status` | последние запуски |
| `export --instrument PY --metric active --range 3M [--out DIR]` | автономный HTML |
| `inspect --sample 10` | 10 случайных вакансий со всеми полями (для проверки качества) |
| `quality` | отчёт о заполненности полей по источникам (% с зарплатой, навыками, уровнем, городом, контрактом, типом компании) |

---

## 11. Расписание: GitHub Actions

### 11.1. Переменные репозитория (Settings → Secrets and variables → Actions)
- **Variables:** `COLLECT_EVERY_DAYS` (по умолчанию `1`), `COLLECT_HOUR_UTC` (по умолчанию `17`), опционально `COLLECT_WEEKDAY` (0–6, пусто = любой день).
- **Secrets:** `DATABASE_URL` (строка подключения Neon).

### 11.2. Логика «пора ли» (`schedule.py`, покрыть тестами с freezegun)
```python
def is_due(last_ok_date, every_days, at_hour, weekday, now_utc) -> bool:
    if last_ok_date is None:
        return True
    if weekday is not None and now_utc.weekday() != weekday:
        return False
    if now_utc.hour < at_hour:
        return False
    return (now_utc.date() - last_ok_date).days >= every_days
```
Если не пора — записать `runs.status = skipped` **не нужно** (чтобы не засорять), просто выйти с кодом 0 и строкой в логе.

### 11.3. `.github/workflows/collect.yml`
```yaml
name: collect
on:
  schedule:
    - cron: "17 * * * *"
  workflow_dispatch:
    inputs:
      force:
        description: "Собрать сейчас, не проверяя расписание"
        type: boolean
        default: true
      source:
        description: "Только один источник (пусто = все)"
        type: string
        default: ""
concurrency:
  group: collect
  cancel-in-progress: false
jobs:
  collect:
    runs-on: ubuntu-latest
    timeout-minutes: 45
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen
      - run: >
          uv run job-radar collect --if-due
          ${{ inputs.force && '--force' || '' }}
          ${{ inputs.source && format('--source {0}', inputs.source) || '' }}
        env:
          DATABASE_URL: ${{ secrets.DATABASE_URL }}
          COLLECT_EVERY_DAYS: ${{ vars.COLLECT_EVERY_DAYS || '1' }}
          COLLECT_HOUR_UTC: ${{ vars.COLLECT_HOUR_UTC || '17' }}
          COLLECT_WEEKDAY: ${{ vars.COLLECT_WEEKDAY || '' }}
          JOB_RADAR_TRIGGER: ${{ github.event_name }}
```
- Сбор пишет краткую сводку в `$GITHUB_STEP_SUMMARY`: по каждому источнику — собрано, новых, закрытых, статус; сработавшие уведомления.
- Ошибка одного источника не роняет остальные; job падает (красный), только если упали все источники.
- Если для сайта нужен Playwright — ставить браузер только в этом случае (`uv run playwright install --with-deps chromium`), с кешем.

### 11.4. `keepalive.yml`
Раз в месяц включает `collect.yml` через `gh workflow enable` (permissions: `actions: write`), чтобы GitHub не отключил расписание после 60 дней без активности.

### 11.5. `ci.yml`
`ruff check`, `ruff format --check`, `pytest` на push и PR.

---

## 12. Экспорт HTML

Один автономный файл: встроены JS обеих библиотек, CSS и уже посчитанные данные выбранного инструмента/метрики/периода (+ данные для переключения между инструментами списка). Открывается двойным кликом без сервера и интернета. Вверху — дата, источники, фильтры. По умолчанию в `reports/` (в `.gitignore`).

---

## 13. Шаги выполнения

Каждый шаг: сделать → `ruff` + `pytest` → коммит `step N: …` → отчёт → **стоп**.

### Шаг 1. Каркас
1. `uv init`, зависимости из §2, структура из §3, `.gitignore` (`.env`, `data/`, `reports/`, `.venv/`, `.idea/`, `__pycache__/`), `.env.example`.
2. `config.py` на pydantic-settings: `DATABASE_URL` (по умолчанию `sqlite:///data/jobs.sqlite`), `COLLECT_*`, `JOB_RADAR_TRIGGER`.
3. Таблицы §4 в SQLAlchemy Core + первая миграция alembic; работает и на SQLite, и на Postgres.
4. `job-radar init` загружает `instruments.yaml`, `companies.yaml`.
5. `ci.yml`.
6. README: установка, `.env`, `init`.

**Готово, когда:** `uv run job-radar init` создаёт все таблицы и 21 инструмент на SQLite; то же на Neon (я дам `DATABASE_URL`) — покажи вывод `\dt` или список таблиц и `SELECT ticker, section FROM instruments`.

### Шаг 2. Поиск API justjoin.it
1. `job-radar discover justjoin`: Playwright открывает страницы выдачи (все локации, несколько категорий, 2–3 страницы пагинации) и страницу одной вакансии, перехватывает ответы с `content-type: application/json` (или JSON, встроенный в страницу).
2. Описать в `docs/sources/justjoin.md`: адрес(а) запросов, параметры (категория, страница/курсор, валюта, язык), структура ответа, какие поля есть (зарплаты по контрактам, брутто/нетто, навыки с уровнями, языки, уровень, режим работы, города, компания, дата публикации), лимиты пагинации, как получить ВСЕ вакансии.
3. Сохранить реальные ответы в `tests/fixtures/justjoin/` (список: 1 страница; деталь: 3 вакансии с разными контрактами, одна без зарплаты, одна с несколькими городами).

**Готово, когда:** покажешь мне найденный адрес запроса, пример полей одной вакансии и общее число вакансий, которое отдаёт сайт. Если JSON не найден — стоп и отчёт, HTML-парсинг без моего согласия не делать.

### Шаг 3. Сборщик justjoin.it + нормализация
1. `sources/justjoin.py`: обход всех страниц (пауза 1–2 с), при необходимости детали вакансий; на выходе `RawOffer` (pydantic) со всеми полями.
2. Все правила §5, `fx.py` (NBP), `dedupe_key`, загрузка в БД (upsert), `closing.py`, проверка suspicious.
3. Тесты на реальных fixtures: разбор, часы → месяц, валюта → PLN, `any`-контракт, несколько вилок, несколько городов → одна уникальная вакансия, вакансия за границей, закрытие после 2 пропусков, переоткрытие, suspicious.
4. `job-radar inspect` и `job-radar quality`.

**Готово, когда:** после `job-radar collect --force` покажешь:
- число собранных объявлений и уникальных вакансий (ожидаю тысячи);
- вывод `quality` (% с зарплатой, навыками, уровнем, городом, контрактом, языком, типом компании);
- вывод `inspect --sample 10` (название, компания, города, уровень, все вилки с контрактом/брутто-нетто/PLN мес/час, 5 навыков, языки);
- 3 ссылки на вакансии для ручной сверки.

### Шаг 4. Инструменты и метрики
1. `normalize/instruments.py`: правила §7, заполнение `offer_instruments`.
2. `metrics.py`: все метрики §6 за дату для всех инструментов и сегментов; `recompute`.
3. `events.py`: правила событий — изменение `active` за 7 дней ≥ 10%; компания добавила ≥ 10 объявлений за день; медиана B2B mid/senior изменилась ≥ 5% за 7 дней; навык вошёл в топ-10 инструмента или вышел из него; переоткрытие вакансии крупной компании.
4. `alerts.py`: проверка уведомлений.
5. Тесты метрик на маленькой тестовой базе с известным ответом (посчитать вручную).

**Готово, когда:** покажешь таблицу за сегодня: тикер × (`active`, `new`, `salary_b2b_month` медиана и n, `salary_disclosed_share`, `junior_share`) для PY, GO, RUST, FRONT, AI, ALL — и 5 строк топ-навыков PY.

### Шаг 5. Расписание
1. `schedule.py` + тесты.
2. `collect.yml`, `keepalive.yml`, сводка в `$GITHUB_STEP_SUMMARY`.
3. README: как задать Variables/Secrets, как запустить вручную.

**Готово, когда:** ручной запуск в GitHub Actions прошёл зелёным, в Neon появились данные, в сводке job видны цифры; запуск по расписанию в «не тот час» завершается за секунды без сбора.

### Шаг 6. API
Все эндпоинты §9 на реальных данных, pydantic-ответы, тесты (FastAPI TestClient).

**Готово, когда:** покажешь ответы `/api/watchlist?metric=active`, `/api/series?instrument=PY&metric=active&tf=1D`, `/api/series?instrument=PY&metric=salary_b2b_month&segment=senior&tf=1W`, `/api/instrument/PY/details`.

### Шаг 7. UI терминала
Всё из §8.1–8.5 и 8.8. Для разработки, пока данных мало, можно `DEMO_DATA=1` (генерирует 180 дней правдоподобных значений поверх реальной структуры) — с плашкой «Демо-данные».

**Готово, когда:** пришлёшь 4 скриншота (тёмная тема): PY · active · 1Д; PY · active · 1Н свечи с объёмом; PY · salary_b2b_month · senior · 1Н свеча-разброс; сравнение PY/GO/RUST. И один на реальных данных без DEMO.

### Шаг 8. Настройки, уведомления, экспорт
§8.6, §8.7, §12.

**Готово, когда:** созданный в UI инструмент «REACT+» переживает перезапуск сервера; уведомление срабатывает на тестовых данных; экспортированный HTML открывается без интернета.

### Шаг 9. nofluffjobs.com
Шаги 2–3 для nofluff (discover → docs → fixtures → адаптер → тесты), межсайтовая склейка дублей.

**Готово, когда:** `quality` и `inspect` по nofluff + сколько вакансий склеилось с justjoin.

### Шаг 10. theprotocol.it
То же самое.

### Шаг 11 (только по моей команде). it.pracuj.pl
Через Playwright; проверить, работает ли с серверов GitHub. Если блокируется — сообщить, не обходить защиту.

---

## 14. Критерии качества (проверяются на каждом шаге)

- `ruff check` и `pytest` зелёные.
- Нет выдуманных данных вне режима `DEMO_DATA=1`.
- Медианы при `n < 10` показаны серым с подписью.
- B2B/UoP, брутто/нетто нигде не смешаны.
- Каждый график подписан: метрика, сегмент, интервал, `n` в подсказке.
- Панель открывается < 2 с, переключение инструмента/метрики < 500 мс на данных за год.
- В README актуальные команды.
