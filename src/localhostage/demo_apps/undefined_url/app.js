const API_BASE = "__API_URL__";
const settings = {};  // the real app reads settings.userId from an env var that is not set

document.getElementById("ask").addEventListener("click", async () => {
  const q = document.getElementById("q").value;
  const res = await fetch(API_BASE + "/users/" + settings.userId + "/answer?q=" + encodeURIComponent(q));
  const data = await res.json();
  document.getElementById("answer").textContent = data.answer;
});
