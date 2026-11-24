import json, sys, collections, pathlib
for arg in sys.argv[1:]:
    d = pathlib.Path(arg)
    r = json.loads((d / "_support" / "review.json").read_text(encoding="utf-8"))
    print("=" * 70); print(d.name)
    print("  keys:", [k for k in r if k != "pages"], "ocr_available=", r.get("ocr_available"), "primary_err=", str(r.get("primary_reader_error"))[:120])
    print("  document_issues:", r.get("document_issues"))
    agg = collections.Counter(); agree = 0; ocr_pages = []; forced = []; inv = []; noimg = 0
    for p in r["pages"]:
        agg.update(p["issues"]); agree += p["native_readers_agree"]
        if p["ocr"]: ocr_pages.append(p["page"])
        if p.get("forced_ocr"): forced.append(p["page"])
        if p.get("invisible_scan_text"): inv.append(p["page"])
    print("  pages:", len(r["pages"]), "readers_agree:", agree, "issue totals:", dict(agg))
    print("  ocr pages:", ocr_pages[:40], "forced:", forced[:40], "invisible-scan:", inv[:40])
    # show per-page issue kinds compactly
    print("  per-page:", "; ".join(f"{p['page']}:{','.join(f'{k}{v}' for k,v in p['issues'].items()) or '-'}{'' if p['native_readers_agree'] else '!dis'}" for p in r["pages"])[:1500])
    # example issue details
    ex = [i for p in r["pages"] for i in p["issue_details"]][:4]
    for e in ex: print("   e.g.", json.dumps(e, ensure_ascii=False)[:300])
