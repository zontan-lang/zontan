const ADJECTIVES = ["pretty", "large", "big", "small", "tall", "short", "long", "handsome", "plain", "quaint", "clean", "elegant", "easy", "angry", "crazy", "helpful", "mushy", "odd", "unsightly", "adorable", "important", "inexpensive", "cheap", "expensive", "fancy"];
const COLOURS = ["red", "yellow", "blue", "green", "pink", "brown", "purple", "brown", "white", "black", "orange"];
const NOUNS = ["table", "chair", "house", "bbq", "desk", "car", "pony", "cookie", "sandwich", "burger", "pizza", "mouse", "keyboard"];

const labelFor = (id) => {
  const mixed = (id * 48271) % 2147483647;
  return `${ADJECTIVES[mixed % 25]} ${COLOURS[Math.floor(mixed / 25) % 11]} ${NOUNS[Math.floor(mixed / 275) % 13]}`;
};

const tbody = document.getElementById("tbody");
const template = document.createElement("tr");
template.innerHTML = '<td class="col-id"></td><td class="col-label"><a class="lbl"></a></td><td class="col-remove"><a class="rm">x</a></td>';

let items = [];
let nextId = 1;
let selected = null;

function makeItem(id) {
  const element = template.cloneNode(true);
  const label = element.querySelector(".lbl");
  element.firstChild.textContent = id;
  label.textContent = labelFor(id);
  element.dataset.id = id;
  return { id, element, label, text: label.firstChild };
}

function append(count) {
  const fragment = document.createDocumentFragment();
  for (let i = 0; i < count; i++) {
    const item = makeItem(nextId++);
    items.push(item);
    fragment.append(item.element);
  }
  tbody.append(fragment);
}

function clear() {
  items = [];
  selected = null;
  tbody.textContent = "";
}

function run(count) {
  clear();
  append(count);
}

function update() {
  for (let i = 0; i < items.length; i += 10) {
    items[i].text.data += " !!!";
  }
}

function swap() {
  if (items.length < 999) return;
  const first = items[1];
  const second = items[998];
  items[1] = second;
  items[998] = first;
  const after = second.element.nextSibling === first.element ? second.element : second.element.nextSibling;
  tbody.insertBefore(second.element, first.element);
  tbody.insertBefore(first.element, after);
}

function select(id) {
  if (selected) selected.element.className = "";
  selected = items.find((item) => item.id === id) ?? null;
  if (selected) selected.element.className = "danger";
}

function remove(id) {
  const at = items.findIndex((item) => item.id === id);
  if (at < 0) return;
  items[at].element.remove();
  items.splice(at, 1);
  if (selected && selected.id === id) selected = null;
}

document.getElementById("run").onclick = () => run(1000);
document.getElementById("runlots").onclick = () => run(10000);
document.getElementById("add").onclick = () => append(1000);
document.getElementById("update").onclick = update;
document.getElementById("clear").onclick = clear;
document.getElementById("swaprows").onclick = swap;
tbody.addEventListener("click", (event) => {
  const row = event.target.closest("tr");
  if (!row) return;
  const id = Number(row.dataset.id);
  if (event.target.classList.contains("rm")) remove(id);
  else if (event.target.classList.contains("lbl")) select(id);
});
