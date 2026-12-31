#!/usr/bin/env python3
"""Triple-format VOD source subscription builder.

Upstream pool: hafrey1/LunaTV-config jin18.json (non-adult curated tier,
hourly health-checked upstream). This script re-tests every source with a
real search (ac=videolist&wd=...) and only keeps sources that return
code=1, a non-empty list and at least one vod_play_url.

Outputs (repo root):
  libretv.json  LibreTV-SourceList: {name, version, exportedAt,
                sources: [{name, url}]}            -- all healthy sources
  ouonnki.json  OuonnkiTV array: [{id, name, url, detailUrl, timeout,
                isEnabled}]                        -- 15 fastest healthy
  tvbox.json    TVBox config: {sites: [{key, name, type: 1, api,
                searchable, quickSearch, filterable}]}
                                                   -- all healthy sources
  report.json   per-source health detail for debugging

Stdlib only. Inspired by smallmain/moontv-aggr-config (MIT) aggregation +
health-check approach, Yesbaiwan/OuonnkiTV-Source output shape and
erxuw196/libretv-sources search test.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPSTREAM = "https://raw.githubusercontent.com/hafrey1/LunaTV-config/main/jin18.json"
# 手动添加的候选源（上游 jin18 之外，同样走搜索测活，测活不过不进产物）
MANUAL_SOURCES = (
    {
        "key": "huya",
        "name": "虎牙资源",
        "url": "https://www.huyaapi.com/api.php/provide/vod",
        "detail": "",
        # 2026-12-31 Yellow 批准加入；来源 new-sources-2026-12-31.md 实测
        # （库 121,321、44 分类、搜索首条准确；播放域名测试出口未验证）
        "manual_note": "2026-12-31 手动添加，Yellow 批准",
    },
)
KEYWORDS = ("庆余年", "斗罗")
TIMEOUT = 8.0
MIN_HEALTHY = 8
OUONNKI_LIMIT = 15
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/135.0 Safari/537.36")


def fetch_json(url: str, timeout: float = 20.0):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def clean_name(name: str) -> str:
    name = re.sub(r"[🎬🔞\s\-_]+", " ", name or "").strip()
    return name or "未命名源"


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "source"


def test_source(src: dict) -> dict:
    """Real search test; second keyword only if first returns no results."""
    result = {**src, "ok": False, "latency_ms": None, "hits": 0, "reason": ""}
    for kw in KEYWORDS:
        sep = "&" if "?" in src["url"] else "?"
        target = f"{src['url']}{sep}ac=videolist&wd={urllib.parse.quote(kw)}"
        start = time.perf_counter()
        try:
            data = fetch_json(target, timeout=TIMEOUT)
        except Exception as exc:  # network / non-JSON / timeout
            result["reason"] = f"{type(exc).__name__}: {exc}"[:160]
            return result
        result["latency_ms"] = round((time.perf_counter() - start) * 1000)
        if data.get("code") != 1:
            result["reason"] = f"code={data.get('code')}"
            return result
        items = data.get("list") or []
        if not items:
            result["reason"] = f"搜索「{kw}」无结果"
            continue
        if not any(isinstance(it, dict) and it.get("vod_play_url") for it in items):
            result["reason"] = "缺 vod_play_url"
            return result
        result.update(ok=True, hits=len(items), reason=f"搜索「{kw}」命中")
        return result
    return result


def main() -> int:
    upstream = fetch_json(UPSTREAM)
    api_site = upstream.get("api_site") or {}
    candidates, seen = [], set()
    for key, site in api_site.items():
        url = (site.get("api") or "").strip().rstrip("/")
        if not re.match(r"https?://", url):
            continue
        parsed = urllib.parse.urlsplit(url)
        dedupe = f"{parsed.hostname}{parsed.path.rstrip('/')}"
        if dedupe in seen:
            continue
        seen.add(dedupe)
        candidates.append({
            "key": key,
            "name": clean_name(site.get("name") or key),
            "url": url,
            "detail": (site.get("detail") or "").strip(),
        })
    upstream_count = len(candidates)
    for src in MANUAL_SOURCES:
        url = src["url"].strip().rstrip("/")
        parsed = urllib.parse.urlsplit(url)
        dedupe = f"{parsed.hostname}{parsed.path.rstrip('/')}"
        if dedupe in seen:
            continue
        seen.add(dedupe)
        candidates.append({**src, "url": url})
    print(f"上游 jin18 候选 {upstream_count} 个 + 手动 {len(candidates) - upstream_count} 个"
          f" = {len(candidates)} 个，开始实测…")

    with ThreadPoolExecutor(max_workers=12) as pool:
        tested = list(pool.map(test_source, candidates))
    healthy = sorted((t for t in tested if t["ok"]),
                     key=lambda t: t["latency_ms"] if t["latency_ms"] is not None else 1 << 30)
    print(f"健康 {len(healthy)}/{len(candidates)}")
    for t in tested:
        mark = "OK " if t["ok"] else "FAIL"
        print(f"  [{mark}] {t['name']} {t['latency_ms']}ms hits={t['hits']} {t['reason']}")

    if len(healthy) < MIN_HEALTHY and (ROOT / "libretv.json").exists():
        print(f"健康源少于 {MIN_HEALTHY}，保留旧产物不覆盖", file=sys.stderr)
        return 1

    now = datetime.now(timezone.utc)
    libretv = {
        "name": "LibreTV 源清单（自建双格式管线）",
        "version": now.strftime("%Y.%m.%d"),
        "exportedAt": now.strftime("%Y-%m-%d"),
        "sources": [{"name": t["name"], "url": t["url"]} for t in healthy],
    }
    ouonnki, used_ids = [], set()
    for t in healthy[:OUONNKI_LIMIT]:
        host = urllib.parse.urlsplit(t["detail"] or t["url"]).hostname or t["key"]
        sid = slugify(host)
        base, n = sid, 2
        while sid in used_ids:
            sid, n = f"{base}-{n}", n + 1
        used_ids.add(sid)
        ouonnki.append({
            "id": sid,
            "name": t["name"],
            "url": t["url"],
            "detailUrl": t["url"],  # Yesbaiwan proven shape: detailUrl = api
            "timeout": 5000,
            "isEnabled": True,
        })
    tvbox_sites, used_keys = [], set()
    for t in healthy:
        host = urllib.parse.urlsplit(t["detail"] or t["url"]).hostname or t["key"]
        key = slugify(host)
        base, n = key, 2
        while key in used_keys:
            key, n = f"{base}-{n}", n + 1
        used_keys.add(key)
        tvbox_sites.append({
            "key": key,
            "name": t["name"],
            "type": 1,
            "api": t["url"],
            "searchable": 1,
            "quickSearch": 1,
            "filterable": 1,
        })
    tvbox = {"sites": tvbox_sites}
    report = {
        "generatedAt": now.isoformat(),
        "upstream": UPSTREAM,
        "candidates": len(candidates),
        "upstream_candidates": upstream_count,
        "manual_candidates": len(candidates) - upstream_count,
        "healthy": len(healthy),
        "sources": [{k: t[k] for k in ("name", "url", "ok", "latency_ms", "hits", "reason")}
                    for t in tested],
    }
    for filename, payload in (("libretv.json", libretv),
                              ("ouonnki.json", ouonnki),
                              ("tvbox.json", tvbox),
                              ("report.json", report)):
        (ROOT / filename).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已写 {filename}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
