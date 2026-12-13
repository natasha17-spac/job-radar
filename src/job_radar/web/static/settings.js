document.querySelector("#view-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const name = new FormData(form).get("name");
  await fetch("/api/views", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({name, filters:{}}) });
  location.reload();
});
