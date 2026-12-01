"""Fix the "btn" of every guide item from data/layout.json and report unknown actions.

Usage: python3 normalize_guides.py [--check]
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).parent
GLYPH = {"X": "X", "Y": "Y", "B": "B", "A": "A", "U": "↑", "R": "→", "D": "↓", "L": "←"}
check_only = "--check" in sys.argv

layout = json.loads((ROOT / "data/layout.json").read_text(encoding="utf-8"))
shared = {}
for slot, info in layout["shared"].items():
    side, key = slot.split("_")
    trig = "LT→RT" if side == "LT" else "RT→LT"
    shared[info["name"]] = f"{trig}+{GLYPH[key]}"

problems = 0
for job in layout["jobs"]:
    path = ROOT / "data/guides" / f"{job['id']}.json"
    if not path.exists():
        print(f"{job['id']}: guide missing")
        continue
    btns = dict(shared)
    for set_name, slots in job["sets"].items():
        for slot, info in slots.items():
            side, key = slot.split("_")
            trig = side if set_name == "principal" else f"{side}×2"
            btns[info["name"]] = f"{trig}+{GLYPH[key]}"
    guide = json.loads(path.read_text(encoding="utf-8"))
    fixed = 0

    def walk(node, where):
        global problems
        nonlocal_fixed = 0
        if isinstance(node, dict):
            if "acao" in node:
                name = node["acao"]
                if name in btns:
                    if node.get("btn") != btns[name]:
                        nonlocal_fixed += 1
                        node["btn"] = btns[name]
                elif where != "transformacoes":
                    print(f"{job['id']}: unknown action {name!r} in {where}")
                    problems += 1
            for k, v in node.items():
                nonlocal_fixed += walk(v, where if where else k)
        elif isinstance(node, list):
            for v in node:
                nonlocal_fixed += walk(v, where)
        return nonlocal_fixed

    for section in ("plugin_on", "plugin_off", "transformacoes", "niveis"):
        fixed += walk(guide.get(section), section)
    if fixed and not check_only:
        path.write_text(json.dumps(guide, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{job['id']}: {fixed} btn fixed{' (not written)' if check_only else ''}")

sys.exit(1 if problems else 0)
