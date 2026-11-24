import json, sys, hashlib, re, collections, pathlib
root = pathlib.Path(sys.argv[1])
for d in sorted(p for p in root.iterdir() if p.is_dir()):
    sj = d / "structure.json"
    if not sj.exists():
        print("NO structure.json", d.name); continue
    idx = json.loads(sj.read_text(encoding="utf-8"))
    md = d / idx["markdown"]["file"]
    raw = md.read_bytes()
    ok_md = hashlib.sha256(raw).hexdigest() == idx["markdown"]["sha256"]
    text = raw.decode("utf-8")
    lines = text.split("\n")
    print("=" * 70)
    print(d.name)
    print(f"  schema={idx.get('schema_version')} md_bytes={len(raw)} md_lines={len(lines)} md_hash_ok={ok_md}")
    if "pages" in idx:
        st = collections.Counter(p.get("text_status") for p in idx["pages"])
        labels = sum(1 for p in idx["pages"] if p.get("printed_label"))
        print(f"  pages={len(idx['pages'])} statuses={dict(st)} printed_labels={labels}")
        print(f"  sections={len(idx['sections'])} objects={collections.Counter(o['kind'] for o in idx['objects'])} outline={len(idx['pdf_outline'])}")
    else:
        print(f"  sections={len(idx.get('sections', []))} keys={list(idx)}")
    # content stats
    spans = text.count('<span dir="auto">'); strong = text.count("<strong>")
    ents = collections.Counter(re.findall(r"&#?\w+;", text))
    hard = sum(1 for l in lines if l.endswith("  "))
    heads = collections.Counter(re.match(r"#+", l).group(0) for l in lines if re.match(r"#+ ", l))
    fn_refs = len(re.findall(r"\[\^[^\]]+\](?!:)", text)); fn_defs = len(re.findall(r"^\[\^[^\]]+\]:", text, re.M))
    print(f"  spans={spans} strong={strong} hardbreak_lines={hard} headings={dict(heads)} fn_refs={fn_refs} fn_defs={fn_defs}")
    print(f"  entities(top)={ents.most_common(8)}")
    bad = {"FFFD": text.count("�"), "NUL": text.count("\x00"), "cid": text.count("(cid:"),
           "PUA": len(re.findall(r"[-]", text)), "ArabicIndicDigits": len(re.findall(r"[٠-٩۰-۹]", text)),
           "PresForms": len(re.findall(r"[ﭐ-﷏ﷰ-﷿ﹰ-ﻼ]", text)), "bidi_ctrl": len(re.findall(r"[‎‏‪-‮⁦-⁩؜]", text)),
           "persian_yeh_keheh": len(re.findall(r"[یکھ]", text)), "tatweel": text.count("ـ")}
    print(f"  suspicious={bad}")
    print(f"  first lines: {lines[:3]}")
