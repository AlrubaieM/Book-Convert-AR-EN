import sys, json, hashlib
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
RO = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\Reviewed-output")
for b in sorted(p for p in RO.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
    sj = b / "structure.json"
    if not sj.exists():
        print("==", b.name, "no structure.json yet"); continue
    raw_s = sj.read_bytes()
    s = json.loads(raw_s.decode("utf-8"))
    md = b / s["markdown"]["file"]
    raw = md.read_bytes()
    lf = raw.replace(b"\r\n", b"\n")
    print("==", b.name, "| schema", s.get("schema_version"), "| md CRLF:", raw.count(b"\r\n"), "| json CRLF:", raw_s.count(b"\r\n"),
          "| sha now:", hashlib.sha256(raw).hexdigest() == s["markdown"]["sha256"],
          "| sha after LF:", hashlib.sha256(lf).hexdigest() == s["markdown"]["sha256"],
          "| keys:", list(s)[:12])
