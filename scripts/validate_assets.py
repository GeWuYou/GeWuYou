#!/usr/bin/env python3
"""Validate generated GitHub profile SVG assets, security hygiene, and README links."""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
README_PATH = ROOT / "README.md"

ALLOWED_SVG_URLS = {
    "http://www.w3.org/2000/svg",
    "http://www.w3.org/1999/xlink",
}

FORBIDDEN_PATTERNS = [
    r"<script\b",
    r"<foreignObject\b",
    r"\bonload\s*=",
    r"\bonerror\s*=",
    r"javascript:",
    r"@import\b",
]

# Private repository names that must never appear in public profile files
PRIVATE_LEAK_TOKENS = [
    "coregrid",
    "neonfrontline",
    "emberdelve",
    "mistboundcaravan",
    "harness-adapters",
    "nonsenseplant",
]


def check_svg_files(errors: list[str]) -> set[str]:
    svg_files = sorted(ASSETS_DIR.glob("*.svg"))
    if not svg_files:
        errors.append("No .svg files found under assets/.")
        return set()

    names: set[str] = set()
    for path in svg_files:
        names.add(path.name)
        text = path.read_text(encoding="utf-8")

        try:
            tree = ET.parse(path)
            root = tree.getroot()
        except ET.ParseError as exc:
            errors.append(f"{path.name}: XML parse error: {exc}")
            continue

        for attr in ("width", "height", "viewBox"):
            if not root.attrib.get(attr):
                errors.append(f"{path.name}: missing root attribute '{attr}'")

        for pat in FORBIDDEN_PATTERNS:
            if re.search(pat, text, re.IGNORECASE):
                errors.append(f"{path.name}: forbidden pattern matched: {pat}")

        for url in re.findall(r"https?://[^\s\"'<>)]+", text, re.IGNORECASE):
            if url not in ALLOWED_SVG_URLS:
                errors.append(f"{path.name}: disallowed external URL inside SVG: {url}")

        if path.name in ("hero-dark.svg", "hero-light.svg"):
            if "data:image/jpeg;base64," not in text:
                errors.append(f"{path.name}: missing embedded base64 JPEG avatar")
            if "prefers-reduced-motion" not in text:
                errors.append(f"{path.name}: missing prefers-reduced-motion rule")

    # Verify dark/light pairing
    for name in sorted(names):
        if name.endswith("-dark.svg"):
            counterpart = name.replace("-dark.svg", "-light.svg")
            if counterpart not in names:
                errors.append(f"Missing light counterpart for {name}: expected {counterpart}")
        elif name.endswith("-light.svg"):
            counterpart = name.replace("-light.svg", "-dark.svg")
            if counterpart not in names:
                errors.append(f"Missing dark counterpart for {name}: expected {counterpart}")

    return names


def check_readme_links(errors: list[str]) -> None:
    if not README_PATH.exists():
        errors.append("README.md not found.")
        return

    text = README_PATH.read_text(encoding="utf-8")
    for pat in FORBIDDEN_PATTERNS:
        if re.search(pat, text, re.IGNORECASE):
            errors.append(f"README.md: forbidden pattern matched: {pat}")

    refs = re.findall(r"(?:srcset|src)=[\"'](\./assets/[^\"']+)[\"']", text)
    if not refs:
        errors.append("README.md: no ./assets/ references found.")
    for rel in refs:
        target = ROOT / rel[2:]
        if not target.exists():
            errors.append(f"README.md: broken asset reference '{rel}'")


def check_privacy_leaks(errors: list[str]) -> None:
    scan_paths: list[Path] = [README_PATH]
    scan_paths.extend(ASSETS_DIR.glob("*.svg"))
    scan_paths.extend((ROOT / "data").glob("*.json"))
    scan_paths.extend((ROOT / "scripts").glob("*.py"))
    scan_paths.extend((ROOT / ".github" / "workflows").glob("*.yml"))

    for path in scan_paths:
        if not path.exists() or path.resolve() == Path(__file__).resolve():
            continue
        low = path.read_text(encoding="utf-8", errors="ignore").lower()
        for token in PRIVATE_LEAK_TOKENS:
            if token in low:
                errors.append(f"{path.relative_to(ROOT)}: private repository token leaked: '{token}'")


def main() -> int:
    errors: list[str] = []
    svg_names = check_svg_files(errors)
    check_readme_links(errors)
    check_privacy_leaks(errors)

    if errors:
        print("VALIDATION FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"VALIDATION PASSED: {len(svg_names)} SVG assets, README links, security & privacy checks OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
