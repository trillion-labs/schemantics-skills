"""Stub for `claude -p` in the end-to-end test: makes the change the real agent would, prints stream-json."""

import json
import subprocess
import sys

prompt = sys.stdin.read()
cmd = [
    "schemantics",
    "change",
    "insert-in-line",
    "--line",
    "HV4750.01",
    "--after",
    "HV4750.01",
    "--class",
    "BallValve",
    "--tag",
    "V-120",
]
print(
    json.dumps(
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"command": " ".join(cmd)}}]}}
    ),
    flush=True,
)
r = subprocess.run(cmd, capture_output=True, text=True)
if r.returncode:
    print(r.stdout + r.stderr, file=sys.stderr)
    sys.exit(1)
print(
    json.dumps({"type": "result", "result": "Added ball valve V-120 after HV4750.01 on 123/A93 (unsaved)."}), flush=True
)
