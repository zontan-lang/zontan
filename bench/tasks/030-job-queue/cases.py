import json
import socket
import threading
import time
from pathlib import Path

import blackbox

PARALLEL_WORKERS = 4
PARALLEL_JOBS = 8
PARALLEL_JOB_MS = 250
PARALLEL_LIMIT_SECONDS = 1.4
HELD_REQUESTS = 100


def failed(label, got, want):
    return f"{label}: got {got!r}, expected {want!r}"


def request(port, method, path, body=None):
    try:
        status, text = blackbox.http(port, method, path, body, timeout=15)
    except OSError as error:
        return None, f"{method} {path}: request failed: {error}"
    return (status, text), None


def expect_status(port, method, path, status, body=None):
    answer, problem = request(port, method, path, body)
    if problem:
        return problem
    if answer[0] != status:
        return failed(f"{method} {path}" + (f" body={body!r}" if body is not None else ""), answer[0], status)
    return None


def submit(port, duration):
    answer, problem = request(port, "POST", "/jobs", str(duration))
    if problem or answer[0] != 202:
        return None, problem or failed(f"POST /jobs body={duration}", answer[0], 202)
    try:
        return json.loads(answer[1])["id"], None
    except (ValueError, KeyError, TypeError):
        return None, f"POST /jobs: body is not {{\"id\": N}}: {answer[1][:100]!r}"


def job(port, job_id, wait=None):
    path = f"/jobs/{job_id}" + (f"?wait={wait}" if wait is not None else "")
    answer, problem = request(port, "GET", path)
    if problem:
        return None, problem
    if answer[0] != 200:
        return None, failed(f"GET {path} status", answer[0], 200)
    try:
        return json.loads(answer[1]), None
    except ValueError:
        return None, f"GET {path}: body is not JSON: {answer[1][:100]!r}"


def expect_job(port, job_id, state, result, wait=None):
    got, problem = job(port, job_id, wait)
    if problem:
        return problem
    want = {"id": job_id, "state": state, "result": result}
    if got != want:
        return failed(f"GET /jobs/{job_id}" + (f"?wait={wait}" if wait is not None else ""), got, want)
    return None


def basics(port):
    problems = [expect_status(port, "GET", "/health", 200)]
    first, problem = submit(port, 100)
    problems.append(problem)
    if first != 1:
        problems.append(failed("first job id", first, 1))
    problems.append(expect_job(port, 1, "done", 10000, wait=3000))
    for body in ("", "0", "-5", "abc", "2001", "1.5", "+7"):
        problems.append(expect_status(port, "POST", "/jobs", 400, body))
    second, problem = submit(port, 10)
    problems.append(problem)
    if second != 2:
        problems.append(failed("id after rejected requests", second, 2))
    problems.append(expect_job(port, 2, "done", 100, wait=3000))
    for method, path, status in (("GET", "/jobs/99", 404), ("GET", "/jobs/abc", 404), ("GET", "/jobs/0", 404),
                                 ("GET", "/nothing", 404), ("GET", "/jobs", 405), ("DELETE", "/jobs", 405),
                                 ("DELETE", "/jobs/1", 405), ("POST", "/jobs/1", 405), ("GET", "/jobs/1?wait=x", 400),
                                 ("GET", "/jobs/1?wait=10001", 400)):
        problems.append(expect_status(port, method, path, status, "5" if method == "POST" else None))
    return problems


def parallel_workers(port):
    started = time.monotonic()
    ids = []
    problems = []
    for _ in range(PARALLEL_JOBS):
        job_id, problem = submit(port, PARALLEL_JOB_MS)
        problems.append(problem)
        ids.append(job_id)
    for job_id in ids:
        if job_id is not None:
            problems.append(expect_job(port, job_id, "done", PARALLEL_JOB_MS ** 2, wait=10000))
    elapsed = time.monotonic() - started
    if elapsed > PARALLEL_LIMIT_SECONDS:
        problems.append(f"{PARALLEL_JOBS} jobs of {PARALLEL_JOB_MS} ms on {PARALLEL_WORKERS} workers took "
                        f"{elapsed:.2f} s; they must overlap and finish within {PARALLEL_LIMIT_SECONDS} s")
    return problems


def a_wait_blocks_nobody(port):
    job_id, problem = submit(port, 900)
    if problem:
        return [problem]
    holder = []
    thread = threading.Thread(target=lambda: holder.append(job(port, job_id, 5000)))
    thread.start()
    time.sleep(0.2)
    started = time.monotonic()
    problems = [expect_status(port, "GET", "/health", 200)]
    other, problem = submit(port, 5)
    problems.append(problem)
    if other is not None:
        problems.append(expect_job(port, other, "done", 25, wait=3000))
    if time.monotonic() - started > 0.7:
        problems.append("requests were not answered while another request was held")
    thread.join(10)
    if not holder or holder[0][1]:
        problems.append(holder[0][1] if holder else "held request never answered")
    elif holder[0][0] != {"id": job_id, "state": "done", "result": 810000}:
        problems.append(failed("held request answer", holder[0][0], "done with 810000"))
    return problems


def many_held_requests(port):
    job_id, problem = submit(port, 600)
    if problem:
        return [problem]
    answers = [None] * HELD_REQUESTS

    def hold(index):
        answers[index] = job(port, job_id, 8000)

    threads = [threading.Thread(target=hold, args=(i,)) for i in range(HELD_REQUESTS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    want = {"id": job_id, "state": "done", "result": 360000}
    bad = [a for a in answers if a is None or a[1] or a[0] != want]
    if bad:
        return [f"{len(bad)} of {HELD_REQUESTS} held requests did not get the finished job; first: {bad[0]!r}"]
    return []


def wait_times_out(port):
    first, problem = submit(port, 1500)
    if problem:
        return [problem]
    started = time.monotonic()
    got, problem = job(port, first, 100)
    elapsed = time.monotonic() - started
    if problem:
        return [problem]
    problems = []
    if got["state"] == "done" or got["result"] is not None:
        problems.append(failed("a 1500 ms job after wait=100", got, "not done"))
    if not 0.08 <= elapsed <= 1.0:
        problems.append(f"wait=100 on a running job returned after {elapsed:.2f} s; expected about 0.1 s")
    return problems


def single_worker_order(port):
    first, problem = submit(port, 600)
    second, problem2 = submit(port, 100)
    if problem or problem2:
        return [problem or problem2]
    time.sleep(0.2)
    problems = [expect_job(port, first, "running", None), expect_job(port, second, "queued", None)]
    problems.append(expect_job(port, second, "done", 10000, wait=5000))
    problems.append(expect_job(port, first, "done", 360000))
    return problems


def startup_failures(command, workdir):
    problems = []
    for label, args in (("no arguments", []), ("only a port", ["8080"]), ("a word as port", ["abc", "2"]),
                        ("port 0", ["0", "2"]), ("port 65536", ["65536", "2"]), ("0 workers", ["8080", "0"]),
                        ("65 workers", ["8080", "65"]), ("workers as a word", ["8080", "x"]),
                        ("three arguments", ["8080", "2", "x"])):
        result = blackbox.run(command, args, workdir, timeout=5)
        if result is None:
            problems.append(f"jobs with {label}: did not exit")
        elif result.returncode != 2 or "usage:" not in result.stderr:
            problems.append(f"jobs with {label}: exit {result.returncode}, stderr {result.stderr[:100]!r}; "
                            f"expected exit 2 with `usage:`")
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        result = blackbox.run(command, [str(holder.getsockname()[1]), "2"], workdir, timeout=5)
    if result is None:
        problems.append("jobs on a port in use: did not exit")
    elif result.returncode != 1 or "error:" not in result.stderr:
        problems.append(f"jobs on a port in use: exit {result.returncode}, stderr {result.stderr[:100]!r}; "
                        f"expected exit 1 with `error:`")
    return problems


def run_group(command, workdir, workers, scenarios):
    port = blackbox.free_port()
    with blackbox.Server(command, port, workdir, (str(workers),)) as server:
        not_ready = server.wait_ready()
        if not_ready:
            return [not_ready]
        results = []
        for scenario in scenarios:
            try:
                results += scenario(port)
            except OSError as error:
                results.append(f"{scenario.__name__}: connection failed: {error}")
        if server.process.poll() is not None:
            results.append(f"the server exited with code {server.process.returncode} while serving requests")
    return results


def check(command, workdir):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    problems = startup_failures(command, workdir)
    problems += run_group(command, workdir, PARALLEL_WORKERS,
                          [basics, parallel_workers, a_wait_blocks_nobody, many_held_requests, wait_times_out])
    problems += run_group(command, workdir, 1, [single_worker_order])
    return [problem for problem in problems if problem]
