const region = document.querySelector("#region");
const results = document.querySelector("#results");

function card(trail) {
  const item = document.createElement("li");
  item.className = "trail";
  const name = document.createElement("strong");
  name.textContent = trail.name;
  const facts = document.createElement("span");
  facts.textContent = `${trail.km} km · ${trail.tags.join(", ")}`;
  item.append(name, facts);
  return item;
}

async function search() {
  const answer = await fetch("/api/trails?region=" + encodeURIComponent(region.value));
  const trails = await answer.json();
  results.replaceChildren(...trails.map(card));
}

document.querySelector("#find").addEventListener("click", search);

// the page of one region lists its trails right away
if (location.pathname === "/highlands") {
  region.value = "Highlands";
  search();
}
