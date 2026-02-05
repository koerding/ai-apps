const form = document.querySelector("#storyForm");
const statusEl = document.querySelector("#status");
const outputEl = document.querySelector("#output");

function setStatus(message, isError = false) {
  statusEl.textContent = message;
  statusEl.style.color = isError ? "#f19c94" : "rgba(236, 231, 223, 0.7)";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(form);
  const keywords = [data.get("kw1"), data.get("kw2"), data.get("kw3")]
    .map((value) => (value || "").trim())
    .filter(Boolean);

  if (keywords.length !== 3) {
    setStatus("Please provide exactly three keywords.", true);
    return;
  }

  setStatus("Summoning the story…");
  outputEl.textContent = "The AI is weaving your narrative…";

  try {
    const resp = await fetch("/api/story", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ keywords }),
    });

    if (!resp.ok) {
      const err = await resp.json();
      throw new Error(err.error || "Request failed.");
    }

    const dataResp = await resp.json();
    outputEl.textContent = dataResp.story || "No story returned.";
    setStatus("Doom delivered.");
  } catch (err) {
    setStatus("Failed to generate story.", true);
    outputEl.textContent = err.message;
  }
});
