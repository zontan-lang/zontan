const { createElement: h, memo, useReducer } = React;

const ADJECTIVES = ["pretty", "large", "big", "small", "tall", "short", "long", "handsome", "plain", "quaint", "clean", "elegant", "easy", "angry", "crazy", "helpful", "mushy", "odd", "unsightly", "adorable", "important", "inexpensive", "cheap", "expensive", "fancy"];
const COLOURS = ["red", "yellow", "blue", "green", "pink", "brown", "purple", "brown", "white", "black", "orange"];
const NOUNS = ["table", "chair", "house", "bbq", "desk", "car", "pony", "cookie", "sandwich", "burger", "pizza", "mouse", "keyboard"];

const labelFor = (id) => {
  const mixed = (id * 48271) % 2147483647;
  return `${ADJECTIVES[mixed % 25]} ${COLOURS[Math.floor(mixed / 25) % 11]} ${NOUNS[Math.floor(mixed / 275) % 13]}`;
};

const build = (first, count) => Array.from({ length: count }, (_, i) => ({ id: first + i, label: labelFor(first + i) }));

function reducer(state, action) {
  switch (action.type) {
    case "run":
      return { ...state, rows: build(state.nextId, action.count), nextId: state.nextId + action.count };
    case "add":
      return { ...state, rows: state.rows.concat(build(state.nextId, 1000)), nextId: state.nextId + 1000 };
    case "update":
      return { ...state, rows: state.rows.map((row, i) => (i % 10 === 0 ? { id: row.id, label: row.label + " !!!" } : row)) };
    case "clear":
      return { ...state, rows: [] };
    case "swap": {
      if (state.rows.length < 999) return state;
      const rows = state.rows.slice();
      rows[1] = state.rows[998];
      rows[998] = state.rows[1];
      return { ...state, rows };
    }
    case "select":
      return { ...state, selected: action.id };
    case "remove":
      return { ...state, rows: state.rows.filter((row) => row.id !== action.id) };
    default:
      return state;
  }
}

const Row = memo(function Row({ id, label, selected, dispatch }) {
  return h("tr", { className: selected ? "danger" : "" },
    h("td", { className: "col-id" }, id),
    h("td", { className: "col-label" }, h("a", { className: "lbl", onClick: () => dispatch({ type: "select", id }) }, label)),
    h("td", { className: "col-remove" }, h("a", { className: "rm", onClick: () => dispatch({ type: "remove", id }) }, "x")));
});

const Button = ({ id, caption, onClick }) => h("button", { id, type: "button", onClick }, caption);

function App() {
  const [state, dispatch] = useReducer(reducer, { rows: [], selected: 0, nextId: 1 });
  return h("div", { className: "container" },
    h("div", { className: "jumbotron" },
      h("h1", null, "React keyed"),
      h(Button, { id: "run", caption: "Create 1,000 rows", onClick: () => dispatch({ type: "run", count: 1000 }) }),
      h(Button, { id: "runlots", caption: "Create 10,000 rows", onClick: () => dispatch({ type: "run", count: 10000 }) }),
      h(Button, { id: "add", caption: "Append 1,000 rows", onClick: () => dispatch({ type: "add" }) }),
      h(Button, { id: "update", caption: "Update every 10th row", onClick: () => dispatch({ type: "update" }) }),
      h(Button, { id: "clear", caption: "Clear", onClick: () => dispatch({ type: "clear" }) }),
      h(Button, { id: "swaprows", caption: "Swap rows", onClick: () => dispatch({ type: "swap" }) })),
    h("table", { className: "table" },
      h("tbody", { id: "tbody" }, state.rows.map((row) => h(Row, { key: row.id, id: row.id, label: row.label, selected: row.id === state.selected, dispatch })))));
}

ReactDOM.createRoot(document.getElementById("app")).render(h(App));
