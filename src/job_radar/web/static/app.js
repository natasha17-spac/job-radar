const search = document.querySelector("#search");
search?.addEventListener("input", () => {
  const term = search.value.toLowerCase();
  document.querySelectorAll("#offers tbody tr").forEach((row) => {
    row.hidden = !row.textContent.toLowerCase().includes(term);
  });
});

if (window.Chart) {
  new Chart(document.querySelector("#active-chart"), {
    type: "line",
    data: { labels: ["сегодня"], datasets: [{ label: "Уникальные вакансии", data: [document.querySelector("#active-count").textContent], borderColor: "#6750a4" }] },
  });
  new Chart(document.querySelector("#delta-chart"), {
    type: "bar",
    data: { labels: ["сегодня"], datasets: [{ label: "Новые", data: [0], backgroundColor: "#6750a4" }] },
  });
}
