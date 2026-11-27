"""Stand-in for fish-speech ``tools/api_server.py`` used by the tests (no GPU, no weights).

Same CLI flags as the real server; speaks msgpack on POST /v1/tts like the real one and
answers GET /v1/health with {"status": "ok"} only after the simulated model load.

Text triggers: "OOM!" (CUDA OOM line in the log + HTTP 500, like the real server),
"CRASH!" (process dies mid-request), "BADREQ!" (HTTP 400), "SLOW!" (3 s delay).
Env: FAKE_LOAD_DELAY (s), FAKE_LOAD_FAIL=oom|crash, FAKE_RECORD=<jsonl path>.
"""

import argparse
import hashlib
import json
import math
import os
import struct
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ormsgpack


def make_wav(seconds: float, rate: int = 44100, seed: int = 0) -> bytes:
    n = max(1, int(seconds * rate))
    freq = 180 + (seed % 200)
    frames = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / rate))) for i in range(n))
    header = b"RIFF" + struct.pack("<I", 36 + len(frames)) + b"WAVE"
    header += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    header += b"data" + struct.pack("<I", len(frames))
    return header + frames


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--listen", default="127.0.0.1:8080")
    p.add_argument("--llama-checkpoint-path", required=True)
    p.add_argument("--decoder-checkpoint-path")
    p.add_argument("--device", default="cuda")
    p.add_argument("--max-text-length", type=int, default=0)
    p.add_argument("--half", action="store_true")
    args, _unknown = p.parse_known_args()
    print("fake api_server: loading %s on %s" % (args.llama_checkpoint_path, args.device), flush=True)
    fail = os.environ.get("FAKE_LOAD_FAIL")
    if fail == "oom":
        print("torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB", flush=True)
        sys.exit(1)
    if fail == "crash":
        print("RuntimeError: checkpoint is corrupt", flush=True)
        sys.exit(2)
    time.sleep(float(os.environ.get("FAKE_LOAD_DELAY", "0")))
    record = os.environ.get("FAKE_RECORD")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/v1/health":
                return self._send(200, {"status": "ok"})
            self._send(404, {"detail": "not found"})

        def do_POST(self):
            if self.path != "/v1/tts":
                return self._send(404, {"detail": "not found"})
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.headers.get("Content-Type") != "application/msgpack":
                return self._send(415, {"detail": "expected application/msgpack"})
            req = ormsgpack.unpackb(raw)
            text = req.get("text", "")
            if record:
                rec = dict(req)
                rec["references"] = [{"audio_len": len(r["audio"]), "audio_sha": hashlib.sha256(r["audio"]).hexdigest()[:12],
                                      "audio_type": type(r["audio"]).__name__, "text": r["text"]}
                                     for r in req.get("references") or []]
                with open(record, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if args.max_text_length and len(text) > args.max_text_length:
                return self._send(400, {"detail": "Text is too long, max length is %d" % args.max_text_length})
            if req.get("format") not in ("wav", "pcm", "mp3", "opus"):
                return self._send(422, {"detail": "format must be wav|pcm|mp3|opus"})
            if "CRASH!" in text:
                print("Segmentation fault (core dumped)", flush=True)
                os._exit(3)
            if "OOM!" in text:
                print("ERROR Error in TTS generation: torch.OutOfMemoryError: CUDA out of memory.", flush=True)
                return self._send(500, {"detail": "Failed to generate speech"})
            if "BADREQ!" in text:
                return self._send(400, {"detail": "invalid speaker tag"})
            if "SLOW!" in text:
                time.sleep(3)
            secs = 0.4 + 0.05 * len(text)
            self._send(200, make_wav(secs, seed=int(req.get("seed") or 0)), "audio/wav")

    host, port = args.listen.rsplit(":", 1)
    srv = ThreadingHTTPServer((host, int(port)), H)
    print("Startup done, listening server at http://%s" % args.listen, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
