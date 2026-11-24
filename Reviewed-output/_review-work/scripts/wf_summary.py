import json, sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
res = data["result"]
print("top keys:", list(data), "| result keys:", list(res))
for k, v in res.items():
    if k != "fidelity":
        print(f"\n=== result.{k}: type={type(v).__name__}", (list(v)[:20] if isinstance(v, dict) else (len(v) if isinstance(v, list) else str(v)[:300])))
for b in res["fidelity"]:
    print("\n" + "=" * 80)
    print("bundle:", b.get("bundle"), "| accuracy:", b.get("accuracy"), "| ready:", b.get("ready"), "| keys:", list(b))
    for key in ("confirmed", "refuted", "uncertain"):
        items = b.get(key) or []
        types = {}
        for it in items:
            types[it.get("type")] = types.get(it.get("type"), 0) + 1
        print(f"  {key}: {len(items)} {types}")
    pages = b.get("pages") or []
    tot = {}
    for p in pages:
        for t, n in (p.get("error_counts") or {}).items():
            tot[t] = tot.get(t, 0) + n
    print("  pages:", [(p.get("page"), p.get("source_kind"), p.get("printed_words_estimate")) for p in pages])
    print("  error totals:", {k: v for k, v in tot.items() if v})
