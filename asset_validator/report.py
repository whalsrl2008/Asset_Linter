"""CSV reports: one summary row per asset, one detail row per check. UTF-8 with BOM so Excel reads Korean."""

import csv
import datetime
import os

from .validate import GROUPS

VERDICT_LABELS = {"FAIL": "불합격 항목", "WARN": "경고 항목", "SCORE": "점수", "INFO": "기록", "PENDING": "미측정"}
STATUS_LABELS = {"fail": "불합격", "warn": "경고", "ok": "통과", "info": "기록", "score": "점수", "pending": "미측정"}


def verdict_text(result, preset):
    if result.error:
        return "오류"
    if result.passed:
        return "합격" if preset.get("pass_score") is not None else "합격(점수 기준 미정)"
    return "불합격"


def summary_rows(results, preset):
    head = ["카테고리", "상품ID", "이름", "판정", "점수", "불합격 수", "경고 수", "불합격 항목", "경고 항목", "삼각형",
            "소요(초)", "오류", "폴더"]
    rows = [head]
    for r in results:
        rows.append([r.category, r.product_id, r.name, verdict_text(r, preset),
                     "" if r.score is None else f"{r.score:.1f}", len(r.fails), len(r.warns),
                     " / ".join(c.label for c in r.fails), " / ".join(c.label for c in r.warns), r.triangles,
                     f"{r.seconds:.1f}", r.error, r.folder])
    return rows


def detail_rows(results):
    head = ["상품ID", "이름", "그룹", "항목", "키", "측정값", "기준", "항목 종류", "결과", "점수", "배점", "비고"]
    rows = [head]
    for r in results:
        for c in r.checks:
            rows.append([r.product_id, r.name, GROUPS.get(c.group, c.group), c.label, c.key, c.value, c.limit,
                         VERDICT_LABELS.get(c.verdict, c.verdict), STATUS_LABELS.get(c.status, c.status),
                         "" if c.points is None else f"{c.points:.2f}",
                         "" if c.max_points is None else f"{c.max_points:g}", c.note])
    return rows


def write(results, preset, path):
    """Write `<path>` (summary) and `<path minus .csv>_details.csv`. Returns both paths."""
    if not path.lower().endswith(".csv"):
        path += ".csv"
    details = path[:-4] + "_details.csv"
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    preset_note = preset.get("path") or "기본값"
    for target, rows in ((path, summary_rows(results, preset)), (details, detail_rows(results))):
        with open(target, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow([f"Asset Validator · {stamp} · 프리셋 {preset_note} · 합격 점수 "
                        f"{preset.get('pass_score') if preset.get('pass_score') is not None else '미정'}"])
            w.writerows(rows)
    return path, details


def default_name(root):
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    return os.path.join(root, f"asset_validator_{stamp}.csv")
