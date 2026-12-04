const LINE = /^([A-Za-z0-9_-]+) ([0-9]+)$/;
const MAX_QTY = 1_000_000n;

class Failure extends Error {
  constructor(message: string, readonly code = 1) {
    super(message);
  }
}

function byteOrder(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

function isOrdersFile(entry: Deno.DirEntry): boolean {
  return entry.name.endsWith(".txt") && entry.isFile;
}

function readOrders(): Map<string, bigint> {
  let entries: Deno.DirEntry[];
  try {
    if (!Deno.statSync("in").isDirectory) throw new Failure("error: in is not a directory");
    entries = [...Deno.readDirSync("in")].filter(isOrdersFile).sort((a, b) => byteOrder(a.name, b.name));
  } catch (error) {
    throw error instanceof Failure ? error : new Failure(`error: in: ${error}`);
  }
  const totals = new Map<string, bigint>();
  for (const entry of entries) {
    Deno.readTextFileSync(`in/${entry.name}`).split("\n").forEach((line, index) => {
      if (line === "") return;
      const found = LINE.exec(line);
      const qty = found ? BigInt(found[2]) : 0n;
      if (!found || qty < 1n || qty > MAX_QTY) throw new Failure(`error: ${entry.name}:${index + 1}: malformed line`);
      totals.set(found[1], (totals.get(found[1]) ?? 0n) + qty);
    });
  }
  return totals;
}

const integersAsBigInt = ((_key: string, value: unknown, context?: { source?: string }) =>
  typeof value === "number" && /^-?[0-9]+$/.test(context?.source ?? "") ? BigInt(context!.source!) : value) as (
    key: string,
    value: unknown,
  ) => unknown;

async function price(base: string, sku: string): Promise<bigint | null> {
  let response: Response;
  let body: string;
  try {
    response = await fetch(`${base}/price/${sku}`);
    body = await response.text();
  } catch (error) {
    throw new Failure(`error: GET /price/${sku}: ${error}`);
  }
  if (response.status === 404) return null;
  if (response.status !== 200) throw new Failure(`error: GET /price/${sku}: status ${response.status}`);
  let cents: unknown;
  try {
    cents = JSON.parse(body, integersAsBigInt)?.cents;
  } catch {
    throw new Failure(`error: GET /price/${sku}: bad body`);
  }
  if (typeof cents !== "bigint") throw new Failure(`error: GET /price/${sku}: cents is not an integer`);
  return cents;
}

async function main(): Promise<number> {
  if (Deno.args.length !== 1) throw new Failure("usage: orders <base_url>", 2);
  const totals = readOrders();
  const skus = [...totals.keys()].sort(byteOrder);
  const prices = new Map<string, bigint | null>();
  for (const sku of skus) prices.set(sku, await price(Deno.args[0], sku));
  const known = skus.filter((sku) => prices.get(sku) !== null);
  const unknown = skus.filter((sku) => prices.get(sku) === null);
  const lineTotal = (sku: string) => totals.get(sku)! * prices.get(sku)!;
  const rows = ["sku,qty,unit_cents,total_cents", ...known.map((s) => `${s},${totals.get(s)},${prices.get(s)},${lineTotal(s)}`)];
  Deno.mkdirSync("out", { recursive: true });
  Deno.writeTextFileSync("out/report.csv", rows.map((row) => row + "\n").join(""));
  if (unknown.length > 0) Deno.writeTextFileSync("out/unknown.txt", unknown.map((sku) => sku + "\n").join(""));
  const total = known.reduce((sum, sku) => sum + lineTotal(sku), 0n);
  console.log(`${skus.length} skus, ${unknown.length} unknown, total ${total}`);
  return unknown.length > 0 ? 3 : 0;
}

try {
  Deno.exit(await main());
} catch (error) {
  if (!(error instanceof Failure)) throw error;
  console.error(error.message);
  Deno.exit(error.code);
}
