"""Line server for the blocking tests: sends exact lines, and logs every line it receives.

Usage: blocking_server.py <spec.json> <received.log>. The spec maps a method to a list of
answers; the n-th request gets the n-th answer (the last one repeats). An answer is a list of
raw lines, in which @ID@ stands for the id of the request, as JSON.
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    with open(sys.argv[1], encoding="utf-8") as handle:
        spec: dict[str, list[list[str]]] = json.load(handle)
    seen: dict[str, int] = {}
    with open(sys.argv[2], "ab", buffering=0) as log:
        for raw in sys.stdin.buffer:
            log.write(raw)
            value = json.loads(raw)
            for message in value if isinstance(value, list) else [value]:
                method = message.get("method")
                if method is None or "id" not in message:
                    continue
                answers = spec.get(method, [['{"jsonrpc":"2.0","id":@ID@,"result":{}}']])
                index = seen.get(method, 0)
                seen[method] = index + 1
                for line in answers[min(index, len(answers) - 1)]:
                    text = line.replace("@ID@", json.dumps(message["id"]))
                    sys.stdout.buffer.write(text.encode("utf-8") + b"\n")
                    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
