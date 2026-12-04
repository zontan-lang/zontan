const mode = new URLSearchParams(location.search).get("mode") ?? "ops";
const RUNS = Number(new URLSearchParams(location.search).get("runs") ?? 25);
const WARMUP = 5;
const VIEW_DIFF_ITERATIONS = 300;

const pageErrors = [];
addEventListener("error", (event) => pageErrors.push(event.message));

const frames = [];
window.requestAnimationFrame = (callback) => frames.push(callback);
function flushFrames() {
  for (let round = 0; frames.length > 0 && round < 10; round++) {
    for (const callback of frames.splice(0)) callback(performance.now());
  }
}

const zontan = { memory: null, frame: 0, apply: 0, calls: 0 };
const realInstantiate = WebAssembly.instantiate.bind(WebAssembly);
WebAssembly.instantiate = async (module, imports) => {
  const realApply = imports.env.web_apply;
  imports.env.web_apply = (list) => {
    const start = performance.now();
    const result = realApply(list);
    zontan.apply += performance.now() - start;
    return result;
  };
  const instance = await realInstantiate(module, imports);
  zontan.memory = instance.exports.memory;
  const exports = { ...instance.exports };
  const realFrame = instance.exports.web_frame;
  exports.web_frame = () => {
    const start = performance.now();
    const result = realFrame();
    zontan.frame += performance.now() - start;
    zontan.calls += 1;
    return result;
  };
  return { exports };
};

const pause = (millis) => new Promise((resolve) => setTimeout(resolve, millis));
const layout = () => document.body.offsetHeight;
const rows = () => document.querySelectorAll("#tbody tr");

async function settle() {
  await null;
  flushFrames();
  layout();
}

async function press(element) {
  element.click();
  await settle();
}

const button = (id) => document.getElementById(id);
const labelOfRow = (index) => document.querySelector(`#tbody tr:nth-child(${index}) a.lbl`);
const removerOfRow = (index) => document.querySelector(`#tbody tr:nth-child(${index}) a.rm`);

const create1000 = () => press(button("run"));
const clearTable = () => press(button("clear"));
const OPERATIONS = [
  { name: "create 1,000", setup: clearTable, act: () => press(button("run")) },
  { name: "replace 1,000", setup: create1000, act: () => press(button("run")) },
  { name: "update every 10th", setup: create1000, act: () => press(button("update")) },
  { name: "select", setup: create1000, act: () => press(labelOfRow(3)) },
  { name: "swap", setup: create1000, act: () => press(button("swaprows")) },
  { name: "remove", setup: create1000, act: () => press(removerOfRow(3)) },
  { name: "create 10,000", setup: clearTable, act: () => press(button("runlots")) },
  { name: "append 1,000", setup: create1000, act: () => press(button("add")) },
  { name: "clear", setup: create1000, act: () => press(button("clear")) },
];

const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];

async function timeOperation(operation) {
  const times = [];
  for (let run = 0; run < WARMUP + RUNS; run++) {
    await operation.setup();
    await pause(5);
    const start = performance.now();
    await operation.act();
    const elapsed = performance.now() - start;
    if (run >= WARMUP) times.push(elapsed);
  }
  return median(times);
}

function digestOfTable() {
  let hash = 2166136261;
  for (const character of document.getElementById("tbody").textContent + [...document.querySelectorAll(".danger")].length) {
    hash = Math.imul(hash ^ character.charCodeAt(0), 16777619) >>> 0;
  }
  return `${rows().length}:${hash}`;
}

async function digestAfterScript() {
  await clearTable();
  await create1000();
  await press(button("update"));
  await press(button("swaprows"));
  await press(labelOfRow(5));
  await press(removerOfRow(3));
  await press(button("add"));
  return digestOfTable();
}

async function viewDiffMillis() {
  if (!zontan.memory) return null;
  await clearTable();
  await create1000();
  await press(labelOfRow(1));
  zontan.frame = 0;
  zontan.apply = 0;
  zontan.calls = 0;
  for (let i = 0; i < VIEW_DIFF_ITERATIONS; i++) await press(labelOfRow(2 + (i % 2)));
  return { millis: (zontan.frame - zontan.apply) / zontan.calls, frames: zontan.calls };
}

async function heapBytes() {
  gc();
  await pause(50);
  gc();
  return performance.memory.usedJSHeapSize;
}

async function memoryNow() {
  const heap = await heapBytes();
  const wasm = zontan.memory ? zontan.memory.buffer.byteLength : 0;
  const agent = crossOriginIsolated ? (await performance.measureUserAgentSpecificMemory()).bytes : null;
  return { heap, wasm, agent };
}

async function memoryRun() {
  const empty = await memoryNow();
  await create1000();
  const thousand = await memoryNow();
  await clearTable();
  await press(button("runlots"));
  const tenThousand = await memoryNow();
  return { empty, thousand, tenThousand };
}

async function waitForPage() {
  for (let waited = 0; !button("run") && waited < 3000; waited++) await pause(10);
  if (!button("run")) throw new Error("the page never showed #run");
  await settle();
}

async function main() {
  await waitForPage();
  if (mode === "memory") return { memory: await memoryRun() };
  const result = { digest: await digestAfterScript(), operations: {} };
  for (const operation of OPERATIONS) result.operations[operation.name] = await timeOperation(operation);
  result.viewDiff = await viewDiffMillis();
  return result;
}

addEventListener("load", async () => {
  let code = 0;
  let body;
  try {
    body = JSON.stringify(await main());
  } catch (problem) {
    code = 1;
    body = `${problem?.stack ?? problem}\nrows on the page: ${rows().length}\npage errors: ${pageErrors.join("; ")}`;
  }
  await fetch(`/done?exit=${code}`, { method: "POST", body });
});
