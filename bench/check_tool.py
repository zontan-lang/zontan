import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

import harness

CHECK_TOOL = {
    "name": "check",
    "description": "Run the language's checker on a draft of the whole solution file and return its report. "
                   "It does not run any tests.",
    "inputSchema": {
        "type": "object",
        "properties": {"code": {"type": "string", "description": "the complete file"}},
        "required": ["code"],
    },
}
PROJECT_CHECK_TOOL = {
    "name": "check",
    "description": "Run the language's checker on every file of the project in the current directory and return "
                   "its report. It does not run any tests.",
    "inputSchema": {"type": "object", "properties": {}},
}
DOC_TOOL = {
    "name": "doc",
    "description": "Print Zontan documentation: runs `zontan doc <topic>`. With no topic it lists the topics.",
    "inputSchema": {
        "type": "object",
        "properties": {"topic": {"type": "string", "description": "a topic name; empty for the list"}},
    },
}
METHOD_NOT_FOUND = -32601


class CheckServer:
    def __init__(self, language, task: Path, log: Path, project: Optional[Path] = None,
                 doc_log: Optional[Path] = None):
        self.language = language
        self.task = task
        self.log = log
        self.project = project
        self.doc_log = doc_log

    def respond(self, request: dict) -> dict:
        method = request.get("method")
        params = request.get("params") or {}
        if method == "initialize":
            return {"result": {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                               "capabilities": {"tools": {}},
                               "serverInfo": {"name": "checker", "version": "1"}}}
        if method == "ping":
            return {"result": {}}
        if method == "tools/list":
            tools = [PROJECT_CHECK_TOOL if self.project else CHECK_TOOL]
            return {"result": {"tools": tools + [DOC_TOOL] if self.doc_log else tools}}
        if method == "tools/call" and params.get("name") == "check":
            return {"result": self.check(params.get("arguments", {}).get("code", ""))}
        if method == "tools/call" and params.get("name") == "doc" and self.doc_log:
            return {"result": self.doc(params.get("arguments", {}).get("topic", ""))}
        return {"error": {"code": METHOD_NOT_FOUND, "message": f"unknown method {method}"}}

    def check(self, code: str) -> dict:
        if harness.is_understand(self.task):
            clean, report = self.language.check_workspace(self.project)
        elif self.project:
            clean, report = harness.check_project(self.language, self.project)
        else:
            clean, report = harness.check_draft(self.language, self.task, code)
        with self.log.open("a") as sink:
            sink.write(json.dumps({"clean": clean, "report": report}) + "\n")
        return {"content": [{"type": "text", "text": report}], "isError": False}

    def doc(self, topic: str) -> dict:
        with self.doc_log.open("a") as sink:
            sink.write(json.dumps({"topic": topic.strip()}) + "\n")
        try:
            command = self.doc_command(topic.split())
        except ValueError as refusal:
            return {"content": [{"type": "text", "text": str(refusal)}], "isError": True}
        result = subprocess.run([str(part) for part in command], cwd=self.project, capture_output=True, text=True)
        text = result.stdout if result.returncode == 0 else result.stdout + result.stderr
        return {"content": [{"type": "text", "text": text}], "isError": result.returncode != 0}

    def doc_command(self, words: list) -> list:
        if harness.is_understand(self.task):
            return self.language.doc_command(words, self.project)
        return [harness.ZONTAN_BIN, "doc", *words]

    def serve(self, lines, out) -> None:
        for line in lines:
            if not line.strip():
                continue
            request = json.loads(line)
            if "id" not in request:
                continue
            reply = {"jsonrpc": "2.0", "id": request["id"], **self.respond(request)}
            out.write(json.dumps(reply) + "\n")
            out.flush()


def main(argv: list) -> None:
    doc_log = None
    if argv[:1] == ["--doc-log"]:
        doc_log = Path(argv[1])
        argv = argv[2:]
    doc_files = argv[:1] == ["--doc-files"]
    if doc_files:
        argv = argv[1:]
    language_name, task, log, *project = argv
    language = harness.language_for(harness.LANGUAGES[language_name], Path(task), doc_files)
    server = CheckServer(language, Path(task), Path(log),
                         Path(project[0]) if project else None, doc_log)
    server.serve(sys.stdin, sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1:])
