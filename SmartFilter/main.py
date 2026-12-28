"""PoE2 智能物价过滤器入口脚本。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))


def _run_headless(offline: bool) -> int:
    from filter_generator import generate_filter, validate_filter_text
    from market_fetcher import fetch_market_snapshot, load_market_cache
    from models import FilterConfig

    config = FilterConfig.load()
    if offline:
        snapshot = load_market_cache()
        if snapshot is None:
            print("[ERROR] 本地缓存不存在，无法使用 --offline 模式。", file=sys.stderr)
            return 1
        print(f"[INFO] 已加载本地缓存: {snapshot.league} ({snapshot.fetched_at})")
    else:
        snapshot = fetch_market_snapshot(
            league=config.league,
            proxy=config.proxy,
            progress=lambda msg: print(f"[FETCH] {msg}"),
        )

    filter_text, report = generate_filter(config, snapshot)
    out_path = Path(report.output_path) if report.output_path else Path(config.output_dir) / config.output_filename
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(filter_text, encoding="utf-8")

    warnings = validate_filter_text(filter_text, out_path.parent)
    all_warnings = list(dict.fromkeys([*report.warnings, *warnings]))

    print(
        f"[OK] 已生成 {out_path} | 规则数={report.total_rules} | "
        f"保留通货={len(report.kept_currencies)} | 保留暗金底子={len(report.kept_unique_groups)} | "
        f"1 Div = {snapshot.divine_price_ex:.1f} Ex"
    )
    for warn in all_warnings:
        print(f"[WARN] {warn}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PoE2 智能物价过滤器")
    parser.add_argument(
        "--headless-generate",
        action="store_true",
        help="无界面直接拉取物价并生成过滤器文件",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="配合 --headless-generate 使用，仅从本地缓存生成",
    )
    args = parser.parse_args(argv)

    if args.headless_generate:
        return _run_headless(offline=args.offline)

    from gui import run_app

    return run_app()


if __name__ == "__main__":
    raise SystemExit(main())
