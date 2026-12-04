const fs = require("fs");
const path = require("path");
const zlib = require("zlib");

const work = process.argv[2];
const frameworks = ["zontan", "js", "react", "elm"];
const names = { zontan: "Zontan", js: "JavaScript", react: "React", elm: "Elm" };
const read = (file) => JSON.parse(fs.readFileSync(path.join(work, "results", file), "utf8"));
const brotli = (data) => zlib.brotliCompressSync(data, { params: { [zlib.constants.BROTLI_PARAM_QUALITY]: 11 } }).length;
const group = (n) => Math.round(n).toLocaleString("en-US");
const ms = (n) => n.toFixed(2);
const geomean = (values) => Math.exp(values.reduce((sum, value) => sum + Math.log(value), 0) / values.length);

const ops = Object.fromEntries(frameworks.map((name) => [name, read(`${name}-ops.json`)]));
const memory = Object.fromEntries(frameworks.map((name) => [name, read(`${name}-memory.json`).memory]));
const start = read("start.json");
const digests = new Set(frameworks.map((name) => ops[name].digest));
console.log(`digests equal: ${digests.size === 1} (${[...digests].join(", ")})`);

const names9 = Object.keys(ops.zontan.operations);
console.log("\n| operation (ms) | " + frameworks.map((name) => names[name]).join(" | ") + " | Zontan / JS | Zontan / React |");
console.log("|---|" + "---:|".repeat(frameworks.length + 2));
for (const op of names9) {
  const row = frameworks.map((name) => ops[name].operations[op]);
  console.log(`| ${op} | ${row.map(ms).join(" | ")} | ${(row[0] / row[1]).toFixed(2)}x | ${(row[0] / row[2]).toFixed(2)}x |`);
}
const ratio = (a, b) => geomean(names9.map((op) => ops[a].operations[op] / ops[b].operations[op]));
console.log(`| geomean | | | | | ${ratio("zontan", "js").toFixed(2)}x | ${ratio("zontan", "react").toFixed(2)}x |`);
console.log(`\ngeomean vs JavaScript: React ${ratio("react", "js").toFixed(2)}x, Elm ${ratio("elm", "js").toFixed(2)}x`);
console.log(`view + diff, 1,000 rows, two rows change: ${JSON.stringify(ops.zontan.viewDiff)}`);

const counterFile = (name) => fs.readFileSync(path.join(work, "site", "counter", `${name}.html`));
console.log("\n| counter page | raw B | brotli B | shown median ms | shown min ms | first paint median ms | first paint min ms |");
console.log("|---|---:|---:|---:|---:|---:|---:|");
for (const name of frameworks) {
  const data = counterFile(name);
  console.log(`| ${names[name]} | ${group(data.length)} | ${group(brotli(data))} | ${ms(start[name].shown)} | ${ms(start[name].shownMin)} | ${ms(start[name].paint)} | ${ms(start[name].paintMin)} |`);
}
const zjs = fs.readFileSync(path.join(work, "zontan-counter.js"));
const zwasm = fs.readFileSync(path.join(work, "zontan-counter.wasm"));
console.log(`Zontan files: js ${group(zjs.length)} B (${group(brotli(zjs))} brotli), wasm ${group(zwasm.length)} B (${group(brotli(zwasm))} brotli)`);

const mb = (n) => (n / 1048576).toFixed(1);
console.log("\n| memory (MiB) | " + frameworks.map((name) => names[name]).join(" | ") + " |");
console.log("|---|" + "---:|".repeat(frameworks.length));
for (const [label, key] of [["empty", "empty"], ["1,000 rows", "thousand"], ["10,000 rows", "tenThousand"]]) {
  console.log(`| ${label}: agent total | ${frameworks.map((name) => (memory[name][key].agent == null ? "n/a" : mb(memory[name][key].agent))).join(" | ")} |`);
  console.log(`| ${label}: JS heap | ${frameworks.map((name) => mb(memory[name][key].heap)).join(" | ")} |`);
  console.log(`| ${label}: wasm memory | ${frameworks.map((name) => mb(memory[name][key].wasm)).join(" | ")} |`);
}
