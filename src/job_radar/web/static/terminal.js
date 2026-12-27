const params = new URLSearchParams(location.search);
const state = {
  ticker: params.get("i") || "ALL",
  metric: params.get("m") || "active",
  segment: params.get("s") || "all",
  period: Number(params.get("r") || 30),
  timeframe: (params.get("tf") || "1d").toLowerCase(),
  showApprox: params.get("approx") === "1",
  showSalary: params.get("sal") === "1",
  currency: (params.get("cur") || "PLN").toUpperCase(),
  charts: [],
  mainChart: null,
  volumeChart: null,
  candleSeries: null,
  watchItems: [],
  exchangeRates: { PLN: 1 },
  hasHistory: false,
  sortKey: "value",
  sortDirection: -1,
};

const palette = {
  blue: "#2962FF",
  green: "#089981",
  orange: "#FF9800",
  gray: "#9598A1",
  unknown: "#434651",
  junior: "#26C6DA",
  mid: "#2962FF",
  senior: "#AB47BC",
  lead: "#FF7043",
  product: "#089981",
  outsource: "#2962FF",
  agency: "#FF9800",
  body_leasing: "#AB47BC",
  remote: "#089981",
  hybrid: "#2962FF",
  office: "#FF9800",
  nice: "#AB47BC",
};
const languageNames = {
  english: "Английский",
  polish: "Польский",
  german: "Немецкий",
  czech: "Чешский",
  ukrainian: "Украинский",
  french: "Французский",
  spanish: "Испанский",
  portuguese: "Португальский",
  danish: "Датский",
  bulgarian: "Болгарский",
  hebrew: "Иврит",
  italian: "Итальянский",
  korean: "Корейский",
  romanian: "Румынский",
  turkish: "Турецкий",
  en: "Английский",
  pl: "Польский",
  de: "Немецкий",
  cs: "Чешский",
  uk: "Украинский",
  fr: "Французский",
  es: "Испанский",
  pt: "Португальский",
  ar: "Арабский",
  bg: "Болгарский",
  da: "Датский",
  he: "Иврит",
  hi: "Хинди",
  it: "Итальянский",
  ko: "Корейский",
  lt: "Литовский",
  nl: "Нидерландский",
  no: "Норвежский",
  ro: "Румынский",
  ru: "Русский",
  sk: "Словацкий",
  sl: "Словенский",
  sv: "Шведский",
  tl: "Тагальский",
  tr: "Турецкий",
};
const labelNames = {
  b2b: "B2B",
  uop: "Трудовой договор (UoP)",
  zlecenie: "Договор поручения",
  any: "Любой",
  unknown: "Не указано",
  product: "Продукт",
  outsource: "Аутсорс",
  agency: "Агентство",
  body_leasing: "Аренда специалистов",
  remote: "Удалённо",
  hybrid: "Гибрид",
  office: "Офис",
  junior: "Junior",
  mid: "Mid",
  senior: "Senior",
  lead: "Lead",
  net: "Нетто",
  gross: "Брутто",
  net_plus_vat: "Без VAT, до налогов",
};
const fmt = (value, digits = 0) =>
  value == null || !Number.isFinite(Number(value))
    ? "—"
    : Number(value).toLocaleString("ru-RU", { maximumFractionDigits: digits });
const percent = (value) => (value == null ? "—" : `${fmt(value, 1)}%`);
const esc = (value) =>
  String(value ?? "—").replace(
    /[&<>"']/g,
    (char) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[char],
  );
const metricLabels = {
  active: "Активные уникальные вакансии",
  ads: "Объявления",
  salary_b2b_month: "Медиана B2B · PLN / месяц",
  salary_b2b_hour: "Медиана B2B · PLN / час",
  salary_uop_month: "Медиана UoP (трудовой договор, брутто) · PLN / месяц",
  salary_disclosed_share: "Вакансии с зарплатой · %",
  junior_share: "Доля Junior · %",
  remote_share: "Доля удалённой работы · %",
  agency_share: "Доля через агентства · %",
  new_published_approx: "Новые по дате публикации · вакансий / день",
};
const contractColors = {
  b2b: palette.blue,
  uop: palette.green,
  b2b_or_uop: "#7E57C2",
  other: palette.orange,
  zlecenie: palette.orange,
  any: palette.gray,
  unknown: palette.unknown,
};
const contractShareLabels = {
  b2b: "Только B2B",
  uop: "Только трудовой (UoP)",
  b2b_or_uop: "B2B или UoP на выбор",
  other: "Другое (поручение и др.)",
  unknown: "Не указан",
};
const levelColors = {
  junior: palette.junior,
  mid: palette.mid,
  senior: palette.senior,
  lead: palette.lead,
};
const typeColors = {
  product: palette.product,
  outsource: palette.outsource,
  agency: palette.agency,
  body_leasing: palette.body_leasing,
  unknown: palette.unknown,
};
const modeColors = {
  remote: palette.remote,
  hybrid: palette.hybrid,
  office: palette.office,
};

function chartMetric() {
  return state.showSalary ? "salary_b2b_month" : state.metric;
}

const timeframePrevious = {
  "1h": "к прошлому часу",
  "4h": "к прошлым 4 ч",
  "1d": "к прошлому дню",
  "1w": "к прошлой неделе",
};

function salaryChangeText(change) {
  if (!change || change.current == null) return "нет данных о зарплатах";
  if (change.delta == null) return `нет прошлого периода для сравнения`;
  const arrow = change.delta > 0 ? "▲" : change.delta < 0 ? "▼" : "■";
  const sign = change.delta > 0 ? "+" : "";
  return `${arrow} ${sign}${fmt(change.delta)} PLN (${sign}${fmt(change.change_pct, 1)}%) ${timeframePrevious[state.timeframe] || ""}`;
}

function salaryChangeClass(change) {
  if (change?.delta == null) return "";
  return change.delta > 0 ? "positive" : change.delta < 0 ? "negative" : "";
}

function renderSalaryBadge(changes) {
  const change = changes?.[state.segment];
  const badge = document.querySelector("#salary-badge");
  const level =
    state.segment === "all"
      ? "все уровни"
      : levelNames[state.segment] || state.segment;
  badge.innerHTML =
    change?.current == null
      ? `Медиана B2B · ${esc(level)}: нет данных`
      : `Медиана B2B · ${esc(level)}: <strong>${fmt(change.current)} PLN</strong> <span class="${salaryChangeClass(change)}">${esc(salaryChangeText(change))}</span> <small>n=${fmt(change.n)}</small>`;
}

function updateUrl() {
  const query = new URLSearchParams({
    i: state.ticker,
    m: state.metric,
    s: state.segment,
    tf: state.timeframe,
    r: String(state.period),
    cur: state.currency,
    ...(state.showApprox ? { approx: "1" } : {}),
    ...(state.showSalary ? { sal: "1" } : {}),
  });
  history.replaceState(null, "", `/?${query}`);
}

function chartTheme() {
  const css = getComputedStyle(document.body);
  return {
    text: css.getPropertyValue("--text").trim(),
    muted: css.getPropertyValue("--muted").trim(),
    line: css.getPropertyValue("--line").trim(),
    panel: css.getPropertyValue("--panel").trim(),
  };
}

function makeChart(
  element,
  rows,
  {
    horizontal = true,
    color = palette.blue,
    colorsByKey = null,
    height = null,
    valueFormat = (value) => fmt(value, 1),
    showCounts = false,
    denominator = null,
    stacked = false,
  } = {},
) {
  const chart = echarts.init(element, null, { renderer: "canvas" });
  const theme = chartTheme();
  const data = rows.map((row) => {
    const key = row.kind || row.name;
    const value = Number(row.value ?? row.share ?? 0);
    const count =
      row.count ??
      (row.n != null ? Math.round((value * (denominator || 0)) / 100) : null);
    return {
      name:
        row.label ||
        row.skill ||
        row.language ||
        labelNames[row.name] ||
        row.name,
      value,
      count,
      itemStyle: { color: colorsByKey?.[key] || color },
      row,
    };
  });
  const series = [
    {
      type: "bar",
      data,
      barMaxWidth: horizontal ? 17 : 18,
      ...(stacked ? { stack: "total" } : {}),
      label:
        horizontal && !stacked
          ? {
              show: true,
              position: "right",
              color: theme.text,
              fontSize: 12,
              formatter: ({ data: item }) =>
                `${fmt(item.value, 1)}%${showCounts ? ` · ${fmt(item.count)}` : ""}`,
            }
          : {},
    },
  ];
  const option = {
    animation: false,
    grid: horizontal
      ? {
          left: 108,
          right: showCounts ? 100 : 48,
          top: 6,
          bottom: 24,
          containLabel: false,
        }
      : { left: 54, right: 24, top: 12, bottom: 48, containLabel: true },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: horizontal ? "shadow" : "shadow" },
      backgroundColor: theme.panel,
      borderColor: theme.line,
      textStyle: { color: theme.text, fontSize: 12 },
      formatter: (items) =>
        items
          .map(
            ({ data: item }) =>
              `${esc(item.name)}${item.row?.type_label ? ` · ${esc(item.row.type_label)}` : ""}${item.row?.kind ? ` · ${item.row.kind === "required" ? "обязательный" : "будет плюсом"}` : ""}<br>${fmt(item.value, 1)}%${showCounts ? ` · ${fmt(item.count)} вакансий` : ""}`,
          )
          .join("<br>"),
    },
    xAxis: horizontal
      ? {
          type: "value",
          name: "% вакансий",
          nameLocation: "middle",
          nameGap: 27,
          max: stacked ? 100 : null,
          axisLabel: {
            color: theme.muted,
            fontSize: 12,
            formatter: "{value}%",
          },
          splitLine: { lineStyle: { color: theme.line } },
        }
      : {
          type: "category",
          name: "Дата публикации",
          nameLocation: "middle",
          nameGap: 30,
          data: rows.map((row) => row.name),
          axisLabel: {
            color: theme.muted,
            fontSize: 12,
            rotate: 35,
            interval: Math.max(0, Math.floor(rows.length / 12) - 1),
          },
          axisLine: { lineStyle: { color: theme.line } },
        },
    yAxis: horizontal
      ? {
          type: "category",
          name: "Категория",
          nameLocation: "middle",
          nameGap: 88,
          data: data.map((item) => item.name),
          axisLabel: {
            color: theme.text,
            fontSize: 12,
            width: 98,
            overflow: "truncate",
          },
          axisLine: { show: false },
        }
      : {
          type: "value",
          name: "Вакансии / день",
          nameLocation: "middle",
          nameGap: 40,
          minInterval: 1,
          axisLabel: { color: theme.muted, fontSize: 12 },
          splitLine: { lineStyle: { color: theme.line } },
        },
    series,
  };
  if (height) option.grid.top = 10;
  chart.setOption(option);
  state.charts.push(chart);
  return chart;
}

function makeLanguageChart(element, sourceRows) {
  const rows = [...sourceRows].reverse();
  const chart = echarts.init(element, null, { renderer: "canvas" });
  const theme = chartTheme();
  const levelOrder = ["A1", "A2", "B1", "B2", "C1", "C2", "NATIVE", "UNKNOWN"];
  const levels = [
    ...new Set(rows.flatMap((row) => row.levels.map((item) => item.level))),
  ].sort((a, b) => {
    const aIndex = levelOrder.indexOf(a);
    const bIndex = levelOrder.indexOf(b);
    if (aIndex < 0 && bIndex < 0) return a.localeCompare(b);
    if (aIndex < 0) return 1;
    if (bIndex < 0) return -1;
    return aIndex - bIndex;
  });
  const colors = {
    A1: "#78909C",
    A2: "#26A69A",
    B1: "#26C6DA",
    B2: "#2962FF",
    C1: "#AB47BC",
    C2: "#FF7043",
    NATIVE: "#089981",
    UNKNOWN: "#9598A1",
  };
  chart.setOption({
    animation: false,
    grid: { left: 108, right: 92, top: 28, bottom: 56 },
    legend: {
      type: "scroll",
      bottom: 0,
      data: levels,
      textStyle: { color: theme.muted, fontSize: 12 },
    },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      backgroundColor: theme.panel,
      borderColor: theme.line,
      textStyle: { color: theme.text, fontSize: 12 },
      formatter: (items) => {
        const row = rows[items[0]?.dataIndex];
        if (!row) return "";
        const breakdown = items
          .filter((item) => item.value > 0)
          .map(
            (item) =>
              `${esc(item.seriesName)}: ${percent(item.value)} · ${fmt(item.data.count)}`,
          )
          .join("<br>");
        return `${esc(languageNames[row.language.toLowerCase()] || row.language)} · ${percent(row.share)} · ${fmt(row.count)} вакансий${breakdown ? `<br>${breakdown}` : ""}`;
      },
    },
    xAxis: {
      type: "value",
      name: "% вакансий",
      nameLocation: "middle",
      nameGap: 27,
      min: 0,
      max: 100,
      axisLabel: { color: theme.muted, fontSize: 12, formatter: "{value}%" },
      splitLine: { lineStyle: { color: theme.line } },
    },
    yAxis: {
      type: "category",
      name: "Язык",
      nameLocation: "middle",
      nameGap: 84,
      data: rows.map(
        (row) => languageNames[row.language.toLowerCase()] || row.language,
      ),
      axisLabel: {
        color: theme.text,
        fontSize: 12,
        width: 98,
        overflow: "truncate",
      },
      axisLine: { show: false },
    },
    series: levels.map((level) => ({
      name: level,
      type: "bar",
      stack: "language-share",
      barMaxWidth: 17,
      itemStyle: { color: colors[level] || palette.gray },
      data: rows.map((row) => {
        const item = row.levels.find((entry) => entry.level === level);
        return { value: item?.share || 0, count: item?.count || 0 };
      }),
      label: {
        show: true,
        position: "right",
        color: theme.text,
        fontSize: 12,
        formatter: ({ dataIndex }) => {
          const row = rows[dataIndex];
          const lastLevel = row.levels.at(-1)?.level;
          return lastLevel === level
            ? `${percent(row.share)} · ${fmt(row.count)}`
            : "";
        },
      },
    })),
  });
  state.charts.push(chart);
  return chart;
}

function clearCharts() {
  state.mainChart?.remove?.();
  state.volumeChart?.remove?.();
  state.mainChart = state.volumeChart = state.candleSeries = null;
  for (const chart of state.charts) chart.dispose();
  state.charts = [];
}

function setCandleSummary(candle, previous = null) {
  const values = {
    "candle-open": candle?.open,
    "candle-high": candle?.high,
    "candle-low": candle?.low,
    "candle-close": candle?.close,
  };
  for (const [id, value] of Object.entries(values)) {
    document.querySelector(`#${id}`).textContent = fmt(value, 1);
  }
  const delta = candle && previous ? candle.close - previous.close : null;
  const changePct =
    delta != null && previous.close ? (delta / previous.close) * 100 : null;
  const changeEl = document.querySelector("#candle-change");
  changeEl.textContent =
    delta == null ? "—" : `${delta > 0 ? "+" : ""}${fmt(delta, 1)}`;
  changeEl.className = delta > 0 ? "positive" : delta < 0 ? "negative" : "";
  const pctEl = document.querySelector("#candle-change-pct");
  pctEl.textContent = percent(changePct);
  pctEl.className = delta > 0 ? "positive" : delta < 0 ? "negative" : "";
}

const intradayTimeframes = new Set(["1h", "4h"]);
const visibleSlots = { "1h": 72, "4h": 60 };

function toChartTime(time) {
  return time - new Date(time * 1000).getTimezoneOffset() * 60;
}

function formatChartTime(chartTime) {
  const date = new Date(chartTime * 1000);
  const day = date.toLocaleDateString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: "UTC",
  });
  if (state.timeframe === "1w") return `неделя с ${day}`;
  if (!intradayTimeframes.has(state.timeframe)) return day;
  const time = date.toLocaleTimeString("ru-RU", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
  });
  return `${day} ${time}`;
}

function chartTimeOptions(theme) {
  return {
    localization: { locale: "ru-RU", timeFormatter: formatChartTime },
    timeScale: {
      borderColor: theme.line,
      timeVisible: intradayTimeframes.has(state.timeframe),
      secondsVisible: false,
      rightOffset: 2,
      minBarSpacing: 2,
    },
  };
}

function withTimeline(items, timeline, toPoint) {
  const byTime = new Map(items.map((item) => [item.time, item]));
  const slots = new Set([...(timeline || []), ...byTime.keys()]);
  return [...slots]
    .sort((a, b) => a - b)
    .map((time) => {
      const item = byTime.get(time);
      return item ? toPoint(item) : { time: toChartTime(time) };
    });
}

function showRecentSlots(chart, slotCount) {
  const visible = visibleSlots[state.timeframe];
  if (!visible || slotCount <= visible) {
    chart.timeScale().fitContent();
    return;
  }
  chart.timeScale().setVisibleLogicalRange({
    from: slotCount - visible,
    to: slotCount + 1,
  });
}

function makeVolume(candles, timeline) {
  const host = document.querySelector("#volume-chart");
  host.replaceChildren();
  const theme = chartTheme();
  state.volumeChart = LightweightCharts.createChart(host, {
    width: host.clientWidth,
    height: 160,
    layout: {
      background: { color: theme.panel },
      textColor: theme.muted,
      fontSize: 12,
    },
    grid: {
      vertLines: { color: theme.line },
      horzLines: { color: theme.line },
    },
    rightPriceScale: {
      borderColor: theme.line,
      scaleMargins: { top: 0.1, bottom: 0.05 },
    },
    ...chartTimeOptions(theme),
    handleScale: { mouseWheel: true, pinch: true },
  });
  const newSeries = state.volumeChart.addHistogramSeries({
    color: palette.green,
    priceFormat: { type: "volume" },
    priceScaleId: "",
  });
  const closedSeries = state.volumeChart.addHistogramSeries({
    color: "#F23645",
    priceFormat: { type: "volume" },
    priceScaleId: "",
  });
  newSeries.setData(
    withTimeline(candles, timeline, (item) => ({
      time: toChartTime(item.time),
      value: item.new || 0,
    })),
  );
  const closedData = withTimeline(candles, timeline, (item) => ({
    time: toChartTime(item.time),
    value: -(item.closed || 0),
  }));
  closedSeries.setData(closedData);
  const byTime = new Map(candles.map((item) => [toChartTime(item.time), item]));
  state.volumeChart.subscribeCrosshairMove((event) => {
    const item = byTime.get(event.time);
    if (item) {
      const total = (item.new || 0) + (item.closed || 0);
      document.querySelector("#volume-summary").textContent =
        `Новые ${fmt(item.new)} (${percent(total ? (item.new / total) * 100 : 0)}) · Закрытые ${fmt(item.closed)} (${percent(total ? (item.closed / total) * 100 : 0)})`;
    }
  });
  showRecentSlots(state.volumeChart, closedData.length);
  state.mainChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
    if (range) state.volumeChart.timeScale().setVisibleLogicalRange(range);
  });
  state.volumeChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
    if (range) state.mainChart.timeScale().setVisibleLogicalRange(range);
  });
}

function makeCandles(payload) {
  const host = document.querySelector("#main-chart");
  host.replaceChildren();
  const data = payload.candles;
  const banner = document.querySelector("#history-note");
  banner.hidden = data.length === 0 || data.length >= 3;
  if (data.length && payload.first_observation) {
    const firstPoint = new Date(
      payload.first_observation * 1000,
    ).toLocaleString("ru-RU", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
    const label =
      document.querySelector(`[data-timeframe="${state.timeframe}"]`)
        ?.textContent || state.timeframe;
    banner.textContent = `Первый замер — ${firstPoint}, всего замеров: ${fmt(payload.observations)}. В таймфрейме «${label}» свечей пока: ${fmt(data.length)}. Для динамики выберите таймфрейм поменьше.`;
  }
  if (!data.length) {
    host.innerHTML =
      '<div class="empty-state">Ожидается первый часовой сбор. История появится после команды <code>job-radar collect --quick</code>.</div>';
    document.querySelector("#volume-chart").replaceChildren();
    document.querySelector("#volume-summary").textContent =
      "Новые — · Закрытые —";
    document.querySelector("#headline").textContent = "—";
    setCandleSummary(null);
    return;
  }
  const theme = chartTheme();
  state.mainChart = LightweightCharts.createChart(host, {
    width: host.clientWidth,
    height: Math.max(430, Math.round(innerHeight * 0.55)),
    layout: {
      background: { color: theme.panel },
      textColor: theme.muted,
      fontSize: 12,
    },
    grid: {
      vertLines: { color: theme.line },
      horzLines: { color: theme.line },
    },
    rightPriceScale: {
      borderColor: theme.line,
      scaleMargins: { top: 0.08, bottom: 0.08 },
    },
    ...chartTimeOptions(theme),
    crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
    handleScroll: { mouseWheel: true, pressedMouseMove: true },
    handleScale: { mouseWheel: true, pinch: true, axisPressedMouseMove: true },
  });
  state.candleSeries = state.mainChart.addCandlestickSeries({
    upColor: palette.green,
    downColor: "#F23645",
    borderUpColor: palette.green,
    borderDownColor: "#F23645",
    wickUpColor: palette.green,
    wickDownColor: "#F23645",
    priceLineVisible: true,
  });
  const candleData = withTimeline(
    data,
    payload.timeline,
    ({ time, open, high, low, close }) => ({
      time: toChartTime(time),
      open,
      high,
      low,
      close,
    }),
  );
  state.candleSeries.setData(candleData);
  document.querySelector("#headline").textContent = fmt(data.at(-1).close, 1);
  const approximate = payload.approx_history || [];
  if (state.showApprox && approximate.length) {
    const line = state.mainChart.addLineSeries({
      color: palette.gray,
      lineWidth: 2,
      lineStyle: LightweightCharts.LineStyle.Dashed,
      title: "Новые по дате публикации · приблизительно",
      priceLineVisible: false,
    });
    line.setData(
      approximate.map((row) => ({
        time: toChartTime(row.time),
        value: row.value,
      })),
    );
  }
  showRecentSlots(state.mainChart, candleData.length);
  setCandleSummary(data.at(-1), data.at(-2));
  state.mainChart.subscribeCrosshairMove((event) => {
    const candle = event.seriesData.get(state.candleSeries);
    if (candle) {
      const currentIndex = data.findIndex(
        (item) => toChartTime(item.time) === event.time,
      );
      setCandleSummary(
        candle,
        currentIndex > 0 ? data[currentIndex - 1] : null,
      );
    }
  });
  makeVolume(data, payload.timeline);
}

function rangeValue(id) {
  const raw = document.querySelector(id).value.trim();
  return raw === "" ? null : Number(raw);
}

function isWithinRange(value, min, max) {
  if ((min !== null || max !== null) && value == null) return false;
  return (min === null || value >= min) && (max === null || value <= max);
}

const watchMetricColumns = {
  active: ["Вакансий", ""],
  ads: ["Объявлений", ""],
  salary_b2b_month: ["Медиана B2B, PLN/мес", "PLN"],
  salary_b2b_hour: ["Медиана B2B, PLN/ч", "PLN/ч"],
  salary_uop_month: ["Медиана UoP, PLN/мес", "PLN"],
  salary_disclosed_share: ["С зарплатой, %", "%"],
  junior_share: ["Junior, %", "%"],
  remote_share: ["Удалёнка, %", "%"],
  agency_share: ["Агентства, %", "%"],
  new_published_approx: ["Новых в день", ""],
};

function watchValueTitle() {
  return watchMetricColumns[chartMetric()]?.[0] || metricLabels[chartMetric()];
}

function watchUnit() {
  return watchMetricColumns[chartMetric()]?.[1] || "";
}

function watchNumber(value, signed = false) {
  if (value == null) return "—";
  const unit = watchUnit();
  const text = unit === "%" ? `${fmt(value, 1)}` : fmt(value);
  const sign = signed && value > 0 ? "+" : "";
  if (!unit) return `${sign}${text}`;
  return `${sign}${text}${unit === "%" ? "" : "\u00a0"}${unit === "%" ? (signed ? " п.п." : "%") : unit}`;
}

function watchColumnHint(key) {
  const tf = timeframePrevious[state.timeframe] || "к прошлой свече";
  return {
    name: "Тикер и название инструмента. Нажмите, чтобы отсортировать по имени.",
    value: `${metricLabels[chartMetric()]} — последнее значение (закрытие последней свечи)`,
    delta: `Изменение значения ${tf}: последняя свеча минус предыдущая`,
    changePct: `То же изменение в процентах ${tf}`,
    share:
      "Доля от всех активных вакансий рынка. Вакансия может входить в несколько групп, поэтому сумма долей больше 100%.",
    salary: `Медиана зарплаты B2B для уровня Mid, в месяц, без VAT, в выбранной валюте (${state.currency})`,
  }[key];
}

function renderWatchColumns() {
  const columns = state.hasHistory
    ? [
        ["name", "Инструмент"],
        ["value", watchValueTitle()],
        ["delta", "Изм."],
        ["changePct", "Изм., %"],
      ]
    : [
        ["name", "Инструмент"],
        ["value", watchValueTitle()],
        ["share", "Доля рынка, %"],
        ["salary", `B2B Mid, ${state.currency}/мес`],
      ];
  if (!columns.some(([key]) => key === state.sortKey)) {
    state.sortKey = "value";
    state.sortDirection = -1;
  }
  const container = document.querySelector("#watch-columns");
  container.replaceChildren(
    ...columns.map(([key, title]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `sort-button${key === state.sortKey ? " active" : ""}`;
      button.dataset.sort = key;
      button.title = watchColumnHint(key);
      button.textContent = `${title}${key === state.sortKey ? (state.sortDirection > 0 ? " ↑" : " ↓") : ""}`;
      button.addEventListener("click", () => {
        if (state.sortKey === key) state.sortDirection *= -1;
        else {
          state.sortKey = key;
          state.sortDirection = key === "name" ? 1 : -1;
        }
        renderWatchColumns();
        applyWatchFilters();
      });
      const wrapper = document.createElement("span");
      wrapper.append(button);
      return wrapper;
    }),
  );
}

function applyWatchFilters() {
  const query = document
    .querySelector("#filter-name")
    .value.trim()
    .toLocaleLowerCase();
  const valueMin = rangeValue("#filter-value-min");
  const valueMax = rangeValue("#filter-value-max");
  const shareMin = rangeValue("#filter-share-min");
  const shareMax = rangeValue("#filter-share-max");
  const salaryMin = rangeValue("#filter-salary-min");
  const salaryMax = rangeValue("#filter-salary-max");
  const rate = state.exchangeRates[state.currency];
  const filtered = [];
  for (const item of state.watchItems) {
    const name = `${item.ticker} ${item.name}`.toLocaleLowerCase();
    const salary = rate ? item.b2bPln / rate : null;
    if (query && !name.includes(query)) continue;
    if (!isWithinRange(item.value, valueMin, valueMax)) continue;
    if (!isWithinRange(item.share, shareMin, shareMax)) continue;
    if (!isWithinRange(salary, salaryMin, salaryMax)) continue;
    filtered.push({ ...item, salary });
  }
  filtered.sort((a, b) => {
    const left =
      state.sortKey === "name" ? a.name.toLocaleLowerCase() : a[state.sortKey];
    const right =
      state.sortKey === "name" ? b.name.toLocaleLowerCase() : b[state.sortKey];
    if (left == null && right != null) return 1;
    if (right == null && left != null) return -1;
    if (left == null && right == null) return a.ticker.localeCompare(b.ticker);
    const order =
      typeof left === "string" ? left.localeCompare(right) : left - right;
    return order * state.sortDirection || a.ticker.localeCompare(b.ticker);
  });
  const groups = new Map(
    [...new Set(state.watchItems.map((item) => item.section))].map(
      (section) => [section, []],
    ),
  );
  for (const item of filtered) {
    if (!groups.has(item.section)) groups.set(item.section, []);
    groups.get(item.section).push(item);
  }

  const table = document.querySelector("#watchlist");
  table.replaceChildren();
  for (const [section, items] of groups) {
    if (!items.length) continue;
    const details = document.createElement("details");
    details.className = "watch-section";
    details.open = true;
    const summary = document.createElement("summary");
    summary.textContent = section.toUpperCase();
    details.append(summary);
    for (const item of items) {
      const row = document.createElement("div");
      row.className = `watch-row${item.ticker === state.ticker ? " selected" : ""}`;
      row.tabIndex = 0;
      const sparkValues = item.points.map((point) => point.value);
      const min = Math.min(...sparkValues, 0);
      const max = Math.max(...sparkValues, 1);
      const sparkline =
        item.points.length >= 2
          ? `<svg class="watch-sparkline" viewBox="0 0 100 20" aria-label="Последние ${item.points.length} свечей"><polyline fill="none" stroke="${item.delta > 0 ? palette.green : item.delta < 0 ? "#F23645" : palette.gray}" stroke-width="1.8" points="${sparkValues.map((value, index) => `${(index * 100) / (sparkValues.length - 1)},${18 - ((value - min) / (max - min || 1)) * 16}`).join(" ")}"/></svg>`
          : `<i style="width:${Math.min(100, item.share || 0)}%"></i>`;
      row.innerHTML = `<span class="watch-name"><strong>${esc(item.ticker)}</strong><small>${esc(item.name)}</small>${sparkline}</span>
        <span class="watch-value">${esc(watchNumber(item.value))}</span>
        <span class="watch-extra">${state.hasHistory ? esc(watchNumber(item.delta, true)) : percent(item.share)}</span>
        <span class="watch-extra">${state.hasHistory ? (item.changePct == null ? "—" : `${item.changePct > 0 ? "+" : ""}${percent(item.changePct)}`) : item.salary == null ? "—" : `${fmt(item.salary)}\u00a0${esc(state.currency)}`}</span>`;
      row.addEventListener("click", () => selectTicker(item.ticker));
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter") selectTicker(item.ticker);
      });
      details.append(row);
    }
    table.append(details);
  }
  if (!filtered.length) {
    table.innerHTML =
      '<div class="empty-state watch-empty">Нет инструментов, подходящих под фильтры.</div>';
  }
}

function renderWatchlist(payload, metricsByTicker, candlePayload) {
  const selector = document.querySelector("#ticker");
  selector.replaceChildren(
    ...payload.instruments.map((instrument) => {
      const option = document.createElement("option");
      option.value = instrument.ticker;
      option.textContent = `${instrument.ticker} · ${instrument.name}`;
      return option;
    }),
  );
  selector.value = state.ticker;
  state.exchangeRates = candlePayload.exchange_rates || { PLN: 1 };
  const currencies = Object.keys(state.exchangeRates).sort();
  if (!currencies.includes(state.currency)) state.currency = "PLN";
  updateUrl();
  const currencySelector = document.querySelector("#salary-currency");
  currencySelector.replaceChildren(
    ...currencies.map((currency) => {
      const option = document.createElement("option");
      option.value = currency;
      option.textContent = currency;
      return option;
    }),
  );
  currencySelector.value = state.currency;
  const hasHistory = Object.values(candlePayload.sparklines).some(
    (points) => points.length >= 2,
  );
  state.hasHistory = hasHistory;
  renderWatchColumns();
  state.watchItems = payload.instruments.map((item) => {
    const activeCount = state.activeCounts?.[item.ticker];
    const current =
      candlePayload.latest_by_ticker?.[item.ticker]?.[chartMetric()]?.[
        state.segment
      ];
    const dailySalary = metricsByTicker.salary_b2b_month?.instruments?.find(
      (metric) => metric.ticker === item.ticker,
    )?.value;
    const points = candlePayload.sparklines[item.ticker] || [];
    const last = points.at(-1)?.value;
    const previous = points.at(-2)?.value;
    const delta = points.length >= 2 ? last - previous : null;
    return {
      ...item,
      value: current?.value ?? item.value,
      share:
        state.marketTotal && activeCount != null
          ? (activeCount / state.marketTotal) * 100
          : null,
      b2bPln:
        candlePayload.latest_by_ticker?.[item.ticker]?.salary_b2b_month?.mid
          ?.value ??
        dailySalary ??
        null,
      points,
      delta,
      changePct: delta != null && previous ? (delta / previous) * 100 : null,
    };
  });
  applyWatchFilters();
}

function renderKpis(
  detail,
  metricPayloads,
  selected,
  latestMetrics,
  salaryChanges,
) {
  const current = (metric, segment = "all") =>
    latestMetrics?.[metric]?.[segment];
  const find = (metric, ticker = state.ticker) =>
    metricPayloads[metric]?.instruments?.find((item) => item.ticker === ticker);
  const kpis = [
    [
      "Активные уникальные",
      current("active")?.value ?? detail.metrics.active?.value,
      `n=${fmt(current("active")?.n ?? detail.metrics.active?.n)}`,
    ],
    [
      "Объявления",
      current("ads")?.value ?? detail.metrics.ads?.value,
      `n=${fmt(current("ads")?.n ?? detail.metrics.ads?.n)}`,
    ],
    [
      "Новые за 7 дней",
      detail.metrics.new_7d?.value,
      newOffersNote(detail.metrics.new_7d),
    ],
    [
      "С зарплатой",
      current("salary_disclosed_share")?.value ??
        detail.metrics.salary_disclosed_share?.value,
      `из ${fmt(current("active")?.value ?? detail.total)} вакансий`,
      true,
    ],
    [
      "Медиана B2B mid",
      current("salary_b2b_month", "mid")?.value ??
        metricPayloads.salary_b2b_month?.instruments?.find(
          (item) => item.ticker === state.ticker && item.n != null,
        )?.value,
      `PLN / мес. · n=${fmt(current("salary_b2b_month", "mid")?.n)}`,
      false,
      salaryChanges?.mid,
    ],
    [
      "Медиана B2B senior",
      current("salary_b2b_month", "senior")?.value ??
        detail.salary_medians.senior.b2b_month.median,
      `PLN / мес. · n=${fmt(current("salary_b2b_month", "senior")?.n ?? detail.salary_medians.senior.b2b_month.n)}`,
      false,
      salaryChanges?.senior,
    ],
    [
      "Доля junior",
      current("junior_share")?.value ?? find("junior_share")?.value,
      `из ${fmt(current("active")?.value ?? detail.total)} вакансий`,
      true,
    ],
    [
      "Удалёнка",
      current("remote_share")?.value ?? find("remote_share")?.value,
      `из ${fmt(current("active")?.value ?? detail.total)} вакансий`,
      true,
    ],
  ];
  document.querySelector("#quick-stats").innerHTML = kpis
    .map(
      ([label, value, note, isPct, change]) =>
        `<article class="kpi"><span class="kpi-label" title="${esc(label)}">${esc(label)}</span><strong class="kpi-value">${isPct ? percent(value) : fmt(value)}</strong><p class="kpi-foot"><small>${esc(note)}</small>${change ? `<small class="kpi-change ${salaryChangeClass(change)}">${esc(salaryChangeText(change))}</small>` : ""}</p></article>`,
    )
    .join("");
  const marketShare =
    state.marketTotal && state.activeCounts?.[state.ticker] != null
      ? (state.activeCounts[state.ticker] / state.marketTotal) * 100
      : null;
  document.querySelector("#market-share-note").textContent =
    `Доля рынка ALL: ${percent(marketShare)} · ${fmt(state.activeCounts?.[state.ticker])} из ${fmt(state.marketTotal)} активных вакансий`;
}

function vacancyCount(n) {
  if (!n) return "нет вакансий с зарплатой";
  const word = n % 10 === 1 && n % 100 !== 11 ? "вакансии" : "вакансиям";
  return `по ${fmt(n)} ${word}`;
}

function renderSalary(matrix) {
  const columns = [
    [
      "b2b_month",
      "B2B в месяц",
      "без VAT, до налогов и ZUS",
      "PLN",
      contractColors.b2b,
      "month",
    ],
    [
      "b2b_hour",
      "B2B в час",
      "без VAT, до налогов и ZUS",
      "PLN/ч",
      contractColors.b2b,
      "hour",
    ],
    [
      "uop_month",
      "Трудовой договор в месяц",
      "UoP, брутто",
      "PLN",
      contractColors.uop,
      "month",
    ],
  ];
  const order = ["junior", "mid", "senior", "lead"];
  const maxByScale = {};
  for (const [key, , , , , scale] of columns) {
    const values = order.map((level) => matrix[level][key]?.median || 0);
    maxByScale[scale] = Math.max(maxByScale[scale] || 1, ...values);
  }
  const head = `<tr><th>Уровень</th>${columns
    .map(([, title, note]) => `<th>${title}<small>${note}</small></th>`)
    .join("")}</tr>`;
  const body = order
    .map((level) => {
      const cells = columns
        .map(([key, , , unit, color, scale]) => {
          const item = matrix[level][key] || { median: null, n: 0 };
          if (item.median == null) {
            return `<td class="salary-cell empty"><span class="salary-amount">—</span><span class="salary-count">${vacancyCount(0)}</span></td>`;
          }
          const low = item.n < 10;
          const ratio = Math.min(100, (item.median / maxByScale[scale]) * 100);
          return `<td class="salary-cell${low ? " low-sample" : ""}" title="${low ? "Мало данных: меньше 10 вакансий, значение неустойчиво" : `Половина вакансий платит больше ${fmt(item.median)} ${unit}, половина — меньше`}">
            <span class="salary-amount">${fmt(item.median)} <small>${unit}</small></span>
            <span class="median-track"><i style="left:${ratio}%;background:${color}"></i></span>
            <span class="salary-count">${low ? "мало данных · " : ""}${vacancyCount(item.n)}</span>
          </td>`;
        })
        .join("");
      return `<tr><th scope="row"><span class="salary-level-name" style="--level-color:${levelColors[level]}">${levelNames[level]}</span></th>${cells}</tr>`;
    })
    .join("");
  document.querySelector("#salary-bands").innerHTML =
    `<table class="salary-grid"><thead>${head}</thead><tbody>${body}</tbody></table>`;
}
const levelNames = {
  junior: "Junior",
  mid: "Mid",
  senior: "Senior",
  lead: "Lead",
};

const baseLabelNames = labelNames;

function renderShares(shares) {
  const groups = [
    ["Тип договора", shares.contracts, contractColors, contractShareLabels],
    ["Тип компании", shares.company_types, typeColors],
    ["Режим работы", shares.work_modes, modeColors],
    ["Уровни", shares.levels, levelColors],
  ];
  document.querySelector("#shares-chart").innerHTML =
    groups
      .map(([title, rows, colors, groupLabels = {}]) => {
        const labelNames = { ...baseLabelNames, ...groupLabels };
        const sorted = rows.filter((row) => row.share > 0);
        const bars = sorted
          .map((row) => {
            const color = colors[row.name] || palette.unknown;
            return `<span class="share-segment" style="width:${row.share}%;background:${color}" title="${esc(labelNames[row.name] || row.name)}: ${percent(row.share)}">${row.share >= 20 ? `${esc(labelNames[row.name] || row.name)} ${fmt(row.share)}%` : ""}</span>`;
          })
          .join("");
        const legend = sorted
          .map(
            (row) =>
              `<span><i style="background:${colors[row.name] || palette.unknown}"></i>${esc(labelNames[row.name] || row.name)} ${percent(row.share)}</span>`,
          )
          .join("");
        return `<div class="share-group"><h3>${title}</h3><div class="share-track" role="img" aria-label="${esc(title)}: ${sorted.map((r) => `${labelNames[r.name] || r.name} ${fmt(r.share)}%`).join(", ")}">${bars}</div><div class="share-legend">${legend}</div></div>`;
      })
      .join("") +
    '<p class="range-unavailable">Каждая уникальная вакансия входит ровно в одну группу, поэтому каждая полоса в сумме даёт 100%.</p>';
}

function renderCompanies(items) {
  const rows = items
    .map(
      (item) => `<tr>
    <td title="${esc(item.name)}">${esc(item.name)}</td>
    <td class="numeric">${fmt(item.count)}</td>
    <td><span class="salary-share"><i style="width:${Math.min(100, item.salary_share || 0)}%"></i></span><b>${percent(item.salary_share)}</b></td></tr>`,
    )
    .join("");
  document.querySelector("#companies-table").innerHTML =
    `<table class="companies-table"><thead><tr><th>Компания</th><th class="numeric">Вакансий</th><th>С зарплатой</th></tr></thead><tbody>${rows || '<tr><td colspan="3">Нет данных</td></tr>'}</tbody></table>`;
}

function renderSources(run) {
  const when = run?.started_at
    ? new Date(run.started_at).toLocaleString("ru-RU")
    : "сбора ещё не было";
  const count = run?.offers_count ? `${fmt(run.offers_count)} вакансий` : "—";
  document.querySelector("#data-sources").innerHTML =
    `<li><a href="https://justjoin.it/" target="_blank" rel="noopener">justjoin.it</a><small>последний сбор: ${esc(when)} · ${esc(count)}</small></li>`;
}

function renderSkillList(selector, items, emptyText) {
  const host = document.querySelector(selector);
  if (!items?.length) {
    host.innerHTML = `<p class="chart-empty">${esc(emptyText)}</p>`;
    return;
  }
  const max = Math.max(1, ...items.map((item) => item.count));
  host.innerHTML = items
    .map(
      (
        item,
        index,
      ) => `<div class="skill-row" title="${esc(item.skill)} · ${esc(item.type_label)} · обязательный в ${fmt(item.required)}, будет плюсом в ${fmt(item.nice)}">
        <span class="skill-name"><b>${index + 1}. ${esc(item.skill)}</b><small>${esc(item.type_label)}</small></span>
        <span class="skill-bar"><i class="required" style="width:${(item.required / max) * 100}%"></i><i class="nice" style="width:${(item.nice / max) * 100}%"></i></span>
        <span class="skill-value">${percent(item.share)}<small>${fmt(item.count)} вак.</small></span>
      </div>`,
    )
    .join("");
}

function newOffersNote(item) {
  if (item?.value != null)
    return "впервые появились в наших сборах и ещё открыты";
  if (!item?.ready_on) return "нет истории сборов";
  const since = new Date(item.history_start).toLocaleDateString("ru-RU");
  const ready = new Date(item.ready_on).toLocaleDateString("ru-RU");
  return `копим историю с ${since}, данные будут ${ready}`;
}

function renderTechSkillStats(stats) {
  const host = document.querySelector("#tech-skill-stats");
  host.innerHTML = stats?.offers
    ? `<p>Обычно вакансия требует <strong>${fmt(stats.median, 1)}</strong> обязательных технических навыков (медиана).</p>`
    : "";
}

function renderAiDirections(payload) {
  const section = document.querySelector("#ai-directions-section");
  section.hidden = state.ticker !== "AI";
  if (section.hidden) return;
  const host = document.querySelector("#ai-directions-chart");
  const note = document.querySelector("#ai-directions-note");
  const directions = payload?.directions || [];
  const timestamps = [
    ...new Set(
      directions.flatMap((item) => item.points.map((point) => point.ts)),
    ),
  ].sort((a, b) => a - b);
  if (!timestamps.length) {
    note.hidden = true;
    host.innerHTML =
      '<p class="chart-empty">История по направлениям AI появится после следующих сборов. Прошлые значения не восстанавливаются.</p>';
    return;
  }
  note.hidden = timestamps.length > 1;
  note.textContent =
    "Пока записан один срез; линия динамики появится после следующих часовых сборов.";
  const colors = [
    "#2962FF",
    "#AB47BC",
    "#089981",
    "#FF9800",
    "#26C6DA",
    "#FF7043",
  ];
  const theme = chartTheme();
  const chart = echarts.init(host, null, { renderer: "canvas" });
  chart.setOption({
    animation: false,
    color: colors,
    grid: { left: 70, right: 24, top: 24, bottom: 76 },
    legend: {
      type: "scroll",
      bottom: 8,
      textStyle: { color: theme.muted, fontSize: 12 },
    },
    tooltip: {
      trigger: "axis",
      backgroundColor: theme.panel,
      borderColor: theme.line,
      textStyle: { color: theme.text, fontSize: 12 },
      formatter: (items) => {
        const rows = items.filter((item) => item.value != null);
        if (!rows.length) return "";
        return [
          esc(new Date(Number(rows[0].axisValue)).toLocaleString("ru-RU")),
          ...rows.map(
            (item) =>
              `${esc(item.seriesName)}: ${fmt(item.value[1])} вакансий · n=${fmt(item.data.n)}`,
          ),
        ].join("<br>");
      },
    },
    xAxis: {
      type: "time",
      name: "Дата / время сбора",
      nameLocation: "middle",
      nameGap: 38,
      axisLabel: {
        color: theme.muted,
        fontSize: 11,
        hideOverlap: true,
        formatter: (value) =>
          new Date(value).toLocaleDateString("ru-RU", {
            day: "2-digit",
            month: "2-digit",
          }),
      },
      axisLine: { lineStyle: { color: theme.line } },
    },
    yAxis: {
      type: "value",
      name: "Активные уникальные вакансии",
      nameTextStyle: { color: theme.muted, fontSize: 11 },
      axisLabel: { color: theme.muted, fontSize: 11 },
      splitLine: { lineStyle: { color: theme.line } },
    },
    series: directions.map((direction) => {
      const byTimestamp = new Map(
        direction.points.map((point) => [point.ts, point]),
      );
      return {
        name: direction.name,
        type: "line",
        connectNulls: false,
        showSymbol: timestamps.length < 2,
        symbolSize: 5,
        lineStyle: { width: 2 },
        data: timestamps.map((timestamp) => {
          const point = byTimestamp.get(timestamp);
          return point
            ? { value: [timestamp * 1000, point.value], n: point.n }
            : null;
        }),
      };
    }),
  });
  state.charts.push(chart);
}

function renderDetail(detail, latestMetrics) {
  document.querySelector("#card-heading").textContent =
    `${detail.ticker} · ${detail.name}`;
  const active = latestMetrics?.active?.all?.value ?? detail.total;
  document.querySelector("#card-total").textContent = fmt(active);
  const salaryMatrix = structuredClone(detail.salary_medians);
  for (const level of ["junior", "mid", "senior", "lead"]) {
    const current = latestMetrics?.salary_b2b_month?.[level];
    if (current)
      salaryMatrix[level].b2b_month = { median: current.value, n: current.n };
  }
  renderSalary(salaryMatrix);
  renderSkillList(
    "#skills-list",
    detail.technical_skills,
    "Нет технических навыков в данных инструмента.",
  );
  renderTechSkillStats(detail.tech_skill_stats);
  renderSkillList(
    "#soft-skills-list",
    detail.soft_skills,
    "В вакансиях этого инструмента нет навыков управления и гибких навыков.",
  );
  document.querySelector("#languages-ticker").textContent = detail.ticker;
  const languageHost = document.querySelector("#languages-chart");
  if (detail.languages.length) {
    languageHost.style.height = `${Math.max(210, detail.languages.length * 30 + 58)}px`;
    makeLanguageChart(languageHost, detail.languages);
  } else {
    languageHost.style.height = "auto";
    languageHost.innerHTML = '<p class="chart-empty">Нет данных о языках.</p>';
  }
  renderShares(detail.shares);
  renderCompanies(detail.top_companies);
}

async function load() {
  clearCharts();
  updateUrl();
  const allParams = new URLSearchParams({
    metric: chartMetric(),
    segment: state.segment,
    period: String(state.period),
  });
  const candlesParams = new URLSearchParams({
    ticker: state.ticker,
    metric: chartMetric(),
    segment: state.segment,
    timeframe: state.timeframe,
    period: String(state.period),
  });
  const metrics = [
    "active",
    "ads",
    "salary_b2b_month",
    "salary_disclosed_share",
    "junior_share",
    "remote_share",
  ];
  const [selectedResponse, detailResponse, candlesResponse, ...responses] =
    await Promise.all([
      fetch(`/api/terminal?${allParams}`),
      fetch(`/api/instrument/${encodeURIComponent(state.ticker)}`),
      fetch(`/api/candles?${candlesParams}`),
      ...metrics.map((metric) =>
        fetch(
          `/api/terminal?${new URLSearchParams({ metric, segment: metric === "salary_b2b_month" ? "mid" : "all", period: "60" })}`,
        ),
      ),
      state.ticker === "AI"
        ? fetch(`/api/ai/directions?period=${state.period}`)
        : Promise.resolve(null),
    ]);
  const directionsResponse = responses.at(-1);
  const metricResponses = responses.slice(0, -1);
  for (const response of [
    selectedResponse,
    detailResponse,
    candlesResponse,
    ...metricResponses,
    directionsResponse,
  ].filter(Boolean)) {
    if (!response.ok)
      throw new Error(`Terminal data request failed: ${response.status}`);
  }
  const [payload, detail, candlePayload, ...responsePayloads] =
    await Promise.all([
      selectedResponse.json(),
      detailResponse.json(),
      candlesResponse.json(),
      ...metricResponses.map((response) => response.json()),
      directionsResponse ? directionsResponse.json() : Promise.resolve(null),
    ]);
  const directionsPayload = responsePayloads.at(-1);
  const metricPayloads = responsePayloads.slice(0, -1);
  const metricsByTicker = Object.fromEntries(
    metrics.map((metric, index) => [metric, metricPayloads[index]]),
  );
  const latestByTicker = candlePayload.latest_by_ticker || {};
  const selected = payload.instruments.find(
    (item) => item.ticker === state.ticker,
  );
  const dailyActive = Object.fromEntries(
    metricsByTicker.active.instruments.map((item) => [item.ticker, item.value]),
  );
  state.activeCounts = Object.fromEntries(
    payload.instruments.map((item) => [
      item.ticker,
      latestByTicker[item.ticker]?.active?.all?.value ??
        dailyActive[item.ticker],
    ]),
  );
  state.marketTotal =
    state.activeCounts.ALL || state.activeCounts[state.ticker] || null;
  const selectedMetric =
    latestByTicker[state.ticker]?.[chartMetric()]?.[state.segment];
  const selectedCurrent = selectedMetric
    ? { ...selected, value: selectedMetric.value, n: selectedMetric.n }
    : selected;
  renderWatchlist(payload, metricsByTicker, candlePayload);
  document.querySelector("#chart-title").textContent =
    `${selected?.name || state.ticker} · ${metricLabels[chartMetric()] || chartMetric()}`;
  document.querySelector("#headline").textContent = fmt(
    selectedCurrent?.value,
    1,
  );
  document.querySelector("#main-subtitle").textContent =
    `${metricLabels[chartMetric()] || chartMetric()} · ${state.segment === "all" ? "все уровни" : state.segment} · по ${fmt(selectedCurrent?.n)} ${state.showSalary ? "вакансиям с B2B-вилкой" : "вакансиям"}`;
  renderSalaryBadge(candlePayload.salary_changes);
  document.querySelectorAll("[data-timeframe]").forEach((button) => {
    button.classList.toggle(
      "active",
      button.dataset.timeframe === state.timeframe,
    );
  });
  makeCandles(candlePayload);
  const run = payload.latest_run;
  const when = run?.started_at
    ? new Date(run.started_at).toLocaleString("ru-RU")
    : "нет успешного сбора";
  const count = run?.offers_count ? fmt(run.offers_count) : "—";
  document.querySelector("#collection-time").textContent =
    `Данные: justjoin.it · ${when} · ${count} вакансий`;
  document.querySelector("#footer-data").textContent =
    `${when} · ${count} вакансий`;
  renderSources(run);
  document.querySelector("#market-state-text").textContent = run?.started_at
    ? `Обновлено: ${when}`
    : "Данные ещё не собраны";
  renderKpis(
    detail,
    metricsByTicker,
    selectedCurrent,
    latestByTicker[state.ticker],
    candlePayload.salary_changes,
  );
  renderDetail(detail, latestByTicker[state.ticker]);
  renderAiDirections(directionsPayload);
}

function selectTicker(ticker) {
  state.ticker = ticker;
  load().catch(showError);
}
function showError(error) {
  document.querySelector("#chart-title").textContent =
    "Не удалось загрузить данные";
  console.error(error);
}

document
  .querySelector("#ticker")
  .addEventListener("change", (event) => selectTicker(event.target.value));
document.querySelectorAll("[data-timeframe]").forEach((button) => {
  button.addEventListener("click", () => {
    state.timeframe = button.dataset.timeframe;
    load().catch(showError);
  });
});
document.querySelector("#salary-toggle").checked = state.showSalary;
document.querySelector("#salary-toggle").addEventListener("change", (event) => {
  state.showSalary = event.target.checked;
  load().catch(showError);
});
document.querySelector("#approx-toggle").checked = state.showApprox;
document.querySelector("#approx-toggle").addEventListener("change", (event) => {
  state.showApprox = event.target.checked;
  load().catch(showError);
});
document.querySelector("#metric").addEventListener("change", (event) => {
  state.metric = event.target.value;
  load().catch(showError);
});
document.querySelector("#segment").addEventListener("change", (event) => {
  state.segment = event.target.value;
  load().catch(showError);
});
document.querySelector("#period").value = String(state.period);
document.querySelector("#period").addEventListener("change", (event) => {
  state.period = Number(event.target.value);
  load().catch(showError);
});
document.querySelector("#metric").value = state.metric;
document.querySelector("#segment").value = state.segment;
document.querySelector("#theme").addEventListener("click", () => {
  document.body.classList.toggle("light");
  localStorage.setItem(
    "theme",
    document.body.classList.contains("light") ? "light" : "dark",
  );
  load().catch(showError);
});
if (localStorage.getItem("theme") === "light")
  document.body.classList.add("light");
const refreshButton = document.querySelector("#refresh");
refreshButton.addEventListener("click", async () => {
  refreshButton.disabled = true;
  refreshButton.textContent = "↻ Собираю…";
  try {
    const startResponse = await fetch("/api/manual-update", { method: "POST" });
    if (!startResponse.ok)
      throw new Error(`Manual collection failed: ${startResponse.status}`);
    let updateStatus = await startResponse.json();
    while (updateStatus.status === "running") {
      await new Promise((resolve) => window.setTimeout(resolve, 1500));
      const statusResponse = await fetch("/api/manual-update");
      if (!statusResponse.ok)
        throw new Error(`Collection status failed: ${statusResponse.status}`);
      updateStatus = await statusResponse.json();
      refreshButton.textContent = "↻ Собираю…";
    }
    if (updateStatus.status !== "completed") {
      throw new Error(updateStatus.error || "Manual collection failed.");
    }
    await load();
  } catch (error) {
    showError(error);
  } finally {
    refreshButton.disabled = false;
    refreshButton.textContent = "↻ Обновить";
  }
});
document.querySelector("#filter-toggle").addEventListener("click", (event) => {
  const filters = document.querySelector("#watch-filters");
  filters.hidden = !filters.hidden;
  event.currentTarget.setAttribute("aria-expanded", String(!filters.hidden));
});
for (const id of [
  "#filter-name",
  "#filter-value-min",
  "#filter-value-max",
  "#filter-share-min",
  "#filter-share-max",
  "#filter-salary-min",
  "#filter-salary-max",
]) {
  document.querySelector(id).addEventListener("input", applyWatchFilters);
}
document
  .querySelector("#salary-currency")
  .addEventListener("change", (event) => {
    state.currency = event.target.value;
    updateUrl();
    renderWatchColumns();
    applyWatchFilters();
  });
window.addEventListener("resize", () => {
  state.mainChart?.applyOptions?.({
    width: document.querySelector("#main-chart").clientWidth,
  });
  state.volumeChart?.applyOptions?.({
    width: document.querySelector("#volume-chart").clientWidth,
  });
  state.charts.forEach((chart) => chart.resize());
});
load().catch(showError);
window.setInterval(() => load().catch(showError), 60 * 60 * 1000);
