"""Find out which LiveTour panorama shows which scene, so the page can move the tour there.

    uv run python -m agent.tour_map        -> writes web/tour_map.json

Run it again whenever the team adds, replaces or renames panoramas in iStaging. Panoramas are
matched to tour/scenes.json by name; check the printed table. It reads the same public data the
tour page itself loads, which iStaging doesn't document, so it may need a fix if they change it.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request

from rapidfuzz import fuzz

from agent.config import PROJECT_ROOT, settings
from agent.kg import load_scenes

API = "https://vrcam-prod-api.istaging.com/api/v2/buildings/openLink/"
OUT = PROJECT_ROOT / "web" / "tour_map.json"
MIN_SCORE = 80


def _plain(name: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", name.lower()))


def _score(panorama: str, scene: str) -> float:
    """Name similarity; a shortened name ("Outside") fits the longer one, different numbers never do."""
    a, b = _plain(panorama), _plain(scene)
    if not a:
        return 0
    na, nb = re.findall(r"\d+", a), re.findall(r"\d+", b)
    if na and nb and na != nb:
        return 0
    if a.replace(" ", "") == b.replace(" ", ""):
        return 101
    return max(fuzz.ratio(a, b), fuzz.token_set_ratio(a, b) - 5)


def match_panoramas(scenes: list[dict], panoramas: list[dict]) -> dict[str, dict]:
    """scene id -> {"id", "name"} of its panorama; best names first, each used once."""
    pairs = sorted(
        ((_score(p["category"] or "", s["label"]), -i, -j) for i, p in enumerate(panoramas) for j, s in enumerate(scenes)),
        reverse=True,
    )
    found, used = {}, set()
    for score, i, j in pairs:
        scene, pano = scenes[-j], panoramas[-i]
        if score >= MIN_SCORE and scene["id"] not in found and pano["objectId"] not in used:
            found[scene["id"]] = {"id": pano["objectId"], "name": pano["category"]}
            used.add(pano["objectId"])
    return {s["id"]: found[s["id"]] for s in scenes if s["id"] in found}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    tour = re.search(r"[0-9a-f-]{36}", settings.livetour_url)
    if not tour:
        print("Set LIVETOUR_URL in .env first (https://livetour.istaging.com/<tour-id>).")
        return 1
    with urllib.request.urlopen(API + tour[0], timeout=30) as res:
        panoramas = json.load(res)["panoramas"]
    scenes = load_scenes()
    found = match_panoramas(scenes, panoramas)
    for s in scenes:
        print(f"{'ok     ' if s['id'] in found else 'MISSING'} {s['label']:42} <- {found.get(s['id'], {}).get('name', '-')}")
    extra = [p["category"] or p["objectId"] for p in panoramas if p["objectId"] not in {f["id"] for f in found.values()}]
    if extra:
        print("Panoramas without a scene:", ", ".join(extra))
    OUT.write_text(json.dumps({"tour": tour[0], "panoramas": found}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(found)} of {len(scenes)} scenes matched; saved {OUT}")
    return 0 if len(found) == len(scenes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
