#!/usr/bin/env python3
"""Generate visual PoE2 passive tree guides & annotations directly from PoB builds.

Three modes:
  1. render   : Render a standalone dark-theme passive tree guide + annotation panel (no screenshot needed).
  2. diff     : Visually compare two PoB builds (base vs target) with red removals, green additions, and optional DPS delta.
  3. annotate : Align PoB coordinates onto an in-game passive tree screenshot and draw red/green respec callouts.

Requires Pillow (`pip install pillow`). Mode `annotate` also uses numpy (`pip install numpy`).

Examples:
  python tools/render_tree_guide.py render build.txt -o tree_guide.png --title "My Build"
  python tools/render_tree_guide.py diff base.xml target.xml -o respec_guide.png --focus-changes --calc-dps
  python tools/render_tree_guide.py annotate base.xml --screenshot tree.jpg --remove 48006,44424 --add 25711,9020 -o annotated.png
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pob_cli import load_xml  # noqa: E402

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError as exc:
    raise SystemExit("Pillow is required. Install with: pip install pillow") from exc


POB_DIR = Path(os.environ.get("POB2_DIR") or (REPO_ROOT / "PathOfBuilding-PoE2"))

# Palette (in-game inspired dark high-contrast)
BG = (11, 13, 18)
PANEL_BG = (16, 20, 28)
PANEL_BORDER = (58, 66, 82)
UNALLOC_LINE = (42, 48, 60)
UNALLOC_NODE = (58, 64, 78)
MAIN_COLOR = (242, 198, 102)       # Gold (shared main tree)
WS1_COLOR = (232, 86, 86)          # Red (Weapon Set 1)
WS2_COLOR = (72, 205, 165)         # Teal/Green (Weapon Set 2)
WS3_COLOR = (116, 152, 248)        # Blue (Weapon Set 3)
ADD_COLOR = (52, 238, 122)         # Bright Green (recommended add)
REM_COLOR = (255, 70, 70)          # Bright Red (recommended remove)
ACCENT_YELLOW = (255, 214, 72)
TEXT_MAIN = (238, 241, 246)
TEXT_SUB = (168, 178, 196)
TEXT_MUTED = (120, 130, 148)


def _find_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\msyhbd.ttc",
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        ]
    )
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except OSError:
                continue
    return ImageFont.load_default()


def parse_build_spec(xml_text: str) -> dict[str, Any]:
    root = ET.fromstring(xml_text)
    build_el = root.find("./Build")
    spec_el = root.find("./Tree/Spec")
    if spec_el is None:
        raise ValueError("PoB XML does not contain <Tree><Spec>.")

    def _id_set(raw: str | None) -> set[int]:
        if not raw:
            return set()
        return {int(x.strip()) for x in raw.split(",") if x.strip().isdigit()}

    all_nodes = _id_set(spec_el.attrib.get("nodes"))
    ws: dict[int, set[int]] = {}
    for idx in (1, 2, 3):
        el = spec_el.find(f"WeaponSet{idx}")
        ws[idx] = _id_set(el.attrib.get("nodes")) if el is not None else set()

    pure_main = all_nodes - ws[1] - ws[2] - ws[3]
    return {
        "className": build_el.attrib.get("className", "") if build_el is not None else "",
        "ascendClassName": build_el.attrib.get("ascendClassName", "") if build_el is not None else "",
        "level": int(build_el.attrib.get("level", "0")) if build_el is not None else 0,
        "treeVersion": spec_el.attrib.get("treeVersion", "1_0"),
        "all_nodes": all_nodes,
        "pure_main": pure_main,
        "ws": ws,
    }


def load_tree_graph(tree_version: str) -> dict[int, dict[str, Any]]:
    tree_json = POB_DIR / "TreeData" / tree_version / "tree.json"
    if not tree_json.is_file():
        # Fallback to latest available TreeData/*/tree.json
        cands = sorted((POB_DIR / "TreeData").glob("*/tree.json"))
        if not cands:
            raise FileNotFoundError(f"No TreeData/*/tree.json found under {POB_DIR}")
        tree_json = cands[-1]

    raw = json.loads(tree_json.read_text(encoding="utf-8"))
    groups = raw["groups"]
    radii = raw["constants"]["orbitRadii"]
    spo = raw["constants"]["skillsPerOrbit"]

    nodes: dict[int, dict[str, Any]] = {}
    for k, v in raw["nodes"].items():
        if not k.isdigit():
            continue
        nid = int(k)
        g_id = v.get("group")
        if g_id is None or not (1 <= g_id <= len(groups)):
            continue
        grp = groups[g_id - 1]
        orbit = int(v.get("orbit", 0))
        oi = int(v.get("orbitIndex", 0))
        r = radii[orbit] if 0 <= orbit < len(radii) else 0
        count = spo[orbit] if 0 <= orbit < len(spo) else 1
        ang = 2.0 * math.pi * oi / max(count, 1)
        x = grp["x"] + r * math.sin(ang)
        y = grp["y"] - r * math.cos(ang)

        ntype = "Normal"
        if v.get("isKeystone"):
            ntype = "Keystone"
        elif v.get("isNotable"):
            ntype = "Notable"
        elif v.get("isJewelSocket"):
            ntype = "Jewel"
        elif v.get("classStartIndex") is not None:
            ntype = "ClassStart"

        conns = [int(c["id"]) for c in (v.get("connections") or []) if "id" in c]
        nodes[nid] = {
            "id": nid,
            "name": v.get("name", f"Node {nid}"),
            "type": ntype,
            "x": x,
            "y": y,
            "asc": v.get("ascendancyName"),
            "stats": v.get("stats") or [],
            "linked": conns,
        }

    # Symmetrize adjacency
    for nid, n in list(nodes.items()):
        for lid in list(n["linked"]):
            if lid in nodes and nid not in nodes[lid]["linked"]:
                nodes[lid]["linked"].append(nid)
    return nodes


def _load_labels(path: str | None) -> dict[str, str]:
    if not path:
        return {}
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.is_file() else {}


def _display_name(node: dict[str, Any], labels: dict[str, str]) -> str:
    return labels.get(str(node["id"])) or labels.get(node["name"]) or node["name"]


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        if draw.textbbox((0, 0), cand, font=font)[2] <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines or [""]


def _draw_node_circle(draw: ImageDraw.ImageDraw, cx: float, cy: float, ntype: str, fill: tuple, outline: tuple, scale_mult: float = 1.0) -> None:
    base_r = {"Keystone": 12, "Notable": 9, "Jewel": 9, "ClassStart": 8, "Normal": 5}.get(ntype, 5)
    r = max(3, int(base_r * scale_mult))
    w = 3 if ntype in ("Keystone", "Notable", "Jewel") else 2
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=outline, width=w)


def _draw_cross(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: tuple, width: int = 4) -> None:
    d = r * 0.68
    draw.line([cx - d, cy - d, cx + d, cy + d], fill=color, width=width)
    draw.line([cx - d, cy + d, cx + d, cy - d], fill=color, width=width)


def _draw_box_label(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    lines: list[str],
    border: tuple,
    font: Any,
    bounds: tuple[int, int],
    bg: tuple = (15, 19, 27, 232),
) -> tuple[int, int, int, int]:
    W, H = bounds
    px, py = 10, 7
    hs, max_w = [], 0
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font)
        max_w = max(max_w, bb[2] - bb[0])
        hs.append(bb[3] - bb[1] + 4)
    bw, bh = max_w + px * 2, sum(hs) + py * 2 - 4
    x = max(8, min(W - bw - 8, int(x)))
    y = max(8, min(H - bh - 8, int(y)))
    draw.rounded_rectangle([x, y, x + bw, y + bh], radius=8, fill=bg, outline=border, width=3)
    cy = y + py
    for ln, lh in zip(lines, hs):
        draw.text((x + px, cy), ln, font=font, fill=TEXT_MAIN)
        cy += lh
    return (x, y, x + bw, y + bh)


def _try_calc_diff(base_src: str, target_src: str) -> dict[str, Any] | None:
    try:
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "pob_cli.py"), "diff", base_src, target_src],
            capture_output=True,
            text=True,
            timeout=60,
            encoding="utf-8",
        )
        if proc.returncode == 0:
            return json.loads(proc.stdout)
    except Exception:
        pass
    return None


def _render_canvas(
    nodes: dict[int, dict[str, Any]],
    spec: dict[str, Any],
    output_path: Path,
    title: str,
    labels: dict[str, str],
    remove_ids: set[int] | None = None,
    add_ids: set[int] | None = None,
    focus_ids: set[int] | None = None,
    subtitle: str = "",
    extra_notes: list[str] | None = None,
    size: tuple[int, int] = (2000, 1180),
) -> None:
    remove_ids = remove_ids or set()
    add_ids = add_ids or set()
    W, H = size
    PANEL_W = 540
    MAP_W = W - PANEL_W
    PAD = 56

    non_asc = {nid: n for nid, n in nodes.items() if not n.get("asc")}
    ref_ids = focus_ids if (focus_ids and len(focus_ids) > 0) else (spec["all_nodes"] | remove_ids | add_ids)
    ref_pts = [non_asc[nid] for nid in ref_ids if nid in non_asc]
    if not ref_pts:
        raise ValueError("No valid non-ascendancy passive nodes to render.")

    min_x = min(n["x"] for n in ref_pts)
    max_x = max(n["x"] for n in ref_pts)
    min_y = min(n["y"] for n in ref_pts)
    max_y = max(n["y"] for n in ref_pts)
    span_x = max(max_x - min_x, 1200.0)
    span_y = max(max_y - min_y, 1200.0)
    margin = 0.14 if focus_ids else 0.08
    min_x -= span_x * margin
    max_x += span_x * margin
    min_y -= span_y * margin
    max_y += span_y * margin

    scale = min((MAP_W - PAD * 2) / (max_x - min_x), (H - PAD * 2) / (max_y - min_y))
    cx_world = (min_x + max_x) / 2.0
    cy_world = (min_y + max_y) / 2.0

    def to_px(x: float, y: float) -> tuple[float, float]:
        return (MAP_W / 2.0 + (x - cx_world) * scale, H / 2.0 + (y - cy_world) * scale)

    im = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(im)

    # 1. Background unallocated web inside viewport
    in_view: set[int] = set()
    for nid, n in non_asc.items():
        px, py = to_px(n["x"], n["y"])
        if -40 <= px <= MAP_W + 40 and -40 <= py <= H + 40:
            in_view.add(nid)

    seen_bg = set()
    for nid in in_view:
        n1 = non_asc[nid]
        p1 = to_px(n1["x"], n1["y"])
        for lid in n1["linked"]:
            if lid in in_view:
                e = (min(nid, lid), max(nid, lid))
                if e not in seen_bg:
                    seen_bg.add(e)
                    draw.line([p1, to_px(non_asc[lid]["x"], non_asc[lid]["y"])], fill=UNALLOC_LINE, width=2)
    for nid in in_view:
        n = non_asc[nid]
        px, py = to_px(n["x"], n["y"])
        r = 5 if n["type"] in ("Notable", "Keystone", "Jewel") else 3
        draw.ellipse([px - r, py - r, px + r, py + r], fill=UNALLOC_NODE)

    # Helper to draw an allocated edge set
    all_draw = spec["all_nodes"] | remove_ids | add_ids
    def node_color(nid: int) -> tuple:
        if nid in add_ids:
            return ADD_COLOR
        if nid in remove_ids:
            return REM_COLOR
        if nid in spec["ws"][1]:
            return WS1_COLOR
        if nid in spec["ws"][2]:
            return WS2_COLOR
        if nid in spec["ws"][3]:
            return WS3_COLOR
        return MAIN_COLOR

    # 2. Allocated edges
    seen_e = set()
    for nid in all_draw:
        if nid not in non_asc:
            continue
        n1 = non_asc[nid]
        p1 = to_px(n1["x"], n1["y"])
        for lid in n1["linked"]:
            if lid in all_draw and lid in non_asc:
                e = (min(nid, lid), max(nid, lid))
                if e in seen_e:
                    continue
                seen_e.add(e)
                p2 = to_px(non_asc[lid]["x"], non_asc[lid]["y"])
                if nid in add_ids or lid in add_ids:
                    col, w = ADD_COLOR, 6
                elif nid in remove_ids or lid in remove_ids:
                    col, w = REM_COLOR, 5
                elif nid in spec["ws"][1] or lid in spec["ws"][1]:
                    col, w = WS1_COLOR, 4
                elif nid in spec["ws"][2] or lid in spec["ws"][2]:
                    col, w = WS2_COLOR, 4
                elif nid in spec["ws"][3] or lid in spec["ws"][3]:
                    col, w = WS3_COLOR, 4
                else:
                    col, w = MAIN_COLOR, 4
                draw.line([p1, p2], fill=col, width=w)

    # 3. Allocated nodes
    mult = 1.25 if focus_ids else 1.0
    for nid in all_draw:
        if nid not in non_asc:
            continue
        n = non_asc[nid]
        px, py = to_px(n["x"], n["y"])
        col = node_color(nid)
        _draw_node_circle(draw, px, py, n["type"], (22, 26, 34), col, scale_mult=mult)
        if nid in remove_ids:
            rr = int(16 * mult)
            draw.ellipse([px - rr, py - rr, px + rr, py + rr], outline=REM_COLOR, width=3)
            _draw_cross(draw, px, py, rr * 0.85, REM_COLOR, width=3)
        elif nid in add_ids and n["type"] in ("Notable", "Keystone", "Jewel"):
            rr = int(16 * mult)
            draw.ellipse([px - rr, py - rr, px + rr, py + rr], outline=ADD_COLOR, width=3)

    # 4. Callout labels on map for keystones + changed notables
    f_tag = _find_font(16, bold=True)
    placed_callouts = []
    label_targets = sorted(
        [
            nid for nid in (add_ids | remove_ids)
            if nid in non_asc and non_asc[nid]["type"] in ("Notable", "Keystone", "Jewel")
        ]
        + [
            nid for nid in spec["all_nodes"]
            if nid in non_asc and non_asc[nid]["type"] == "Keystone" and nid not in add_ids and nid not in remove_ids
        ],
        key=lambda x: (0 if x in add_ids else (1 if x in remove_ids else 2), x),
    )
    for idx, nid in enumerate(label_targets[:14]):
        n = non_asc[nid]
        px, py = to_px(n["x"], n["y"])
        if not (0 <= px <= MAP_W and 0 <= py <= H):
            continue
        tag = _display_name(n, labels)
        if nid in add_ids:
            prefix, col = "+ ", ADD_COLOR
        elif nid in remove_ids:
            prefix, col = "x ", REM_COLOR
        else:
            prefix, col = "", ACCENT_YELLOW
        txt = f"{prefix}{tag}"
        bb = draw.textbbox((0, 0), txt, font=f_tag)
        tw, th = bb[2] - bb[0] + 14, bb[3] - bb[1] + 8
        lx = max(10, min(MAP_W - tw - 10, int(px + 14)))
        ly = max(10, min(H - th - 10, int(py - th - 10 - (idx % 2) * 14)))
        # Simple overlap nudge
        for bx1, by1, bx2, by2 in placed_callouts:
            if not (lx + tw < bx1 or lx > bx2 or ly + th < by1 or ly > by2):
                ly = min(H - th - 10, by2 + 6)
        placed_callouts.append((lx, ly, lx + tw, ly + th))
        draw.rounded_rectangle([lx, ly, lx + tw, ly + th], radius=5, fill=(14, 18, 26), outline=col, width=2)
        draw.text((lx + 7, ly + 3), txt, font=f_tag, fill=col)

    # 5. Legend bottom-left
    f_leg = _find_font(16)
    leg_items = [
        (MAIN_COLOR, f"主树 ({len(spec['pure_main'])})"),
        (WS1_COLOR, f"武器组 I ({len(spec['ws'][1])})"),
        (WS2_COLOR, f"武器组 II ({len(spec['ws'][2])})"),
        (WS3_COLOR, f"武器组 III ({len(spec['ws'][3])})"),
    ]
    if remove_ids:
        leg_items.append((REM_COLOR, f"洗掉 ({len(remove_ids)})"))
    if add_ids:
        leg_items.append((ADD_COLOR, f"新点 ({len(add_ids)})"))
    lx, ly = 18, H - 46
    draw.rounded_rectangle([12, H - 54, MAP_W - 12, H - 12], radius=8, fill=(14, 18, 26), outline=PANEL_BORDER, width=2)
    for col, text in leg_items:
        draw.rectangle([lx, ly + 5, lx + 14, ly + 19], fill=col)
        draw.text((lx + 20, ly), text, font=f_leg, fill=TEXT_MAIN)
        lx += draw.textbbox((0, 0), text, font=f_leg)[2] + 44

    # 6. Right-side annotation panel
    draw.rectangle([MAP_W, 0, W, H], fill=PANEL_BG)
    draw.line([MAP_W, 0, MAP_W, H], fill=PANEL_BORDER, width=3)

    f_h1 = _find_font(25, bold=True)
    f_h2 = _find_font(19, bold=True)
    f_body = _find_font(15)
    f_small = _find_font(14)

    tx, ty = MAP_W + 24, 22
    max_tw = PANEL_W - 48
    for ln in _wrap_text(draw, title, f_h1, max_tw):
        draw.text((tx, ty), ln, font=f_h1, fill=ACCENT_YELLOW)
        ty += 34

    meta_line = f"{spec['className']} / {spec['ascendClassName']}  Lv.{spec['level']}  |  Tree {spec['treeVersion']}"
    draw.text((tx, ty), meta_line, font=f_body, fill=TEXT_SUB)
    ty += 26
    if subtitle:
        for ln in _wrap_text(draw, subtitle, f_body, max_tw):
            draw.text((tx, ty), ln, font=f_body, fill=ADD_COLOR)
            ty += 22
    ty += 8
    draw.line([tx, ty, W - 24, ty], fill=PANEL_BORDER, width=2)
    ty += 14

    def write_section(heading: str, rows: list[tuple[str, str]], h_color: tuple, max_rows: int = 12) -> None:
        nonlocal ty
        if ty > H - 60 or not rows:
            return
        draw.text((tx, ty), heading, font=f_h2, fill=h_color)
        ty += 28
        for name, detail in rows[:max_rows]:
            if ty > H - 36:
                draw.text((tx, ty), f"... 还有 {len(rows) - max_rows} 项", font=f_small, fill=TEXT_MUTED)
                ty += 20
                break
            draw.text((tx, ty), f"• {name}", font=f_body, fill=TEXT_MAIN)
            ty += 21
            if detail:
                for dln in _wrap_text(draw, detail, f_small, max_tw - 14)[:2]:
                    draw.text((tx + 14, ty), dln, font=f_small, fill=TEXT_SUB)
                    ty += 18
            ty += 4
        ty += 8

    if remove_ids:
        rem_rows = []
        for nid in sorted(remove_ids, key=lambda x: (0 if nodes.get(x, {}).get("type") in ("Notable", "Keystone") else 1, x)):
            n = nodes.get(nid)
            if not n:
                continue
            rem_rows.append((f"{_display_name(n, labels)} [{n['type']}]", " / ".join(n["stats"][:1])))
        write_section(f"建议洗掉 ({len(remove_ids)} 点)", rem_rows, REM_COLOR, max_rows=10)

    if add_ids:
        add_rows = []
        for nid in sorted(add_ids, key=lambda x: (0 if nodes.get(x, {}).get("type") in ("Notable", "Keystone") else 1, x)):
            n = nodes.get(nid)
            if not n:
                continue
            add_rows.append((f"{_display_name(n, labels)} [{n['type']}]", " / ".join(n["stats"][:2])))
        write_section(f"建议新点 ({len(add_ids)} 点)", add_rows, ADD_COLOR, max_rows=12)

    if not remove_ids and not add_ids:
        ks_rows = [
            (_display_name(nodes[nid], labels), " / ".join(nodes[nid]["stats"][:1]))
            for nid in sorted(spec["all_nodes"])
            if nid in nodes and nodes[nid]["type"] == "Keystone"
        ]
        write_section("已点基石 Keystones", ks_rows, ACCENT_YELLOW, max_rows=8)

        nt_rows = [
            (_display_name(nodes[nid], labels), " / ".join(nodes[nid]["stats"][:1]))
            for nid in sorted(spec["all_nodes"])
            if nid in nodes and nodes[nid]["type"] == "Notable" and not nodes[nid].get("asc")
        ]
        write_section(f"已点大点 Notables ({len(nt_rows)})", nt_rows, MAIN_COLOR, max_rows=18)

    if extra_notes:
        write_section("补充说明 / 避坑", [(ln, "") for ln in extra_notes], ACCENT_YELLOW, max_rows=10)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(output_path)
    print(f"Saved tree guide -> {output_path} ({W}x{H})")


def _fit_screenshot_alignment(im_rgb: Image.Image, nodes: dict[int, dict[str, Any]], alloc_ids: set[int]) -> tuple[float, float, float]:
    try:
        import numpy as np
    except ImportError as exc:
        raise SystemExit("Mode `annotate` requires numpy. Install with: pip install numpy") from exc

    arr = np.asarray(im_rgb, dtype=np.float32)
    H, W, _ = arr.shape
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    bright = ((r > 180) & (g > 140) & (b > 70)).astype(np.float32)
    # Exclude HUD bars so UI text doesn't hijack alignment
    bright[: int(H * 0.07), :] = 0
    bright[: int(H * 0.55), int(W * 0.855) :] = 0
    bright[int(H * 0.915) :, : int(W * 0.12)] = 0
    bright[int(H * 0.915) :, int(W * 0.87) :] = 0
    score_map = np.asarray(
        Image.fromarray((bright * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius=4)),
        dtype=np.float32,
    ) / 255.0

    non_asc = {nid: n for nid, n in nodes.items() if not n.get("asc") and nid in alloc_ids}
    pts_list = []
    seen = set()
    for nid, n in non_asc.items():
        pts_list.append((n["x"], n["y"]))
        for lid in n["linked"]:
            if lid in non_asc:
                e = (min(nid, lid), max(nid, lid))
                if e not in seen:
                    seen.add(e)
                    n2 = non_asc[lid]
                    for t in (0.25, 0.5, 0.75):
                        pts_list.append((n["x"] * (1 - t) + n2["x"] * t, n["y"] * (1 - t) + n2["y"] * t))
    pts = np.array(pts_list, dtype=np.float64)
    xs, ys = pts[:, 0], pts[:, 1]
    span_x = max(xs.max() - xs.min(), 1.0)
    span_y = max(ys.max() - ys.min(), 1.0)
    # Center-anchor around the allocated bounding box median so cropped screenshots stay centered
    mx = float(np.median(xs))
    my = float(np.median(ys))
    s_fit = min((W * 0.86) / span_x, (H * 0.86) / span_y)
    # Probe both full-fit and zoomed-in in-game scales (common PoE2 zoom ratios)
    scale_candidates = np.unique(np.concatenate([
        np.linspace(s_fit * 0.85, s_fit * 1.15, 9),
        np.linspace(0.095 * (W / 2000.0), 0.145 * (W / 2000.0), 15),
    ]))

    def eval_p(s: float, ox: float, oy: float) -> float:
        px = np.round(xs * s + ox).astype(np.int32)
        py = np.round(ys * s + oy).astype(np.int32)
        valid = (px >= 0) & (px < W) & (py >= 0) & (py < H)
        cnt = int(valid.sum())
        if cnt < max(20, int(len(pts) * 0.45)):
            return -1.0
        # Reward both alignment accuracy and fraction of tree matched inside frame
        return float(score_map[py[valid], px[valid]].mean()) * (0.7 + 0.3 * (cnt / len(pts)))

    best = (-1.0, s_fit, W * 0.46 - mx * s_fit, H * 0.50 - my * s_fit)
    for ds in scale_candidates:
        for fx in np.linspace(0.32, 0.58, 11):
            for fy in np.linspace(0.38, 0.65, 11):
                ox = W * fx - mx * ds
                oy = H * fy - my * ds
                sc = eval_p(float(ds), float(ox), float(oy))
                if sc > best[0]:
                    best = (sc, float(ds), float(ox), float(oy))

    for step_s, step_o in [(0.004, 24), (0.001, 7), (0.00025, 2)]:
        _, bs, box, boy = best
        for ds in np.linspace(bs - step_s, bs + step_s, 9):
            for dox in np.linspace(box - step_o, box + step_o, 9):
                for doy in np.linspace(boy - step_o, boy + step_o, 9):
                    sc = eval_p(float(ds), float(dox), float(doy))
                    if sc > best[0]:
                        best = (sc, float(ds), float(dox), float(doy))
    return best[1], best[2], best[3]


def _cmd_render(args: argparse.Namespace) -> None:
    xml_text = load_xml(args.source)
    spec = parse_build_spec(xml_text)
    nodes = load_tree_graph(spec["treeVersion"])
    labels = _load_labels(args.labels)
    notes = json.loads(Path(args.notes).read_text(encoding="utf-8-sig")) if args.notes else None
    title = args.title or f"{spec['ascendClassName'] or spec['className']} 天赋点法总览"
    _render_canvas(nodes, spec, Path(args.output), title, labels, extra_notes=notes)


def _cmd_diff(args: argparse.Namespace) -> None:
    base_xml = load_xml(args.base)
    target_xml = load_xml(args.target)
    b_spec = parse_build_spec(base_xml)
    t_spec = parse_build_spec(target_xml)
    nodes = load_tree_graph(t_spec["treeVersion"])
    labels = _load_labels(args.labels)

    rem_ids = b_spec["all_nodes"] - t_spec["all_nodes"]
    add_ids = t_spec["all_nodes"] - b_spec["all_nodes"]

    subtitle = ""
    if args.calc_dps:
        diff_res = _try_calc_diff(args.base, args.target)
        if diff_res:
            off = diff_res.get("diff", {}).get("offence", {})
            df = diff_res.get("diff", {}).get("defence", {})
            parts = []
            if "TotalDPS" in off and off["TotalDPS"].get("pct") is not None:
                parts.append(f"DPS {off['TotalDPS']['pct']:+.2f}%")
            if "TotalEHP" in df and df["TotalEHP"].get("pct") is not None:
                parts.append(f"EHP {df['TotalEHP']['pct']:+.2f}%")
            subtitle = " | ".join(parts)

    focus_ids = (rem_ids | add_ids) if args.focus_changes else None
    title = args.title or f"天赋洗点对比图（洗 {len(rem_ids)} / 加 {len(add_ids)}）"
    _render_canvas(nodes, b_spec, Path(args.output), title, labels, remove_ids=rem_ids, add_ids=add_ids, focus_ids=focus_ids, subtitle=subtitle)


def _cmd_annotate(args: argparse.Namespace) -> None:
    base_xml = load_xml(args.source)
    b_spec = parse_build_spec(base_xml)
    nodes = load_tree_graph(b_spec["treeVersion"])
    labels = _load_labels(args.labels)

    if args.target:
        t_spec = parse_build_spec(load_xml(args.target))
        rem_ids = b_spec["all_nodes"] - t_spec["all_nodes"]
        add_ids = t_spec["all_nodes"] - b_spec["all_nodes"]
    else:
        rem_ids = {int(x) for x in (args.remove or "").split(",") if x.strip().isdigit()}
        add_ids = {int(x) for x in (args.add or "").split(",") if x.strip().isdigit()}

    im = Image.open(args.screenshot).convert("RGBA")
    W, H = im.size
    s, ox, oy = _fit_screenshot_alignment(im.convert("RGB"), nodes, b_spec["all_nodes"])

    def to_px(x: float, y: float) -> tuple[float, float]:
        return (x * s + ox, y * s + oy)

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    f_lbl = _find_font(18, bold=True)

    # Draw connecting lines among added nodes
    for nid in add_ids:
        if nid not in nodes:
            continue
        p1 = to_px(nodes[nid]["x"], nodes[nid]["y"])
        for lid in nodes[nid]["linked"]:
            if (lid in add_ids or lid in b_spec["all_nodes"]) and lid in nodes:
                p2 = to_px(nodes[lid]["x"], nodes[lid]["y"])
                if 0 <= p1[0] <= W and 0 <= p1[1] <= H or 0 <= p2[0] <= W and 0 <= p2[1] <= H:
                    draw.line([p1, p2], fill=ADD_COLOR + (255,), width=5)

    placed_boxes: list[tuple[int, int, int, int]] = []
    for is_add, ids, col in ((False, rem_ids, REM_COLOR), (True, add_ids, ADD_COLOR)):
        off_screen: list[str] = []
        for nid in sorted(ids):
            if nid not in nodes:
                continue
            n = nodes[nid]
            px, py = to_px(n["x"], n["y"])
            name = _display_name(n, labels)
            if 10 <= px <= W - 10 and 10 <= py <= H - 10:
                r = 22 if n["type"] in ("Notable", "Keystone") else 12
                draw.ellipse([px - r, py - r, px + r, py + r], fill=col + (55,), outline=col + (255,), width=4)
                if not is_add:
                    _draw_cross(draw, px, py, r * 0.85, col + (255,), width=4)
                if n["type"] in ("Notable", "Keystone"):
                    tag = f"{'[新点]' if is_add else '[洗掉]'} {name}"
                    lx, ly = px + r + 8, py - 18
                    for bx1, by1, bx2, by2 in placed_boxes:
                        if abs(lx - bx1) < 180 and abs(ly - by1) < 42:
                            ly = by2 + 8
                    box = _draw_box_label(draw, lx, ly, [tag], col + (255,), f_lbl, (W, H))
                    placed_boxes.append(box)
            else:
                direction = ("上" if py < 10 else ("下" if py > H - 10 else "")) + ("左" if px < 10 else ("右" if px > W - 10 else ""))
                if n["type"] in ("Notable", "Keystone"):
                    off_screen.append(f"{name} (向{direction}拉)")
        if off_screen:
            y_pos = 18 if not is_add else 130
            title = "[画面外-洗掉]" if not is_add else "[画面外-新点]"
            _draw_box_label(draw, 18, y_pos, [title] + off_screen[:4], col + (255,), f_lbl, (W, H))

    out_im = Image.alpha_composite(im, overlay).convert("RGB")
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out_im.save(out)
    print(f"Saved annotated screenshot -> {out} (align s={s:.5f}, ox={ox:.1f}, oy={oy:.1f})")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    p = argparse.ArgumentParser(description="PoE2 passive tree visual guide & annotation generator")
    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("render", help="Render standalone passive tree guide with annotations from PoB build")
    pr.add_argument("source", help="PoB share code, XML file, or URL")
    pr.add_argument("-o", "--output", required=True, help="Output PNG path")
    pr.add_argument("--title", help="Custom title")
    pr.add_argument("--labels", help="Optional JSON mapping node id/name -> localized label")
    pr.add_argument("--notes", help="Optional JSON array of extra Chinese tip lines")
    pr.set_defaults(func=_cmd_render)

    pd = sub.add_parser("diff", help="Visually diff two PoB builds with red removals & green additions")
    pd.add_argument("base")
    pd.add_argument("target")
    pd.add_argument("-o", "--output", required=True)
    pd.add_argument("--title")
    pd.add_argument("--labels")
    pd.add_argument("--focus-changes", action="store_true", help="Zoom into the changed region")
    pd.add_argument("--calc-dps", action="store_true", help="Run pob_cli diff to print exact DPS/EHP delta")
    pd.set_defaults(func=_cmd_diff)

    pa = sub.add_parser("annotate", help="Auto-align & annotate an in-game passive tree screenshot")
    pa.add_argument("source", help="Base PoB build (used for alignment)")
    pa.add_argument("--screenshot", required=True, help="Path to in-game passive tree screenshot")
    pa.add_argument("--target", help="Target PoB build to compute remove/add nodes automatically")
    pa.add_argument("--remove", help="Comma-separated node IDs to mark for removal")
    pa.add_argument("--add", help="Comma-separated node IDs to mark for addition")
    pa.add_argument("--labels")
    pa.add_argument("-o", "--output", required=True)
    pa.set_defaults(func=_cmd_annotate)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
