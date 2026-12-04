const { createElement: h, useState } = React;

function Counter() {
  const [count, setCount] = useState(0);
  return h("button", { id: "inc", onClick: () => setCount(count + 1) }, `Clicked ${count} times`);
}

ReactDOM.createRoot(document.getElementById("app")).render(h(Counter));
