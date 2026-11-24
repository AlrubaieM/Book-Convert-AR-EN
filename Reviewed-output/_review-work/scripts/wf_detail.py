import json, sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
res = data["result"]
part = sys.argv[2]
if part == "fid":
    for b in res["fidelity"]:
        print("\n" + "=" * 70, b["bundle"], b["accuracy"], b["ready"])
        print("SUMMARY:", b["summary"])
        print("SYSTEMIC:", json.dumps(b.get("systemic"), ensure_ascii=False)[:3000])
        print("SYSTEMIC_CHECKS:", json.dumps(b.get("systemic_checks"), ensure_ascii=False)[:3000])
elif part == "conf":
    name = sys.argv[3]
    for b in res["fidelity"]:
        if b["bundle"] != name:
            continue
        for it in b["confirmed"]:
            print(f"- p{it.get('page')} {it.get('type')} L{it.get('md_line')}: MD «{it.get('md_text')}» | PRINT «{it.get('printed_text')}» | {it.get('explanation')[:260]}")
elif part == "text":
    print(json.dumps(res["text"], ensure_ascii=False, indent=1)[:int(sys.argv[3]) if len(sys.argv) > 3 else 20000])
elif part == "json":
    print(json.dumps(res["json"], ensure_ascii=False, indent=1)[:int(sys.argv[3]) if len(sys.argv) > 3 else 20000])
