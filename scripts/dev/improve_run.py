"""Run the Improve analysis for one raider on one boss, as the tab would, and print a compact summary.

    .venv\\Scripts\\python.exe scripts\\dev\\improve_run.py <raider> "<boss>" [--json out.json] [--section build,refs,cds,phases,windows,ramp,dots,am] [-v]

Prints WCL points spent and time taken first. Like the tab, it saves the reference group (reused for 7
days) but not the result, so the tab still shows its last saved one. Use --json to keep the full result
for a closer look rather than re-running (each run costs WCL points). Don't run it while an import or an
Improve run is going on in the app: WCL budget, and the same reference rows.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # names like Lolaé; the console codepage is cp1252

from app.guild_cli import per_guild
per_guild(__file__, fan_out=False)   # --guild <id>, else the guild the app shows
from app.database import SessionLocal
from app.models import Raider
from app.services.improve import run_analysis
from scripts.dev.wcltool import client, points

SECTIONS = ("build", "refs", "cds", "phases", "windows", "ramp", "dots", "am")
FLAGGED = ("worse", "better", "different")      # the rest ("normal", "spread") only with --json


def rng(x, fmt="{:.0f}", unit=""):
    f = x.get("fmt", fmt)
    return f"you {f.format(x['mine'])}{x.get('unit', unit)}  top {f.format(x['low'])}-{f.format(x['high'])}{x.get('unit', unit)}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raider")
    ap.add_argument("boss")
    ap.add_argument("--json")
    ap.add_argument("--section", default=",".join(SECTIONS))
    ap.add_argument("-v", action="store_true", help="print progress messages")
    a = ap.parse_args()
    show = set(a.section.split(","))
    w = client()
    with SessionLocal() as db:
        rid = db.query(Raider.id).filter(Raider.name == a.raider).scalar() or sys.exit(f"no raider {a.raider!r}")
        p0, t0 = points(w)[0], time.perf_counter()
        res = run_analysis(db, rid, a.boss, progress=print if a.v else (lambda m: None), wcl=w)
        print(f"{a.raider} on {a.boss}: {time.perf_counter() - t0:.0f} s, {points(w)[0] - p0 - 1:.0f} WCL points")
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1), encoding="utf-8")

    b = res["build"]
    if "build" in show:
        print("bracket", res["bracket"], "| hero:", b["hero"], "| talents same:", b["talents_same"])
        for t in b["talents"]:
            print(f"  talent {t['name']}: {t['status']} (you {t['mine']}, {t['takers']}/{t['of']})")
    if "refs" in show:
        print(f"refs: pool {res['pool']}, kept {len(res['references'])}, dropped {len(res['dropped'])}")
        for d in res["dropped"]:
            print("  dropped", d["name"], "-", "; ".join(d["flags"]))
    rot = res.get("rotation") or {}
    if "cds" in show and rot.get("cooldowns"):
        print(f"cooldowns (pulls {rot.get('pulls')}, horizon {rot.get('horizon_s')} s):")
        for x in rot["cooldowns"]:
            print(f"  {x['label']} /{x['cooldown_s']:.0f}s  {rng(x, unit='%')}  {x['verdict']}")
    if "phases" in show:
        for p in rot.get("phases", []):
            print(f"phase {p['name']} (pulls {p['pulls']}, refs {p['refs']}):")
            for f in p["findings"][:8]:
                print(f"  {f['verdict']}: {f['label']}  {rng(f)}")
    cw = rot.get("windows")
    if "windows" in show and cw:
        print("cd windows:", *(f"{k} {rng(cw[k], unit='%')}" for k in ("share", "capped") if cw.get(k)))
        for x in [a for a in cw["abilities"] if a["verdict"] in FLAGGED][:10]:
            print(f"  {x['label']}: inside {x['inside']['mine']:.1f} vs {x['inside']['low']:.1f}-{x['inside']['high']:.1f}  {x['verdict']}")
        for x in cw["pool"] + cw["stacked"]:
            if x["verdict"] in FLAGGED:
                print(f"  {x['label']}  {rng(x)}  {x['verdict']}")
    if "ramp" in show:
        for h in rot.get("ramp") or []:
            print(f"ramp before {h['label']} ({h['mine_hits']} hits, {h['refs']} healers):")
            for x in h["rows"][:8]:
                print(f"  {x['label']}  {rng(x)}  {x['verdict']}")
    if "dots" in show:
        for d in rot.get("dots") or []:
            print(f"DoT drops: {d['label']} on {d['target']}")
            for x in d["drops"]:
                ref = x["refresh"]
                print(f"  drops ~{x['drop_s']}s back ~{x['back_s']}s  you {x['mine']}/{x['of']}  top {x['top']}/{x['top_of']}"
                      + (f"  top refresh {ref['low']}-{ref['high']}s (med {ref['median']}, {ref['n']} kills)" if ref else ""))
    if "am" in show and rot.get("am"):
        am = rot["am"]
        if "too_little" in am:
            print(f"active mitigation: not judged, tanked a median {am['too_little']} s over {am['of']} pulls")
        else:
            print(f"active mitigation while tanking ({am['pulls']} pulls, {am['refs']} tanks):")
        for x in am.get("rows", []):
            print(f"  {x['label']}  {rng(x)}  {x['verdict']}")


if __name__ == "__main__":
    main()
