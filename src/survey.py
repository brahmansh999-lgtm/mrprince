"""Survey PDF OCG layers: per-layer counts of lines/curves/rects per sheet."""
import sys, collections, fitz
for fn in sys.argv[1:]:
    doc = fitz.open(fn)
    pg = doc[0]
    print("=" * 70, "\n", fn, "page", pg.rect, "rotation", pg.rotation)
    print("OCGs:", sorted({v['name'] for v in doc.get_ocgs().values()}))
    cnt = collections.defaultdict(collections.Counter)
    for d in pg.get_drawings():
        lay = d.get("layer") or "<none>"
        for it in d["items"]:
            cnt[lay][it[0]] += 1
        cnt[lay]["paths"] += 1
    for lay, c in sorted(cnt.items()):
        print(f"  {lay:28s} paths={c['paths']:6d} l={c['l']:6d} c={c['c']:6d} re={c['re']:4d} qu={c['qu']:4d}")
    # text per layer? text spans have no layer in get_text; just count
    words = pg.get_text("words")
    print("  words:", len(words))
