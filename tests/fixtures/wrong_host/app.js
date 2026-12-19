// same server as good, but reached through another host name than the one the team expects
const API_BASE = "__API_URL__".replace("127.0.0.1", "localhost");

document.getElementById("ask").addEventListener("click", async () => {
  const q = document.getElementById("q").value;
  const res = await fetch(API_BASE + "/answer?q=" + encodeURIComponent(q));
  const data = await res.json();
  document.getElementById("answer").textContent = data.answer;
});
