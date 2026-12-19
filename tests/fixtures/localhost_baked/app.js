// the dev API URL was baked into the production build
const API_BASE = "__API_URL__";

document.getElementById("ask").addEventListener("click", async () => {
  const q = document.getElementById("q").value;
  const res = await fetch(API_BASE + "/answer?q=" + encodeURIComponent(q));
  const data = await res.json();
  document.getElementById("answer").textContent = data.answer;
});
