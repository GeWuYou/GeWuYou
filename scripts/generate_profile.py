#!/usr/bin/env python3
"""Deterministic dual-theme GitHub profile SVG generator for GeWuYou.

Zero external runtime dependencies (Python 3.11+ standard library only).
Fetches live public GitHub GraphQL telemetry, NuGet package stats, and WakaTime
badge hours, persists a sanitized snapshot to data/profile_snapshot.json, and
renders paired dark/light SVGs under assets/.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
DATA_DIR = ROOT / "data"
SNAPSHOT_PATH = DATA_DIR / "profile_snapshot.json"
AVATAR_PATH = ASSETS_DIR / "avatar.jpg"

USERNAME = "GeWuYou"
WAKATIME_BADGE_URL = "https://wakatime.com/badge/user/f7208e67-4981-44f7-b4e7-9c8689b2edb1.svg"
NUGET_QUERY_URL = "https://azuresearch-usnc.nuget.org/query?q=GeWuYou.GFramework&take=50"

SHOWCASE_REPOS = [
    "GFramework",
    "gewuyou-harness",
    "GFramework-Godot-Template",
    "gewuyou-tutorial",
]

FONT_SANS = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', "
    "'Hiragino Sans GB', 'Microsoft YaHei', sans-serif"
)
FONT_MONO = (
    "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, "
    "'Liberation Mono', monospace"
)

LANG_COLORS_DARK = {
    "C#": "#9B7BFF",
    "Go": "#38BDF8",
    "TypeScript": "#60A5FA",
    "Vue": "#34D399",
    "Python": "#FBBF24",
    "Java": "#FB923C",
    "Kotlin": "#C084FC",
    "JavaScript": "#FDE047",
    "Rust": "#F87171",
    "Shell": "#86EFAC",
    "Other": "#64748B",
}

LANG_COLORS_LIGHT = {
    "C#": "#6D28D9",
    "Go": "#0284C7",
    "TypeScript": "#2563EB",
    "Vue": "#059669",
    "Python": "#D97706",
    "Java": "#EA580C",
    "Kotlin": "#9333EA",
    "JavaScript": "#CA8A04",
    "Rust": "#DC2626",
    "Shell": "#16A34A",
    "Other": "#64748B",
}


@dataclass(frozen=True)
class Theme:
    name: str
    card_bg: str
    card_bg_alt: str
    panel_bg: str
    panel_stroke: str
    card_stroke: str
    grid_line: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent_cyan: str
    accent_ice: str
    accent_violet: str
    accent_violet_soft: str
    accent_mint: str
    chip_bg: str
    chip_stroke: str
    badge_opacity: float
    glow_opacity: float
    grid_opacity: float
    lang_colors: dict[str, str]


THEMES: dict[str, Theme] = {
    "dark": Theme(
        name="dark",
        card_bg="#0F1520",
        card_bg_alt="#131C2B",
        panel_bg="#152033",
        panel_stroke="#243652",
        card_stroke="#22324A",
        grid_line="#1A273B",
        text_primary="#E8EFF7",
        text_secondary="#93A5BC",
        text_muted="#667994",
        accent_cyan="#38BDF8",
        accent_ice="#67E8F9",
        accent_violet="#A78BFA",
        accent_violet_soft="#C4B5FD",
        accent_mint="#34D399",
        chip_bg="#131E30",
        chip_stroke="#263954",
        badge_opacity=0.14,
        glow_opacity=0.22,
        grid_opacity=0.50,
        lang_colors=LANG_COLORS_DARK,
    ),
    "light": Theme(
        name="light",
        card_bg="#F8FAFC",
        card_bg_alt="#F1F5F9",
        panel_bg="#FFFFFF",
        panel_stroke="#D2DEEC",
        card_stroke="#D4DFEC",
        grid_line="#DCE6F2",
        text_primary="#0F172A",
        text_secondary="#475569",
        text_muted="#64748B",
        accent_cyan="#0284C7",
        accent_ice="#0E7490",
        accent_violet="#7C3AED",
        accent_violet_soft="#6D28D9",
        accent_mint="#059669",
        chip_bg="#FFFFFF",
        chip_stroke="#CBD5E1",
        badge_opacity=0.10,
        glow_opacity=0.12,
        grid_opacity=0.65,
        lang_colors=LANG_COLORS_LIGHT,
    ),
}


def resolve_github_token() -> str:
    for env_key in ("PROFILE_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val
    try:
        out = subprocess.check_output(
            ["gh", "auth", "token"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        ).strip()
        if out:
            return out
    except Exception:
        pass
    return ""


def http_get_text(url: str, headers: dict[str, str] | None = None, timeout: int = 12) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "GeWuYou-Profile-Generator/1.0",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def http_post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 15) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "GeWuYou-Profile-Generator/1.0",
            **headers,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_github_data(token: str) -> dict[str, Any]:
    if not token:
        raise RuntimeError("No GitHub token available for GraphQL query.")

    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                contributionCount
                date
              }
            }
          }
        }
        repositories(
          first: 100
          ownerAffiliations: OWNER
          privacy: PUBLIC
          isFork: false
          orderBy: { field: PUSHED_AT, direction: DESC }
        ) {
          nodes {
            name
            isArchived
            stargazerCount
            forkCount
            pushedAt
            primaryLanguage {
              name
              color
            }
            latestRelease {
              tagName
            }
            refs(refPrefix: "refs/tags/", last: 1) {
              nodes {
                name
              }
            }
            languages(first: 8, orderBy: { field: SIZE, direction: DESC }) {
              edges {
                size
                node {
                  name
                }
              }
            }
          }
        }
      }
    }
    """
    resp = http_post_json(
        "https://api.github.com/graphql",
        {"query": query, "variables": {"login": USERNAME}},
        {"Authorization": f"Bearer {token}"},
    )
    if resp.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors: {resp['errors']}")

    user = resp["data"]["user"]
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]

    weekly_counts: list[int] = []
    for week in cal["weeks"]:
        weekly_counts.append(sum(int(d["contributionCount"]) for d in week["contributionDays"]))
    weekly_counts = weekly_counts[-52:]

    repos = user["repositories"]["nodes"]
    total_stars = sum(int(r["stargazerCount"]) for r in repos)
    public_repo_count = len(repos)

    lang_bytes: dict[str, int] = {}
    showcase_stats: dict[str, dict[str, Any]] = {}

    for r in repos:
        for edge in r["languages"]["edges"]:
            lname = edge["node"]["name"]
            lang_bytes[lname] = lang_bytes.get(lname, 0) + int(edge["size"])

        name = r["name"]
        if name in SHOWCASE_REPOS:
            release_tag = ""
            if r.get("latestRelease") and r["latestRelease"].get("tagName"):
                release_tag = r["latestRelease"]["tagName"]
            elif r.get("refs") and r["refs"].get("nodes"):
                release_tag = r["refs"]["nodes"][0]["name"]
            showcase_stats[name] = {
                "stars": int(r["stargazerCount"]),
                "forks": int(r["forkCount"]),
                "language": (r["primaryLanguage"]["name"] if r.get("primaryLanguage") else ""),
                "pushed_at": (r.get("pushedAt") or "")[:10],
                "tag": release_tag,
            }

    total_bytes = sum(lang_bytes.values()) or 1
    sorted_langs = sorted(lang_bytes.items(), key=lambda kv: -kv[1])
    top_langs: list[dict[str, Any]] = []
    shown_bytes = 0
    for lname, size in sorted_langs[:5]:
        pct = round(size / total_bytes * 100.0, 1)
        top_langs.append({"name": lname, "percent": pct})
        shown_bytes += size
    other_bytes = max(0, total_bytes - shown_bytes)
    if other_bytes > 0:
        other_pct = round(max(0.1, 100.0 - sum(x["percent"] for x in top_langs)), 1)
        top_langs.append({"name": "Other", "percent": other_pct})

    return {
        "total_contributions": int(cal["totalContributions"]),
        "total_commits": int(cc["totalCommitContributions"]),
        "total_prs": int(cc["totalPullRequestContributions"]),
        "total_issues": int(cc["totalIssueContributions"]),
        "weekly_contributions": weekly_counts,
        "public_repos": public_repo_count,
        "total_stars": total_stars,
        "languages": top_langs,
        "repos": showcase_stats,
    }


def fetch_nuget_data() -> dict[str, Any]:
    raw = http_get_text(NUGET_QUERY_URL)
    data = json.loads(raw).get("data", [])
    matched = [pkg for pkg in data if str(pkg.get("id", "")).lower().startswith("gewuyou.gframework")]
    total_downloads = sum(int(pkg.get("totalDownloads", 0)) for pkg in matched)
    pkg_count = len(matched)
    latest_ver = ""
    for candidate in ("GeWuYou.GFramework", "GeWuYou.GFramework.Core"):
        for pkg in matched:
            if str(pkg.get("id", "")).lower() == candidate.lower():
                latest_ver = str(pkg.get("version", ""))
                break
        if latest_ver:
            break
    if not latest_ver and matched:
        latest_ver = str(matched[0].get("version", ""))
    if latest_ver and not latest_ver.startswith("v"):
        latest_ver = f"v{latest_ver}"
    return {
        "package_count": pkg_count,
        "total_downloads": total_downloads,
        "latest_version": latest_ver or "v3.2.0",
    }


def fetch_wakatime_data() -> dict[str, Any]:
    svg = http_get_text(WAKATIME_BADGE_URL)
    # Typical badge text: "5,085 hrs 9 mins" or "5,085 hrs"
    m = re.search(r"([0-9,]+)\s*hrs?(?:\s*([0-9]+)\s*mins?)?", svg, re.IGNORECASE)
    if not m:
        raise RuntimeError("Could not parse WakaTime hours from badge SVG.")
    hours_int = int(m.group(1).replace(",", ""))
    return {
        "hours": hours_int,
        "label": f"{hours_int:,}h",
    }


def load_snapshot() -> dict[str, Any]:
    if SNAPSHOT_PATH.exists():
        return json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    return {
        "synced_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
        "github": {
            "total_contributions": 8584,
            "total_commits": 6137,
            "total_prs": 690,
            "total_issues": 184,
            "weekly_contributions": [80] * 52,
            "public_repos": 18,
            "total_stars": 55,
            "languages": [
                {"name": "C#", "percent": 28.0},
                {"name": "Go", "percent": 25.1},
                {"name": "TypeScript", "percent": 15.8},
                {"name": "Vue", "percent": 10.9},
                {"name": "Python", "percent": 10.3},
                {"name": "Other", "percent": 9.9},
            ],
            "repos": {
                "GFramework": {"stars": 12, "forks": 5, "language": "C#", "pushed_at": "2026-12-17", "tag": "v3.2.0"},
                "gewuyou-harness": {"stars": 2, "forks": 0, "language": "Python", "pushed_at": "2026-12-17", "tag": ""},
                "GFramework-Godot-Template": {"stars": 5, "forks": 2, "language": "C#", "pushed_at": "2026-11-22", "tag": ""},
                "gewuyou-tutorial": {"stars": 11, "forks": 0, "language": "Shell", "pushed_at": "2026-09-12", "tag": ""},
            },
        },
        "nuget": {
            "package_count": 35,
            "total_downloads": 529457,
            "latest_version": "v3.2.0",
        },
        "wakatime": {
            "hours": 5085,
            "label": "5,085h",
        },
    }


def collect_data(offline: bool) -> dict[str, Any]:
    snap = load_snapshot()
    if offline:
        return snap

    token = resolve_github_token()
    updated = False

    try:
        gh = fetch_github_data(token)
        # Preserve richer contribution calendar if CI default GITHUB_TOKEN returns
        # drastically fewer contributions than existing snapshot? No—always trust
        # live data if non-zero, while keeping fallback on error.
        if gh["weekly_contributions"]:
            snap["github"] = gh
            updated = True
    except Exception as exc:
        print(f"[warn] GitHub fetch failed, using snapshot fallback: {exc}", file=sys.stderr)

    try:
        ng = fetch_nuget_data()
        if ng["total_downloads"] > 0:
            snap["nuget"] = ng
            updated = True
    except Exception as exc:
        print(f"[warn] NuGet fetch failed, using snapshot fallback: {exc}", file=sys.stderr)

    try:
        wt = fetch_wakatime_data()
        if wt["hours"] > 0:
            snap["wakatime"] = wt
            updated = True
    except Exception as exc:
        print(f"[warn] WakaTime fetch failed, using snapshot fallback: {exc}", file=sys.stderr)

    if updated:
        snap["synced_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SNAPSHOT_PATH.write_text(json.dumps(snap, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return snap


def fmt_compact(n: int, suffix_plus: bool = False) -> str:
    plus = "+" if suffix_plus else ""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M{plus}"
    if n >= 10_000:
        return f"{n / 1_000:.1f}K{plus}"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K{plus}"
    return f"{n}{plus}"


def load_avatar_data_uri() -> str:
    if not AVATAR_PATH.exists():
        raise FileNotFoundError(f"Missing avatar asset: {AVATAR_PATH}")
    b64 = base64.b64encode(AVATAR_PATH.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def corner_brackets(w: int, h: int, color: str, pad: int = 12, size: int = 12, opacity: float = 0.50) -> str:
    x0, y0 = pad, pad
    x1, y1 = w - pad, h - pad
    d = (
        f"M {x0} {y0 + size} L {x0} {y0} L {x0 + size} {y0} "
        f"M {x1 - size} {y0} L {x1} {y0} L {x1} {y0 + size} "
        f"M {x0} {y1 - size} L {x0} {y1} L {x0 + size} {y1} "
        f"M {x1 - size} {y1} L {x1} {y1} L {x1} {y1 - size}"
    )
    return (
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.35" '
        f'stroke-linecap="square" stroke-opacity="{opacity:.2f}"/>'
    )


def render_hero(t: Theme, data: dict[str, Any], avatar_uri: str) -> str:
    w, h = 850, 256
    gh = data["github"]
    ng = data["nuget"]
    wt = data["wakatime"]

    gfw_tag = (gh.get("repos", {}).get("GFramework", {}).get("tag") or ng.get("latest_version") or "v3.2.0")
    if gfw_tag and not gfw_tag.startswith("v"):
        gfw_tag = f"v{gfw_tag}"

    nuget_short = fmt_compact(int(ng["total_downloads"]), suffix_plus=True)
    nuget_pkgs = int(ng["package_count"])
    total_contribs = int(gh["total_contributions"])
    commits_short = fmt_compact(int(gh["total_commits"]))
    prs = int(gh["total_prs"])
    wakatime_short = wt["label"]

    tiles = [
        ("NUGET DOWNLOADS", nuget_short, f"{nuget_pkgs} GFramework pkgs", t.accent_ice),
        ("YEARLY CONTRIBS", f"{total_contribs:,}", f"{commits_short} commits · {prs} PRs", t.accent_cyan),
        ("CODING TIME", wakatime_short, "WakaTime verified", t.accent_violet_soft),
        ("LATEST RELEASE", gfw_tag, "GFramework · live", t.accent_mint),
    ]

    tiles_svg: list[str] = []
    tile_w = 129
    tile_h = 58
    tile_gap = 10
    tile_y = 174
    for idx, (label, val, sub, accent) in enumerate(tiles):
        tx = 36 + idx * (tile_w + tile_gap)
        tiles_svg.append(
            f"""
    <g transform="translate({tx}, {tile_y})">
      <rect width="{tile_w}" height="{tile_h}" rx="10" fill="{t.panel_bg}" stroke="{t.panel_stroke}" stroke-width="1"/>
      <rect x="12" y="0.5" width="26" height="2" rx="1" fill="{accent}" fill-opacity="0.85"/>
      <text x="12" y="17" font-family="{FONT_MONO}" font-size="8.5" font-weight="600" letter-spacing="0.6" fill="{t.text_muted}">{escape(label)}</text>
      <text x="12" y="37" font-family="{FONT_MONO}" font-size="16" font-weight="700" fill="{accent}">{escape(val)}</text>
      <text x="12" y="51" font-family="{FONT_SANS}" font-size="9.2" fill="{t.text_secondary}">{escape(sub)}</text>
    </g>"""
        )

    # Vertical coordinate micro-scale along right edge
    ticks_svg: list[str] = []
    for i in range(17):
        ty = 46 + i * 10
        tw = 8 if i % 4 == 0 else 4
        op = 0.55 if i % 4 == 0 else 0.25
        ticks_svg.append(
            f'<line x1="{834 - tw}" y1="{ty}" x2="834" y2="{ty}" stroke="{t.text_muted}" stroke-width="1" stroke-opacity="{op:.2f}"/>'
        )

    # Portrait HUD center
    cx, cy = 716, 120
    # Opposing 60-degree violet arcs at radius 73
    def arc_path(r: float, deg0: float, deg1: float) -> str:
        a0, a1 = math.radians(deg0), math.radians(deg1)
        x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
        x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
        return f"M {x0:.2f} {y0:.2f} A {r:.1f} {r:.1f} 0 0 1 {x1:.2f} {y1:.2f}"

    arc1 = arc_path(73, -55, 10)
    arc2 = arc_path(73, 125, 190)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GeWuYou GitHub Profile Hero">
  <defs>
    <linearGradient id="hero-bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{t.card_bg}"/>
      <stop offset="100%" stop-color="{t.card_bg_alt}"/>
    </linearGradient>
    <linearGradient id="title-grad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{t.text_primary}"/>
      <stop offset="72%" stop-color="{t.text_primary}"/>
      <stop offset="100%" stop-color="{t.accent_ice}"/>
    </linearGradient>
    <linearGradient id="avatar-rim" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{t.accent_ice}"/>
      <stop offset="55%" stop-color="{t.accent_cyan}"/>
      <stop offset="100%" stop-color="{t.accent_violet}"/>
    </linearGradient>
    <linearGradient id="scan-grad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{t.accent_cyan}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{t.accent_ice}" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="{t.accent_violet}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="glow-cyan" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{t.accent_cyan}" stop-opacity="{t.glow_opacity:.2f}"/>
      <stop offset="100%" stop-color="{t.accent_cyan}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glow-violet" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{t.accent_violet}" stop-opacity="{t.glow_opacity * 0.85:.2f}"/>
      <stop offset="100%" stop-color="{t.accent_violet}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="hero-grid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="{t.grid_line}" stroke-width="0.8" stroke-opacity="{t.grid_opacity:.2f}"/>
    </pattern>
    <clipPath id="hero-clip">
      <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16"/>
    </clipPath>
    <clipPath id="avatar-clip">
      <circle cx="{cx}" cy="{cy}" r="62"/>
    </clipPath>
    <style>
      .pulse-ring {{
        transform-box: fill-box;
        transform-origin: center;
        animation: pulseRing 2.8s ease-out infinite;
      }}
      .orbit-spin {{
        transform-origin: {cx}px {cy}px;
        animation: orbitSpin 64s linear infinite;
      }}
      .scan-bar {{
        animation: scanMove 7.5s ease-in-out infinite;
      }}
      @keyframes pulseRing {{
        0% {{ transform: scale(0.75); opacity: 0.75; }}
        75% {{ transform: scale(2.15); opacity: 0; }}
        100% {{ transform: scale(2.15); opacity: 0; }}
      }}
      @keyframes orbitSpin {{
        from {{ transform: rotate(0deg); }}
        to {{ transform: rotate(360deg); }}
      }}
      @keyframes scanMove {{
        0% {{ transform: translateX(-220px); opacity: 0; }}
        12% {{ opacity: 0.9; }}
        88% {{ opacity: 0.9; }}
        100% {{ transform: translateX(870px); opacity: 0; }}
      }}
      @media (prefers-reduced-motion: reduce) {{
        .pulse-ring, .orbit-spin, .scan-bar {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <g clip-path="url(#hero-clip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#hero-bg)"/>
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="url(#hero-grid)"/>
    <circle cx="742" cy="84" r="185" fill="url(#glow-cyan)"/>
    <circle cx="668" cy="186" r="155" fill="url(#glow-violet)"/>
    <rect class="scan-bar" x="0" y="1" width="220" height="2" fill="url(#scan-grad)"/>

    <!-- Subtle architectural divider line between copy and portrait HUD -->
    <line x1="604" y1="28" x2="604" y2="228" stroke="{t.panel_stroke}" stroke-width="1" stroke-dasharray="3 5" stroke-opacity="0.55"/>

    <!-- Top status telemetry strip -->
    <circle cx="41" cy="34" r="3.5" fill="{t.accent_mint}"/>
    <circle class="pulse-ring" cx="41" cy="34" r="4" fill="none" stroke="{t.accent_mint}" stroke-width="1.2"/>
    <text x="54" y="37.5" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="1.2" fill="{t.text_muted}">SYS // GEWUYOU  ·  ARCHITECTURE · GAMES · AGENT TOOLING</text>

    <!-- Main display identity -->
    <text x="36" y="92" font-family="{FONT_SANS}" font-size="40" font-weight="700" letter-spacing="-0.8" fill="url(#title-grad)">GeWuYou</text>
    <g transform="translate(232, 66)">
      <rect width="84" height="24" rx="12" fill="{t.accent_cyan}" fill-opacity="{t.badge_opacity:.2f}" stroke="{t.accent_cyan}" stroke-opacity="0.35" stroke-width="1"/>
      <text x="42" y="15.5" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" fill="{t.accent_ice}">@GeWuYou</text>
    </g>

    <!-- Tagline & refined Chinese accent -->
    <text x="36" y="123" font-family="{FONT_SANS}" font-size="13.5" font-weight="500" fill="{t.text_primary}">Modular Game Frameworks · C# / Godot .NET · AI Agent Harnesses</text>
    <text x="36" y="147" font-family="{FONT_SANS}" font-size="12" fill="{t.text_secondary}">格物致用，游于架构 — 构建高内聚、低噪音的开源框架与工程基础设施</text>

    <!-- 4 Live Telemetry Chips -->
    {''.join(tiles_svg)}

    <!-- Right Portrait Tactical HUD -->
    <g class="orbit-spin">
      <circle cx="{cx}" cy="{cy}" r="82" fill="none" stroke="{t.accent_cyan}" stroke-width="1.15" stroke-dasharray="14 8 3 8" stroke-opacity="0.40"/>
    </g>
    <circle cx="{cx}" cy="{cy}" r="73" fill="none" stroke="{t.panel_stroke}" stroke-width="1" stroke-opacity="0.85"/>
    <path d="{arc1}" fill="none" stroke="{t.accent_violet}" stroke-width="2" stroke-linecap="round" stroke-opacity="0.70"/>
    <path d="{arc2}" fill="none" stroke="{t.accent_ice}" stroke-width="2" stroke-linecap="round" stroke-opacity="0.70"/>

    <!-- Cardinal crosshair ticks -->
    <line x1="{cx}" y1="{cy - 80}" x2="{cx}" y2="{cy - 70}" stroke="{t.accent_cyan}" stroke-width="1.2" stroke-opacity="0.70"/>
    <line x1="{cx}" y1="{cy + 70}" x2="{cx}" y2="{cy + 80}" stroke="{t.accent_cyan}" stroke-width="1.2" stroke-opacity="0.70"/>
    <line x1="{cx - 80}" y1="{cy}" x2="{cx - 70}" y2="{cy}" stroke="{t.accent_cyan}" stroke-width="1.2" stroke-opacity="0.70"/>
    <line x1="{cx + 70}" y1="{cy}" x2="{cx + 80}" y2="{cy}" stroke="{t.accent_cyan}" stroke-width="1.2" stroke-opacity="0.70"/>

    <!-- Embedded Avatar Portrait -->
    <circle cx="{cx}" cy="{cy}" r="64" fill="{t.panel_bg}"/>
    <image x="{cx - 62}" y="{cy - 62}" width="124" height="124" preserveAspectRatio="xMidYMid slice" clip-path="url(#avatar-clip)" href="{avatar_uri}"/>
    <circle cx="{cx}" cy="{cy}" r="62.5" fill="none" stroke="url(#avatar-rim)" stroke-width="2.2"/>

    <!-- Bottom HUD unit pill -->
    <g transform="translate({cx - 93}, 214)">
      <rect width="186" height="24" rx="12" fill="{t.panel_bg}" stroke="{t.panel_stroke}" stroke-width="1"/>
      <circle cx="16" cy="12" r="3" fill="{t.accent_mint}"/>
      <text x="27" y="15.5" font-family="{FONT_MONO}" font-size="9.3" font-weight="600" letter-spacing="0.65" fill="{t.text_secondary}">UNIT // GEWUYOU · LIVE</text>
    </g>

    <!-- Right edge micro scale -->
    {''.join(ticks_svg)}

    {corner_brackets(w, h, t.accent_cyan, pad=10, size=12, opacity=0.45)}
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="none" stroke="{t.card_stroke}" stroke-width="1.2"/>
</svg>
"""


def card_icon_svg(kind: str, color: str) -> str:
    if kind == "gframework":
        # Layered isometric module cube
        return (
            f'<path d="M15 7.5 L22 11.2 L15 15 L8 11.2 Z" fill="{color}" fill-opacity="0.22" stroke="{color}" stroke-width="1.35" stroke-linejoin="round"/>'
            f'<path d="M8 15 L15 18.8 L22 15" fill="none" stroke="{color}" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="M8 18.8 L15 22.5 L22 18.8" fill="none" stroke="{color}" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round" stroke-opacity="0.75"/>'
        )
    if kind == "harness":
        # Multi-agent orchestration diamond graph
        return (
            f'<path d="M15 8 L21.5 15 L15 22 L8.5 15 Z" fill="none" stroke="{color}" stroke-width="1.3" stroke-opacity="0.65"/>'
            f'<circle cx="15" cy="8" r="2" fill="{color}"/>'
            f'<circle cx="21.5" cy="15" r="2" fill="{color}"/>'
            f'<circle cx="15" cy="22" r="2" fill="{color}"/>'
            f'<circle cx="8.5" cy="15" r="2" fill="{color}"/>'
            f'<circle cx="15" cy="15" r="2.2" fill="{color}" fill-opacity="0.35" stroke="{color}" stroke-width="1.2"/>'
        )
    if kind == "godot-template":
        # Blueprint starter frame
        return (
            f'<rect x="8.5" y="8.5" width="13" height="13" rx="2.5" fill="none" stroke="{color}" stroke-width="1.35"/>'
            f'<line x1="8.5" y1="13" x2="21.5" y2="13" stroke="{color}" stroke-width="1.2" stroke-opacity="0.75"/>'
            f'<line x1="13.5" y1="13" x2="13.5" y2="21.5" stroke="{color}" stroke-width="1.2" stroke-opacity="0.75"/>'
            f'<circle cx="17.5" cy="17.3" r="1.6" fill="{color}"/>'
        )
    # tutorial: open guide / terminal
    return (
        f'<rect x="8" y="9" width="14" height="12" rx="2.2" fill="none" stroke="{color}" stroke-width="1.35"/>'
        f'<path d="M11 13 L13.8 15.2 L11 17.4" fill="none" stroke="{color}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<line x1="15.2" y1="17.4" x2="19" y2="17.4" stroke="{color}" stroke-width="1.4" stroke-linecap="round"/>'
    )


def render_project_card(
    t: Theme,
    slug: str,
    title: str,
    domain: str,
    right_pill: str,
    line1: str,
    line2: str,
    lang: str,
    lang_color: str,
    meta_parts: list[str],
    action_label: str,
    accent: str,
    highlight_meta: str = "",
) -> str:
    w, h = 418, 158
    domain_w = max(92, int(len(domain) * 6.3 + 18))
    pill_w = max(58, int(len(right_pill) * 6.5 + 18))
    pill_x = w - 20 - pill_w

    meta_text = "  ·  ".join(meta_parts)
    if highlight_meta:
        meta_tail = f'  ·  <tspan fill="{accent}" font-weight="600">{escape(highlight_meta)}</tspan>'
    else:
        meta_tail = ""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(title)} project card">
  <defs>
    <linearGradient id="cbg-{slug}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{t.card_bg}"/>
      <stop offset="100%" stop-color="{t.card_bg_alt}"/>
    </linearGradient>
    <radialGradient id="cglow-{slug}" cx="0%" cy="0%" r="70%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="{t.glow_opacity * 0.65:.2f}"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="cclip-{slug}">
      <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14"/>
    </clipPath>
  </defs>

  <g clip-path="url(#cclip-{slug})">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="url(#cbg-{slug})"/>
    <rect x="1" y="1" width="220" height="110" fill="url(#cglow-{slug})"/>
    <rect x="20" y="1" width="58" height="2.5" rx="1.2" fill="{accent}" fill-opacity="0.90"/>

    <!-- Header Row -->
    <g transform="translate(20, 18)">
      <rect width="30" height="30" rx="8" fill="{accent}" fill-opacity="{t.badge_opacity:.2f}" stroke="{accent}" stroke-opacity="0.35" stroke-width="1"/>
      {card_icon_svg(slug, accent)}
    </g>

    <g transform="translate(58, 23)">
      <rect width="{domain_w}" height="20" rx="10" fill="{accent}" fill-opacity="{t.badge_opacity:.2f}" stroke="{accent}" stroke-opacity="0.30" stroke-width="1"/>
      <text x="{domain_w / 2:.1f}" y="13.2" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.8" font-weight="600" letter-spacing="0.7" fill="{accent}">{escape(domain)}</text>
    </g>

    <g transform="translate({pill_x}, 23)">
      <rect width="{pill_w}" height="20" rx="10" fill="{t.panel_bg}" stroke="{t.panel_stroke}" stroke-width="1"/>
      <text x="{pill_w / 2:.1f}" y="13.2" text-anchor="middle" font-family="{FONT_MONO}" font-size="9" font-weight="600" fill="{t.text_secondary}">{escape(right_pill)}</text>
    </g>

    <!-- Title & Description -->
    <text x="20" y="73" font-family="{FONT_SANS}" font-size="16.5" font-weight="700" letter-spacing="-0.2" fill="{t.text_primary}">{escape(title)}</text>
    <text x="20" y="94" font-family="{FONT_SANS}" font-size="11.5" fill="{t.text_secondary}">{escape(line1)}</text>
    <text x="20" y="111" font-family="{FONT_MONO}" font-size="10.2" fill="{t.text_muted}">{escape(line2)}</text>

    <!-- Footer Telemetry Row -->
    <line x1="20" y1="125" x2="{w - 20}" y2="125" stroke="{t.panel_stroke}" stroke-width="1" stroke-opacity="0.70"/>
    <circle cx="25" cy="141.5" r="3.8" fill="{lang_color}"/>
    <text x="34" y="145" font-family="{FONT_MONO}" font-size="10.3" fill="{t.text_secondary}">{escape(lang)}{('  ·  ' + escape(meta_text)) if meta_text else ''}{meta_tail}</text>
    <text x="{w - 20}" y="145" text-anchor="end" font-family="{FONT_MONO}" font-size="10.3" font-weight="600" fill="{accent}">{escape(action_label)}</text>
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="none" stroke="{t.card_stroke}" stroke-width="1.2"/>
</svg>
"""


def build_sparkline(weeks: list[int], x0: float, y0: float, w: float, h: float) -> tuple[str, str, tuple[float, float], tuple[float, float], int, int]:
    pts_data = weeks[-52:] if weeks else [0] * 52
    if len(pts_data) < 2:
        pts_data = [0, 0]
    max_v = max(pts_data) or 1
    avg_v = round(sum(pts_data) / len(pts_data))
    peak_idx = max(range(len(pts_data)), key=lambda i: pts_data[i])

    step_x = w / (len(pts_data) - 1)
    coords: list[tuple[float, float]] = []
    for i, val in enumerate(pts_data):
        px = x0 + i * step_x
        py = y0 + h - (val / max_v) * (h - 6) - 3
        coords.append((px, py))

    # Smooth Catmull-Rom-like quadratic/cubic path
    line_parts = [f"M {coords[0][0]:.1f} {coords[0][1]:.1f}"]
    for i in range(1, len(coords)):
        x_prev, y_prev = coords[i - 1]
        x_cur, y_cur = coords[i]
        cx_mid = (x_prev + x_cur) / 2.0
        line_parts.append(f"C {cx_mid:.1f} {y_prev:.1f}, {cx_mid:.1f} {y_cur:.1f}, {x_cur:.1f} {y_cur:.1f}")
    line_d = " ".join(line_parts)
    area_d = f"{line_d} L {coords[-1][0]:.1f} {y0 + h:.1f} L {coords[0][0]:.1f} {y0 + h:.1f} Z"
    return line_d, area_d, coords[peak_idx], coords[-1], max(pts_data), avg_v


def render_telemetry(t: Theme, data: dict[str, Any]) -> str:
    w, h = 850, 238
    gh = data["github"]
    ng = data["nuget"]
    wt = data["wakatime"]
    synced_at = data.get("synced_at", "")

    metrics = [
        ("CONTRIBUTIONS (1Y)", f"{int(gh['total_contributions']):,}", "calendar", t.accent_cyan),
        ("COMMITS (1Y)", f"{int(gh['total_commits']):,}", "active", t.accent_ice),
        ("PULL REQUESTS", f"{int(gh['total_prs']):,}", f"{int(gh['total_issues'])} issues", t.accent_violet_soft),
        ("NUGET DOWNLOADS", fmt_compact(int(ng["total_downloads"]), suffix_plus=True), f"{int(ng['package_count'])} pkgs", t.accent_mint),
        ("WAKATIME CODED", wt["label"], "verified", t.accent_violet_soft),
        ("PUBLIC REACH", f"★ {int(gh['total_stars'])}", f"{int(gh['public_repos'])} repos", t.accent_cyan),
    ]

    tiles_svg: list[str] = []
    tw, th, gx, gy = 174, 50, 12, 9
    for idx, (label, value, note, accent) in enumerate(metrics):
        col = idx % 2
        row = idx // 2
        tx = 24 + col * (tw + gx)
        ty = 54 + row * (th + gy)
        tiles_svg.append(
            f"""
    <g transform="translate({tx}, {ty})">
      <rect width="{tw}" height="{th}" rx="10" fill="{t.panel_bg}" stroke="{t.panel_stroke}" stroke-width="1"/>
      <rect x="0.5" y="12" width="2.5" height="26" rx="1.2" fill="{accent}" fill-opacity="0.80"/>
      <text x="12" y="17" font-family="{FONT_MONO}" font-size="8.6" font-weight="600" letter-spacing="0.6" fill="{t.text_muted}">{escape(label)}</text>
      <text x="12" y="38.5" font-family="{FONT_MONO}" font-size="16" font-weight="700" fill="{t.text_primary}">{escape(value)}</text>
      <text x="{tw - 10}" y="37.5" text-anchor="end" font-family="{FONT_MONO}" font-size="9.2" fill="{t.text_secondary}">{escape(note)}</text>
    </g>"""
        )

    line_d, area_d, peak_pt, last_pt, peak_v, avg_v = build_sparkline(
        gh.get("weekly_contributions", []),
        x0=414,
        y0=83,
        w=400,
        h=43,
    )

    # Language bar & legend
    langs = gh.get("languages", [])[:6]
    bar_x, bar_y, bar_w, bar_h = 414.0, 173.0, 400.0, 8.0
    total_pct = sum(float(x["percent"]) for x in langs) or 100.0
    bar_segs: list[str] = []
    cur_x = bar_x
    for i, item in enumerate(langs):
        lname = str(item["name"])
        pct = float(item["percent"])
        seg_w = (bar_w - (cur_x - bar_x)) if i == len(langs) - 1 else max(3.0, bar_w * (pct / total_pct))
        color = t.lang_colors.get(lname, t.lang_colors["Other"])
        bar_segs.append(f'<rect x="{cur_x:.1f}" y="{bar_y:.1f}" width="{seg_w:.1f}" height="{bar_h:.1f}" fill="{color}"/>')
        cur_x += seg_w

    legend_svg: list[str] = []
    for i, item in enumerate(langs):
        lname = str(item["name"])
        pct = float(item["percent"])
        color = t.lang_colors.get(lname, t.lang_colors["Other"])
        col = i % 3
        row = i // 3
        lx = 414 + col * 135
        ly = 198 + row * 15
        legend_svg.append(
            f'<circle cx="{lx + 4}" cy="{ly - 3.3}" r="3.4" fill="{color}"/>'
            f'<text x="{lx + 13}" y="{ly}" font-family="{FONT_SANS}" font-size="10.2" font-weight="500" fill="{t.text_primary}">{escape(lname)}</text>'
            f'<text x="{lx + 124}" y="{ly}" text-anchor="end" font-family="{FONT_MONO}" font-size="9.8" fill="{t.text_secondary}">{pct:.1f}%</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GeWuYou Live Engineering Telemetry">
  <defs>
    <linearGradient id="tbg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{t.card_bg}"/>
      <stop offset="100%" stop-color="{t.card_bg_alt}"/>
    </linearGradient>
    <linearGradient id="spark-fill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{t.accent_cyan}" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="{t.accent_cyan}" stop-opacity="0.01"/>
    </linearGradient>
    <linearGradient id="spark-stroke" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{t.accent_violet}"/>
      <stop offset="55%" stop-color="{t.accent_cyan}"/>
      <stop offset="100%" stop-color="{t.accent_ice}"/>
    </linearGradient>
    <clipPath id="tclip">
      <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16"/>
    </clipPath>
    <clipPath id="lang-bar-clip">
      <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4"/>
    </clipPath>
  </defs>

  <g clip-path="url(#tclip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#tbg)"/>

    <!-- Header bar -->
    <text x="24" y="29" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="1.2" fill="{t.accent_cyan}">TELEMETRY // LIVE ENGINEERING PULSE</text>
    <text x="{w - 24}" y="29" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" fill="{t.text_muted}">工程遥测 · SYNCED {escape(synced_at)}</text>
    <line x1="24" y1="41" x2="{w - 24}" y2="41" stroke="{t.panel_stroke}" stroke-width="1" stroke-opacity="0.75"/>

    <!-- Left 2x3 Metric Tiles -->
    {''.join(tiles_svg)}

    <!-- Right Top: 52-Week Activity Sparkline -->
    <rect x="402" y="54" width="424" height="84" rx="10" fill="{t.panel_bg}" stroke="{t.panel_stroke}" stroke-width="1"/>
    <text x="414" y="70" font-family="{FONT_MONO}" font-size="8.8" font-weight="600" letter-spacing="0.7" fill="{t.text_muted}">52-WEEK CONTRIBUTION PULSE</text>
    <text x="814" y="70" text-anchor="end" font-family="{FONT_MONO}" font-size="8.8" font-weight="600" fill="{t.accent_ice}">PEAK {peak_v}/wk · AVG {avg_v}/wk</text>
    <line x1="414" y1="94" x2="814" y2="94" stroke="{t.grid_line}" stroke-width="0.9" stroke-dasharray="3 4"/>
    <line x1="414" y1="112" x2="814" y2="112" stroke="{t.grid_line}" stroke-width="0.9" stroke-dasharray="3 4"/>
    <path d="{area_d}" fill="url(#spark-fill)"/>
    <path d="{line_d}" fill="none" stroke="url(#spark-stroke)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="{peak_pt[0]:.1f}" cy="{peak_pt[1]:.1f}" r="4.2" fill="none" stroke="{t.accent_violet}" stroke-width="1.4"/>
    <circle cx="{last_pt[0]:.1f}" cy="{last_pt[1]:.1f}" r="3.4" fill="{t.accent_mint}" stroke="{t.panel_bg}" stroke-width="1.2"/>

    <!-- Right Bottom: Public Language Footprint -->
    <rect x="402" y="146" width="424" height="76" rx="10" fill="{t.panel_bg}" stroke="{t.panel_stroke}" stroke-width="1"/>
    <text x="414" y="163" font-family="{FONT_MONO}" font-size="8.8" font-weight="600" letter-spacing="0.7" fill="{t.text_muted}">PUBLIC CODEBASE FOOTPRINT</text>
    <text x="814" y="163" text-anchor="end" font-family="{FONT_MONO}" font-size="8.8" fill="{t.text_muted}">non-fork repos</text>
    <g clip-path="url(#lang-bar-clip)">
      {''.join(bar_segs)}
    </g>
    {''.join(legend_svg)}

    {corner_brackets(w, h, t.accent_cyan, pad=10, size=10, opacity=0.35)}
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="none" stroke="{t.card_stroke}" stroke-width="1.2"/>
</svg>
"""


def render_stack(t: Theme) -> str:
    w, h = 850, 174
    quadrants = [
        ("GAME & RUNTIME", t.accent_cyan, ["C# / .NET 10", "Godot 4.8", "CQRS · Arch ECS", "Shaders & VFX"]),
        ("AGENT SYSTEMS", t.accent_violet, ["Python", "Agent Harness", "Worktree Pools", "Multi-Agent CI"]),
        ("INFRA & SYSTEMS", t.accent_ice, ["Go · TypeScript", "Docker / Compose", "Gitea & GH Actions", "Linux · Shell"]),
        ("CRAFT & TOOLING", t.accent_mint, ["NuGet · SourceGen", "YAML / Schema", "OpenAPI 3.1", "Docs & Tutorials"]),
    ]

    quad_svg: list[str] = []
    qw, qh, gap = 193, 104, 10
    for idx, (title, accent, items) in enumerate(quadrants):
        qx = 24 + idx * (qw + gap)
        qy = 54
        rows = []
        for r_idx, item in enumerate(items):
            iy = 41 + r_idx * 17
            rows.append(
                f'<rect x="14" y="{iy - 6.5}" width="4" height="4" rx="1" fill="{accent}" fill-opacity="0.80"/>'
                f'<text x="25" y="{iy}" font-family="{FONT_SANS}" font-size="11.2" font-weight="500" fill="{t.text_primary}">{escape(item)}</text>'
            )
        quad_svg.append(
            f"""
    <g transform="translate({qx}, {qy})">
      <rect width="{qw}" height="{qh}" rx="10" fill="{t.panel_bg}" stroke="{t.panel_stroke}" stroke-width="1"/>
      <rect x="14" y="0.5" width="42" height="2.4" rx="1.2" fill="{accent}" fill-opacity="0.90"/>
      <text x="14" y="21" font-family="{FONT_MONO}" font-size="9.2" font-weight="700" letter-spacing="0.8" fill="{accent}">{escape(title)}</text>
      <line x1="14" y1="28" x2="{qw - 14}" y2="28" stroke="{t.panel_stroke}" stroke-width="0.8" stroke-opacity="0.65"/>
      {''.join(rows)}
    </g>"""
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GeWuYou Core Capabilities and Tech Stack">
  <defs>
    <linearGradient id="sbg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{t.card_bg}"/>
      <stop offset="100%" stop-color="{t.card_bg_alt}"/>
    </linearGradient>
    <clipPath id="sclip">
      <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16"/>
    </clipPath>
  </defs>

  <g clip-path="url(#sclip)">
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="url(#sbg)"/>
    <text x="24" y="29" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="1.2" fill="{t.accent_cyan}">CAPABILITIES // CORE ARCHITECTURE &amp; TOOLING</text>
    <text x="{w - 24}" y="29" text-anchor="end" font-family="{FONT_SANS}" font-size="10.5" fill="{t.text_muted}">核心技术版图</text>
    <line x1="24" y1="41" x2="{w - 24}" y2="41" stroke="{t.panel_stroke}" stroke-width="1" stroke-opacity="0.75"/>
    {''.join(quad_svg)}
    {corner_brackets(w, h, t.accent_cyan, pad=10, size=10, opacity=0.35)}
  </g>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="none" stroke="{t.card_stroke}" stroke-width="1.2"/>
</svg>
"""


def link_icon_svg(kind: str, color: str) -> str:
    if kind == "docs":
        return (
            f'<path d="M12 11.5 H20 M12 15.5 H20 M12 19.5 H17" stroke="{color}" stroke-width="1.4" stroke-linecap="round"/>'
            f'<rect x="9.5" y="8.5" width="13" height="15" rx="2" fill="none" stroke="{color}" stroke-width="1.3"/>'
        )
    if kind == "nuget":
        return (
            f'<path d="M16 9 L22 12.2 L16 15.4 L10 12.2 Z" fill="{color}" fill-opacity="0.22" stroke="{color}" stroke-width="1.3" stroke-linejoin="round"/>'
            f'<path d="M10 12.2 V19 L16 22.2 L22 19 V12.2" fill="none" stroke="{color}" stroke-width="1.3" stroke-linejoin="round"/>'
        )
    if kind == "tutorials":
        return (
            f'<rect x="9.5" y="10.5" width="13" height="11" rx="2" fill="none" stroke="{color}" stroke-width="1.3"/>'
            f'<path d="M12.5 14 L15 16 L12.5 18" fill="none" stroke="{color}" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<line x1="16.2" y1="18" x2="19.5" y2="18" stroke="{color}" stroke-width="1.35" stroke-linecap="round"/>'
        )
    # email
    return (
        f'<rect x="9.5" y="10.5" width="13" height="11" rx="2" fill="none" stroke="{color}" stroke-width="1.3"/>'
        f'<path d="M10.2 11.5 L16 16.2 L21.8 11.5" fill="none" stroke="{color}" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def render_link_pill(t: Theme, kind: str, label: str, width: int, accent: str) -> str:
    h = 34
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{h}" viewBox="0 0 {width} {h}" role="img" aria-label="{escape(label)}">
  <rect x="0.8" y="0.8" width="{width - 1.6}" height="{h - 1.6}" rx="17" fill="{t.chip_bg}" stroke="{t.chip_stroke}" stroke-width="1.1"/>
  <g transform="translate(7, 1)">
    {link_icon_svg(kind, accent)}
  </g>
  <text x="38" y="20.8" font-family="{FONT_MONO}" font-size="11.2" font-weight="600" fill="{t.text_primary}">{escape(label)}</text>
</svg>
"""


def render_footer(t: Theme) -> str:
    w, h = 850, 44
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Footer">
  <line x1="16" y1="22" x2="246" y2="22" stroke="{t.panel_stroke}" stroke-width="1" stroke-opacity="0.85"/>
  <line x1="604" y1="22" x2="{w - 16}" y2="22" stroke="{t.panel_stroke}" stroke-width="1" stroke-opacity="0.85"/>
  <line x1="16" y1="16" x2="16" y2="28" stroke="{t.accent_cyan}" stroke-width="1.3" stroke-opacity="0.65"/>
  <line x1="{w - 16}" y1="16" x2="{w - 16}" y2="28" stroke="{t.accent_cyan}" stroke-width="1.3" stroke-opacity="0.65"/>
  <polygon points="258,22 262,18 266,22 262,26" fill="{t.accent_cyan}" fill-opacity="0.75"/>
  <polygon points="584,22 588,18 592,22 588,26" fill="{t.accent_violet}" fill-opacity="0.75"/>
  <text x="425" y="25.5" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.2" font-weight="600" letter-spacing="1.4" fill="{t.text_muted}">END // BUILD WITH PRECISION · 格物致用</text>
</svg>
"""


def generate_all_assets(data: dict[str, Any]) -> list[Path]:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    avatar_uri = load_avatar_data_uri()
    gh = data["github"]
    ng = data["nuget"]
    repos = gh.get("repos", {})

    gfw = repos.get("GFramework", {"stars": 12, "forks": 5, "tag": "v3.2.0"})
    har = repos.get("gewuyou-harness", {"stars": 2, "forks": 0, "tag": ""})
    tpl = repos.get("GFramework-Godot-Template", {"stars": 5, "forks": 2, "tag": ""})
    tut = repos.get("gewuyou-tutorial", {"stars": 11, "forks": 0, "tag": ""})

    gfw_tag = gfw.get("tag") or ng.get("latest_version") or "v3.2.0"
    if gfw_tag and not gfw_tag.startswith("v"):
        gfw_tag = f"v{gfw_tag}"
    nuget_short = fmt_compact(int(ng["total_downloads"]), suffix_plus=True)

    written: list[Path] = []
    for mode, t in THEMES.items():
        outputs: dict[str, str] = {
            f"hero-{mode}.svg": render_hero(t, data, avatar_uri),
            f"card-gframework-{mode}.svg": render_project_card(
                t=t,
                slug="gframework",
                title="GFramework",
                domain="GAME ARCHITECTURE",
                right_pill=gfw_tag,
                line1="Modular C# & Godot 4.8 (.NET 10) game architecture",
                line2="CQRS · Arch ECS · Schema Config · SourceGen · llms.txt",
                lang="C#",
                lang_color=t.lang_colors["C#"],
                meta_parts=[f"★ {gfw['stars']}", f"⑂ {gfw['forks']}"],
                highlight_meta=f"{nuget_short} NuGet",
                action_label="docs ↗",
                accent=t.accent_cyan,
            ),
            f"card-harness-{mode}.svg": render_project_card(
                t=t,
                slug="harness",
                title="gewuyou-harness",
                domain="AGENT ENGINEERING",
                right_pill="MULTI-AGENT",
                line1="Product-neutral AI coding agent orchestration harness",
                line2="Worktree pools · Team-lead · Delivery queues · Skills",
                lang="Python",
                lang_color=t.lang_colors["Python"],
                meta_parts=[f"★ {har['stars']}", "Reusable Skills"],
                action_label="repo ↗",
                accent=t.accent_violet,
            ),
            f"card-godot-template-{mode}.svg": render_project_card(
                t=t,
                slug="godot-template",
                title="GFramework-Godot-Template",
                domain="PROJECT TEMPLATE",
                right_pill="GODOT 4 · .NET",
                line1="Production Godot 4 C# template on GFramework stack",
                line2="YAML/Schema config · res:// to user:// cache · UI root",
                lang="C#",
                lang_color=t.lang_colors["C#"],
                meta_parts=[f"★ {tpl['stars']}", f"⑂ {tpl['forks']}"],
                action_label="template ↗",
                accent=t.accent_ice,
            ),
            f"card-tutorial-{mode}.svg": render_project_card(
                t=t,
                slug="tutorial",
                title="gewuyou-tutorial",
                domain="OPEN KNOWLEDGE",
                right_pill="DOCS + VIDEO",
                line1="Hands-on DevOps & self-hosted infrastructure guides",
                line2="Docker · Gitea & Actions CI/CD · Registry · Maven",
                lang="Shell / Docs",
                lang_color=t.lang_colors["Shell"],
                meta_parts=[f"★ {tut['stars']}", "Apache-2.0"],
                action_label="guides ↗",
                accent=t.accent_mint,
            ),
            f"telemetry-{mode}.svg": render_telemetry(t, data),
            f"stack-{mode}.svg": render_stack(t),
            f"link-docs-{mode}.svg": render_link_pill(t, "docs", "GFramework Docs ↗", 188, t.accent_cyan),
            f"link-nuget-{mode}.svg": render_link_pill(t, "nuget", "NuGet Packages ↗", 182, t.accent_violet),
            f"link-tutorials-{mode}.svg": render_link_pill(t, "tutorials", "Tutorials ↗", 144, t.accent_mint),
            f"link-email-{mode}.svg": render_link_pill(t, "email", "gewuyou1024@gmail.com", 218, t.accent_ice),
            f"footer-{mode}.svg": render_footer(t),
        }

        for filename, content in outputs.items():
            out_path = ASSETS_DIR / filename
            out_path.write_text(content, encoding="utf-8")
            written.append(out_path)

    return written


def render_preview_html(out_path: Path) -> None:
    def block(mode: str, bg: str, border: str, text_color: str, width_px: int, title: str) -> str:
        card_w = "49%" if width_px > 500 else "100%"
        return f"""
  <section style="margin-bottom:36px;">
    <h2 style="font-family:monospace;font-size:14px;color:#94a3b8;margin:0 0 10px 0;">{escape(title)}</h2>
    <div style="width:{width_px}px;max-width:100%;background:{bg};border:1px solid {border};border-radius:12px;padding:24px;box-sizing:border-box;color:{text_color};">
      <div style="margin-bottom:14px;"><img src="assets/hero-{mode}.svg" style="width:100%;display:block;" alt="Hero"/></div>
      <div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px 0;margin-bottom:14px;">
        <img src="assets/card-gframework-{mode}.svg" style="width:{card_w};display:block;" alt="GFramework"/>
        <img src="assets/card-harness-{mode}.svg" style="width:{card_w};display:block;" alt="gewuyou-harness"/>
        <img src="assets/card-godot-template-{mode}.svg" style="width:{card_w};display:block;" alt="GFramework-Godot-Template"/>
        <img src="assets/card-tutorial-{mode}.svg" style="width:{card_w};display:block;" alt="gewuyou-tutorial"/>
      </div>
      <div style="margin-bottom:14px;"><img src="assets/telemetry-{mode}.svg" style="width:100%;display:block;" alt="Telemetry"/></div>
      <div style="margin-bottom:16px;"><img src="assets/stack-{mode}.svg" style="width:100%;display:block;" alt="Stack"/></div>
      <div style="display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-bottom:14px;">
        <img src="assets/link-docs-{mode}.svg" style="height:34px;display:block;" alt="Docs"/>
        <img src="assets/link-nuget-{mode}.svg" style="height:34px;display:block;" alt="NuGet"/>
        <img src="assets/link-tutorials-{mode}.svg" style="height:34px;display:block;" alt="Tutorials"/>
        <img src="assets/link-email-{mode}.svg" style="height:34px;display:block;" alt="Email"/>
      </div>
      <div><img src="assets/footer-{mode}.svg" style="width:100%;display:block;" alt="Footer"/></div>
    </div>
  </section>"""

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>GeWuYou GitHub Profile Preview</title>
</head>
<body style="background:#05080f;padding:24px;margin:0;">
  {block("dark", "#0d1117", "#30363d", "#e6edf3", 896, "GITHUB DARK MODE (896px container)")}
  {block("light", "#ffffff", "#d0d7de", "#1f2328", 896, "GITHUB LIGHT MODE (896px container)")}
  {block("dark", "#0d1117", "#30363d", "#e6edf3", 390, "GITHUB MOBILE DARK (390px container)")}
</body>
</html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate dual-theme GitHub profile SVGs.")
    parser.add_argument("--offline", action="store_true", help="Render from local snapshot without network calls.")
    parser.add_argument("--preview-html", type=Path, default=None, help="Write standalone preview HTML to path.")
    args = parser.parse_args()

    data = collect_data(offline=args.offline)
    written = generate_all_assets(data)
    print(f"Generated {len(written)} SVG assets (synced_at={data.get('synced_at')}).")
    if args.preview_html:
        render_preview_html(args.preview_html)
        print(f"Wrote preview HTML to {args.preview_html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
