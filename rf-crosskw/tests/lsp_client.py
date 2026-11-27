"""Minimal stdio LSP client for driving the RobotCode language server."""

from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LspClient:
    def __init__(self, root: Path = ROOT):
        exe = Path(sys.executable).with_name("robotcode")
        self.proc = subprocess.Popen(
            [str(exe), "--root", str(root), "language-server", "--stdio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=root,
        )
        if self.proc.stdin is None or self.proc.stdout is None:
            raise RuntimeError("language server pipes not available")
        self._stdin, self._stdout = self.proc.stdin, self.proc.stdout
        self._id = 0
        self._responses: dict[int, queue.Queue] = {}
        self.notifications: queue.Queue = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()
        self.request(
            "initialize",
            {
                "processId": None,
                "rootUri": root.as_uri(),
                "workspaceFolders": [{"uri": root.as_uri(), "name": root.name}],
                "capabilities": {
                    "textDocument": {
                        "hover": {"contentFormat": ["markdown", "plaintext"]},
                        "completion": {"completionItem": {"snippetSupport": True}},
                        "signatureHelp": {
                            "signatureInformation": {"parameterInformation": {"labelOffsetSupport": True}}
                        },
                        "publishDiagnostics": {},
                    },
                    "workspace": {"configuration": True, "workspaceFolders": True},
                },
            },
        )
        self.notify("initialized", {})

    def _reader(self):
        out = self._stdout
        while True:
            headers = {}
            while True:
                line = out.readline()
                if not line:
                    return
                line = line.decode().strip()
                if not line:
                    break
                key, _, value = line.partition(":")
                headers[key.lower()] = value.strip()
            msg = json.loads(out.read(int(headers["content-length"])))
            if "id" in msg and "method" in msg:  # server -> client request
                result = (
                    [{} for _ in msg["params"].get("items", [])] if msg["method"] == "workspace/configuration" else None
                )
                self._send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
            elif "id" in msg:
                self._responses.setdefault(msg["id"], queue.Queue()).put(msg)
            else:
                self.notifications.put(msg)

    def _send(self, msg):
        data = json.dumps(msg).encode()
        self._stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
        self._stdin.flush()

    def request(self, method, params, timeout=60):
        self._id += 1
        rid = self._id
        q = self._responses.setdefault(rid, queue.Queue())
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        msg = q.get(timeout=timeout)
        if "error" in msg:
            raise RuntimeError(msg["error"])
        return msg["result"]

    def notify(self, method, params):
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def open(self, path: Path, text: str):
        self.notify(
            "textDocument/didOpen",
            {"textDocument": {"uri": path.as_uri(), "languageId": "robotframework", "version": 1, "text": text}},
        )

    def at(self, method, path: Path, line: int, char: int, **extra):
        return self.request(
            f"textDocument/{method}",
            {"textDocument": {"uri": path.as_uri()}, "position": {"line": line, "character": char}, **extra},
        )

    def diagnostics(self, path: Path, timeout=60) -> list:
        while True:
            msg = self.notifications.get(timeout=timeout)
            if msg.get("method") == "textDocument/publishDiagnostics" and msg["params"]["uri"] == path.as_uri():
                return msg["params"]["diagnostics"]

    def close(self):
        try:
            self.request("shutdown", None, timeout=10)
            self.notify("exit", None)
            self.proc.wait(timeout=10)
        except (RuntimeError, OSError, queue.Empty, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait(timeout=10)
        finally:
            self._stdin.close()
            self._stdout.close()
