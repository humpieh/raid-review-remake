"""A raid's abilities from the game's own Dungeon Journal: the prep of a new tier.

Warcraft's journal tables are published as DB2 exports by wago.tools. For one raid (its JournalInstance id) this
lists, in the journal's order, each encounter's stages, creatures and abilities with the ability's spell id, the
journal's text on it, and the flags and difficulty mask as the table holds them. It is the first half of a tier
review (docs/development.md): the candidates to look at. The second half is the guild's own logs: an id is
confirmed in the rule tester before a rule counts it (docs/adding-a-mechanic.md), because a test realm's build
can change before release and the journal's spell is often not the id the combat log carries for the damage.

In FILE, the block between the lines `<!-- journal: start -->` and `<!-- journal: end -->` is replaced; the rest
of the file is left alone. The tables are cached under the temp folder, by build.

    uv run python scripts/dev/journal_abilities.py docs/the-worldcore.md --instance 1327 --build 12.2.0.71509
"""
import argparse
import csv
import html
import os
import pathlib
import re
import sys
import urllib.request
from collections import Counter

BASE = "https://wago.tools/db2"
CACHE = pathlib.Path(os.environ.get("TEMP") or "/tmp") / "opencode" / "journal-cache"
START, END = "<!-- journal: start -->", "<!-- journal: end -->"
ROLES = ("Overview", "Tanks", "Damage Dealers", "Healers")
# What the journal's own difficulty notes mean, in the game's ids: 14 Normal, 15 Heroic, 16 Mythic, 17 Looking For
# Raid. "$[!16 ...]" (or "$[!15,16 ...]") holds text that applies on those difficulties and up; "$?diff16[a][]"
# text for those difficulties alone; "$?diff15|diff16[a][b]" one text there and another elsewhere.
DIFFICULTY = {"14": "Normal", "15": "Heroic", "16": "Mythic", "17": "Looking For Raid"}


def table(name: str, build: str) -> list[dict]:
    """One DB2 table of a client build, as dicts keyed by the column names (cached)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{name}-{build}.csv"
    if not path.exists():
        req = urllib.request.Request(f"{BASE}/{name}/csv?build={build}", headers={"User-Agent": "raid-review"})
        with urllib.request.urlopen(req, timeout=180) as answer:
            path.write_bytes(answer.read())
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def difficulties(codes: str, upward: bool) -> str:
    """The difficulties a journal note names ("15|16", "15,16"), in words. `upward`: it applies on them and on
    every harder one."""
    ids = [c.strip() for c in re.split(r"[|,]", codes)]
    if upward and "14" in ids:
        return "Normal and up"
    if upward and "15" in ids:
        return "Heroic and Mythic"
    return " and ".join(DIFFICULTY.get(c, "difficulty " + c) for c in ids)


def plain(text: str) -> str:
    """The journal's text without its markup: HTML tags; WoW's colour and link codes (a linked spell keeps its
    name and id); the tokens the client fills in (amounts, durations: an X); and its difficulty notes as words."""
    text = html.unescape(text or "")
    text = re.sub(r"\|c[0-9A-Fa-f]{8}\|Hspell:(\d+)\|h\[([^\]]*)\]\|h\|r", r"\2 (\1)", text)
    text = re.sub(r"\|c[0-9A-Fa-f]{8}\|H[^|]*\|h\[([^\]]*)\]\|h\|r", r"\1", text)
    text = re.sub(r"\|r", "", text)
    text = re.sub(r"<[^>]+>", " ", text)

    def note(match, upward: bool) -> str:
        codes = match.group(1).replace("diff", "")
        there = match.group(2).strip(" $")
        other = "" if upward else (match.group(3) or "").strip(" $")
        if not upward and other:
            return f" ({difficulties(codes, False)}: {there}; otherwise: {other}) "
        return f" ({difficulties(codes, upward)}: {there}) "

    text = re.sub(r"\$\?diff(\d+(?:\|diff\d+)*)\s*\[([^\]]*)\](?:\s*\[([^\]]*)\])?",
                  lambda m: note(m, False), text, flags=re.IGNORECASE)
    text = re.sub(r"\$\[!([\d,]+)\s+([^\]]*)\]", lambda m: note(m, True), text)
    text = re.sub(r"\$\[!([\d,]+)\s+", lambda m: f"({difficulties(m.group(1), True)}: ", text)   # never closed
    text = re.sub(r"\$\{[^}]*\}", "X", text)
    text = re.sub(r"\$\d+[A-Za-z]*\d*", "X", text)
    text = re.sub(r"\$[@A-Za-z]+:?\d*;?", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def marked(section: dict) -> str:
    """The table's own flags and difficulty mask, when they aren't the plain ones (0, all difficulties). Printed as
    they stand: in the build this was written against they don't separate Mythic-only abilities (Keth'rezar's
    Writhing Madness carries them on every difficulty), so the text's own difficulty notes are what to go by."""
    flags, mask = int(section["Flags"]), section["DifficultyMask"]
    return "" if (flags, mask) == (0, "-1") else f" *(flags {flags}, difficulty mask {mask})*"


def render(blocks: list[str], nodes: list[dict], spells: dict, generic: set = frozenset(), depth: int = 0) -> None:
    """One level of the journal's tree, indented: a stage, a creature, or an ability with its id and text. An
    ability's name is its spell's; the journal's own title for it follows in brackets when it says more than
    "Section N" or a title it gives several abilities (`generic`). Where the journal gives no text, the spell's
    own description stands in."""
    bullet = "  " * depth + "- "
    for node in nodes:
        title, body = plain(node["Title_lang"]), plain(node["BodyText_lang"])
        spell = int(node["SpellID"] or 0)
        entry = spells.get(str(spell), {})
        if spell and not body:
            body = plain(entry.get("Description_lang"))
        if spell:
            own = plain(node["Title_lang"])
            title = entry.get("Name_lang") or own or f"spell {spell}"
            if own and own != title and not re.fullmatch(r"Section \d+", own) and own not in generic:
                title = f"{title} [{own}]"
        if not spell and (re.fullmatch(r"Section \d+", title) or not title):
            title = f"section {node['ID']}"
        if not spell and title in ROLES:
            if body:
                blocks.append(f"{bullet}*{title}*: {body}")
        elif spell:
            blocks.append(f"{bullet}**{title}** — {spell}{marked(node)} — {body}" if body else
                          f"{bullet}**{title}** — {spell}{marked(node)}")
        else:
            blocks.append(f"{bullet}**{title}**{marked(node)}" + (f": {body}" if body else ""))
        blocks.append("")
        render(blocks, node["_children"], spells, generic, depth + 1)


def sheet(instance: int, build: str) -> tuple[str, Counter]:
    journal = table("JournalInstance", build)
    name = next((r["Name_lang"] for r in journal if r["ID"] == str(instance)), f"instance {instance}")
    encounters = sorted((r for r in table("JournalEncounter", build) if r["JournalInstanceID"] == str(instance)),
                        key=lambda r: int(r["OrderIndex"]))
    ids = {r["ID"] for r in encounters}
    sections = [r for r in table("JournalEncounterSection", build) if r["JournalEncounterID"] in ids]
    wanted = {r["SpellID"] for r in sections if r["SpellID"] not in ("", "0")}
    spells = {r["ID"]: r for r in table("Spell", build) if r["ID"] in wanted}
    by_parent: dict[str, list[dict]] = {}
    for s in sections:
        by_parent.setdefault(s["ParentSectionID"], []).append(s)
    for children in by_parent.values():
        children.sort(key=lambda r: (int(r["OrderIndex"]), int(r["ID"])))
    for s in sections:
        s["_children"] = by_parent.get(s["ID"], [])
    blocks = [f"### The Dungeon Journal's list: {name} (client build {build})", "",
              "From the game's own tables (wago.tools, DB2 export of that build), by `scripts/dev/journal_abilities.py`. "
              "The text is the journal's. An id here is a candidate until a pull of the guild's own confirms it in "
              "the rule tester.", ""]
    for encounter in encounters:
        blocks += [f"#### {encounter['Name_lang']} (encounter {encounter['OrderIndex']})", ""]
        titled: dict[str, set] = {}
        for s in sections:
            if s["JournalEncounterID"] == encounter["ID"] and s["SpellID"] not in ("", "0"):
                titled.setdefault(s["Title_lang"].strip(), set()).add(s["SpellID"])
        generic = {title for title, ids_ in titled.items() if len(ids_) > 1}
        render(blocks, [s for s in by_parent.get("0", []) if s["JournalEncounterID"] == encounter["ID"]],
               spells, generic)
    kinds = Counter((s["Type"], s["Flags"], s["DifficultyMask"]) for s in sections)
    return "\n".join(blocks).rstrip() + "\n", kinds


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("file", type=pathlib.Path)
    parser.add_argument("--instance", type=int, required=True, help="the raid's JournalInstance id")
    parser.add_argument("--build", required=True, help="the client build the tables come from")
    parser.add_argument("--summary", action="store_true",
                        help="also print, per (type, flags, difficulty mask), how many sections there are")
    args = parser.parse_args()
    text, kinds = sheet(args.instance, args.build)
    if args.summary:
        for key, n in sorted(kinds.items(), key=lambda kv: (int(kv[0][0]), int(kv[0][1]))):
            print(f"type {key[0]}, flags {key[1]}, mask {key[2]}: {n}", file=sys.stderr)
    doc = args.file.read_text(encoding="utf-8")
    if START not in doc or END not in doc:
        print(f"{args.file} needs the lines {START} and {END}", file=sys.stderr)
        return 2
    head, _, rest = doc.partition(START)
    _, _, tail = rest.partition(END)
    args.file.write_text(f"{head}{START}\n{text}{END}{tail}", encoding="utf-8", newline="\n")
    print(f"{args.file}: journal block written ({len(text):,} characters)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
