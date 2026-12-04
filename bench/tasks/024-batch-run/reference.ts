const DEFAULT_TIMEOUT_MS = 1000;
const USAGE = "usage: runjobs <jobs_file> [--timeout-ms N]";

class Usage extends Error {}
class DataError extends Error {}

type Job = { name: string; program: string; args: string[] };
type Verdict = { kind: "ok" | "failed" | "timeout" | "not started"; detail?: number };

function parseArgs(args: string[]): { path: string; timeoutMs: number } {
  let path: string | undefined;
  let timeoutMs: number | undefined;
  for (let i = 0; i < args.length; i++) {
    const arg = args[i];
    if (arg === "--timeout-ms") {
      if (timeoutMs !== undefined || i + 1 >= args.length) throw new Usage("--timeout-ms needs exactly one value");
      const value = args[++i];
      if (!/^[0-9]+$/.test(value) || Number(value) < 1) throw new Usage("--timeout-ms needs a positive integer");
      timeoutMs = Number(value);
    } else if (arg.startsWith("-")) {
      throw new Usage(`unknown option ${arg}`);
    } else if (path !== undefined) {
      throw new Usage("only one jobs file is allowed");
    } else {
      path = arg;
    }
  }
  if (path === undefined) throw new Usage("missing jobs file");
  return { path, timeoutMs: timeoutMs ?? DEFAULT_TIMEOUT_MS };
}

function readJobs(path: string): Job[] {
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(Deno.readFileSync(path));
  } catch (error) {
    throw new DataError(`cannot read ${path}: ${error}`);
  }
  const jobs: Job[] = [];
  text.split("\n").forEach((line, index) => {
    if (line === "") return;
    const fields = line.split(" ");
    if (fields.length < 2 || fields.includes("")) {
      throw new DataError(`line ${index + 1}: expected <name> <program> [<arg> ...]`);
    }
    jobs.push({ name: fields[0], program: fields[1], args: fields.slice(2) });
  });
  return jobs;
}

async function runJob(job: Job, timeoutMs: number): Promise<Verdict> {
  let child: Deno.ChildProcess;
  try {
    child = new Deno.Command(job.program, { args: job.args, stdin: "null", stdout: "piped", stderr: "null" }).spawn();
  } catch {
    return { kind: "not started" };
  }
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    child.kill("SIGKILL");
  }, timeoutMs);
  const output = await child.output();
  clearTimeout(timer);
  if (timedOut) return { kind: "timeout" };
  if (output.code === 0 && output.signal === null) return { kind: "ok", detail: output.stdout.length };
  return { kind: "failed", detail: output.code };
}

async function main(): Promise<number> {
  let path: string;
  let timeoutMs: number;
  try {
    ({ path, timeoutMs } = parseArgs(Deno.args));
  } catch (error) {
    if (!(error instanceof Usage)) throw error;
    console.error(`${USAGE} (${error.message})`);
    return 2;
  }
  let jobs: Job[];
  try {
    jobs = readJobs(path);
  } catch (error) {
    if (!(error instanceof DataError)) throw error;
    console.error(`error: ${error.message}`);
    return 2;
  }
  const counts = { "ok": 0, "failed": 0, "timeout": 0, "not started": 0 };
  for (const job of jobs) {
    const verdict = await runJob(job, timeoutMs);
    counts[verdict.kind]++;
    console.log(`${job.name} ${verdict.kind}` + (verdict.detail === undefined ? "" : ` ${verdict.detail}`));
  }
  console.log(
    `summary: ${counts["ok"]} ok, ${counts["failed"]} failed, ${counts["timeout"]} timeout, ${
      counts["not started"]
    } not started`,
  );
  return counts["ok"] === jobs.length ? 0 : 1;
}

Deno.exit(await main());
