import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

lock = threading.Condition()
jobs = {}
waiting = []


def view(job_id):
    job = jobs[job_id]
    return {"id": job_id, "state": job["state"], "result": job["n"] ** 2 if job["state"] == "done" else None}


def worker():
    while True:
        with lock:
            while not waiting:
                lock.wait()
            job_id = waiting.pop(0)
            jobs[job_id]["state"] = "running"
            lock.notify_all()
        time.sleep(jobs[job_id]["n"] / 1000)
        with lock:
            jobs[job_id]["state"] = "done"
            lock.notify_all()


def parse_int(text, low, high):
    if not text.isascii() or not text.isdigit():
        return None
    value = int(text)
    return value if low <= value <= high else None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def reply(self, status, body, content_type="application/json"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def route(self):
        url = urlsplit(self.path)
        path = url.path
        if path == "/health":
            return self.reply(200, "ok", "text/plain") if self.command == "GET" else self.reply(405, "method not allowed")
        if path == "/jobs":
            return self.submit() if self.command == "POST" else self.reply(405, "method not allowed")
        if path.startswith("/jobs/"):
            if self.command != "GET":
                return self.reply(405, "method not allowed")
            return self.show(path[6:], parse_qs(url.query))
        self.reply(404, "not found")

    def submit(self):
        length = int(self.headers.get("Content-Length", "0"))
        duration = parse_int(self.rfile.read(length).decode("utf-8", "replace"), 1, 2000)
        if duration is None:
            return self.reply(400, "bad duration")
        with lock:
            job_id = len(jobs) + 1
            jobs[job_id] = {"n": duration, "state": "queued"}
            waiting.append(job_id)
            lock.notify_all()
        self.reply(202, json.dumps({"id": job_id}))

    def show(self, text, query):
        job_id = parse_int(text, 1, 10 ** 18)
        wait = None
        if "wait" in query:
            wait = parse_int(query["wait"][0], 0, 10000)
            if wait is None:
                return self.reply(400, "bad wait")
        with lock:
            if job_id is None or job_id not in jobs:
                return self.reply(404, "no such job")
            if wait:
                lock.wait_for(lambda: jobs[job_id]["state"] == "done", wait / 1000)
            body = json.dumps(view(job_id))
        self.reply(200, body)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = route

    def log_message(self, *args):
        pass


def usage():
    print("usage: jobs <port> <workers>", file=sys.stderr)
    sys.exit(2)


def main():
    if len(sys.argv) != 3:
        usage()
    port = parse_int(sys.argv[1], 1, 65535)
    workers = parse_int(sys.argv[2], 1, 64)
    if port is None or workers is None:
        usage()
    try:
        ThreadingHTTPServer.daemon_threads = True
        ThreadingHTTPServer.request_queue_size = 512
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as error:
        print(f"error: cannot listen on port {port}: {error}", file=sys.stderr)
        sys.exit(1)
    for _ in range(workers):
        threading.Thread(target=worker, daemon=True).start()
    server.serve_forever()


main()
