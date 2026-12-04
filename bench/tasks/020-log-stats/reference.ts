const USAGE = "usage: logstats [--since TIMESTAMP]";

function compareBytes(a: string, b: string): number {
  const left = a[Symbol.iterator]();
  const right = b[Symbol.iterator]();
  for (;;) {
    const x = left.next();
    const y = right.next();
    if (x.done || y.done) return x.done ? (y.done ? 0 : -1) : 1;
    const difference = x.value.codePointAt(0)! - y.value.codePointAt(0)!;
    if (difference !== 0) return difference;
  }
}

function isDigits(text: string): boolean {
  return /^[0-9]+$/.test(text);
}

function normalize(path: string): string {
  return path.split("?")[0].split("/").map((segment) => isDigits(segment) ? ":id" : segment).join("/");
}

type Group = { millis: number[]; errors: number };

class Stats {
  groups = new Map<string, Group>();
  counted = 0;
  malformed = 0;

  constructor(private since: string | null) {}

  add(line: string) {
    if (line === "") return;
    const fields = line.split(" ");
    if (fields.length !== 5 || !isDigits(fields[3]) || !isDigits(fields[4])) {
      this.malformed++;
      return;
    }
    const status = Number(fields[3]);
    if (status < 100 || status > 599) {
      this.malformed++;
      return;
    }
    if (this.since !== null && compareBytes(fields[0], this.since) < 0) return;
    this.counted++;
    const key = normalize(fields[2]);
    const group = this.groups.get(key) ?? { millis: [], errors: 0 };
    group.millis.push(Number(fields[4]));
    if (status >= 500) group.errors++;
    this.groups.set(key, group);
  }

  report(): string {
    const paths = [...this.groups.keys()].sort((a, b) =>
      this.groups.get(b)!.millis.length - this.groups.get(a)!.millis.length || compareBytes(a, b)
    );
    const lines = paths.map((path) => {
      const group = this.groups.get(path)!;
      const values = group.millis.sort((a, b) => a - b);
      const rank = (percent: number) => values[Math.floor((percent * values.length + 99) / 100) - 1];
      return `${path} count=${values.length} errors=${group.errors} p50=${rank(50)} p95=${rank(95)} max=${
        values[values.length - 1]
      }`;
    });
    lines.push(`total=${this.counted} malformed=${this.malformed}`);
    return lines.join("\n") + "\n";
  }
}

function parseSince(args: string[]): string | null | undefined {
  if (args.length === 0) return null;
  if (args.length === 2 && args[0] === "--since") return args[1];
  return undefined;
}

async function main(): Promise<number> {
  const since = parseSince(Deno.args);
  if (since === undefined) {
    console.error(USAGE);
    return 2;
  }
  const stats = new Stats(since);
  let pending = "";
  for await (const chunk of Deno.stdin.readable.pipeThrough(new TextDecoderStream())) {
    const lines = (pending + chunk).split("\n");
    pending = lines.pop()!;
    lines.forEach((line) => stats.add(line));
  }
  stats.add(pending);
  await Deno.stdout.write(new TextEncoder().encode(stats.report()));
  return 0;
}

Deno.exit(await main());
