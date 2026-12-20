"""Read WoW's combat log as it's written, for live mode: a Mythic raid pull ending
(ENCOUNTER_END, difficulty 16) is the moment to look for it on Warcraft Logs.

Only the newest WoWCombatLog*.txt in the folder is read, from where the last read stopped
(the file grows by a few hundred KB/s while raiding). The first file seen is read from its
end: what was logged before live mode was switched on isn't news. A file started later
(/combatlog off and on) is read from the start.

    10/26/2026 14:58:41.3671  ENCOUNTER_END,3101,"Kystia Manaheart",8,5,1,112820
                                            id   name               diff size kill fight ms
"""
import csv
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# WoW's combat-log difficulty ids of the raids tracked (app/difficulty.py: Heroic and Mythic): one of
# their pulls ending is the moment to look for it on Warcraft Logs.
RAID_PULL_DIFFICULTIES = {14, 16}
READ_MAX = 64 * 1024 * 1024   # never read more than this at once (e.g. after the PC slept)


class CombatLogTail:
    def __init__(self, folder: str):
        self.folder = Path(folder) if folder else None
        self.path: Optional[Path] = None
        self.pos = 0
        self._rest = b""   # a line not finished yet

    def poll(self) -> list[dict]:
        """Raid pulls (Heroic, Mythic) that ended since the last poll: {"name", "kill", "fight_ms"}."""
        if not self.folder:
            return []
        try:
            newest = max(self.folder.glob("WoWCombatLog*.txt"), key=lambda p: p.stat().st_mtime, default=None)
            if newest is None:
                return []
            size = newest.stat().st_size
            if newest != self.path:
                self.pos = size if self.path is None else 0
                self.path, self._rest = newest, b""
            if size < self.pos:   # the file was replaced
                self.pos, self._rest = 0, b""
            if size == self.pos:
                return []
            with open(newest, "rb") as f:
                f.seek(self.pos)
                data = f.read(min(size - self.pos, READ_MAX))
            self.pos += len(data)
        except OSError as exc:
            logger.warning("Combat log read failed: %s", exc)
            return []
        *lines, self._rest = (self._rest + data).split(b"\n")
        ends = []
        for line in lines:
            if b"ENCOUNTER_END," not in line:
                continue
            fields = next(csv.reader([line.decode("utf-8", "replace").split("  ", 1)[-1].strip()]))
            if len(fields) >= 7 and fields[0] == "ENCOUNTER_END" and fields[3] in {str(d) for d in RAID_PULL_DIFFICULTIES}:
                ends.append({"name": fields[2], "kill": fields[5] == "1", "fight_ms": int(fields[6] or 0)})
        return ends
