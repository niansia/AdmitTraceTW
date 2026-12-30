"""產生收件端使用的當年規則：python tools/worker_rules.py

校系代碼、比序和可填範圍取自 submission.active_index，和填寫頁用同一份。
官表、分則或放榜當天的最低級分更新後要重新產生並部署，否則網站與收件端的規則會不一致。
"""

from __future__ import annotations

import json

import minimums
from aggregate import build_model
from common import ROOT
from submission import BOARD_DAYS, HIDDEN_DAYS, IMAGE_DAYS, KEEP_DAYS, OPENS, active_index

OUT = ROOT / "worker/src/rules.js"


def worker_rules(index, floors=None):
    rows = index["rows"]
    # 正式官表核對完成後，items 已經算進各關最低級分，不再需要放榜當天的快速轉錄
    floors = (minimums.load() if floors is None else floors) if index.get("provisional") else {}
    extra = {
        "mins": {c: [[[list(s) for s in steps], int(tie)] for steps, tie in f["rows"]] for c, f in sorted(floors.items()) if not f["none"]},
        "none": sorted(c for c, f in floors.items() if f["none"]),
    }
    return {
        "year": index["year"],
        "format": index["format"],
        "opens": OPENS.isoformat(),
        "keepDays": KEEP_DAYS,
        "imageDays": IMAGE_DAYS,
        "boardDays": BOARD_DAYS,
        "hiddenDays": HIDDEN_DAYS,
        "codes": sorted({key[:6] for key in rows}),
        "items": {k: r["items"] for k, r in sorted(rows.items()) if r.get("items")},
    } | {k: v for k, v in extra.items() if v}


def render(rules):
    body = json.dumps(rules, ensure_ascii=False, separators=(",", ":"))
    return f"// 由 tools/worker_rules.py 產生，不要手動修改。\nexport default {body};\n"


def main():
    model = build_model()
    if not model.get("audit") or model["demo"]:
        raise SystemExit("需要核對過的正式年度官表")
    rules = worker_rules(active_index(model))
    OUT.write_text(render(rules), encoding="utf-8", newline="\n")
    print(
        f"{rules['year']} 學年度：{len(rules['codes'])} 個代碼、"
        f"{len(rules['items'])} 組已核對的比序、"
        f"{len(rules.get('mins', {})) + len(rules.get('none', []))} 個有官方最低級分 → {OUT}"
    )


if __name__ == "__main__":
    main()
