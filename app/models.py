from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Tier(Base):
    __tablename__ = "tiers"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    wcl_zone_id = Column(Integer, unique=True, nullable=False)
    is_current = Column(Boolean, nullable=False, default=False)
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)

    reports = relationship("Report", back_populates="tier")


class Raider(Base):
    __tablename__ = "raiders"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    role = Column(String(20), nullable=True)       # tank / healer / dps
    class_name = Column(String(50), nullable=True)
    spec_name = Column(String(50), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)

    deaths = relationship("Death", back_populates="raider")
    cast_events = relationship("CastEvent", back_populates="raider")
    notes = relationship("RaiderNote", back_populates="raider")
    status = relationship("RaiderStatus", back_populates="raider", uselist=False)


class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True)
    wcl_code = Column(String(50), unique=True, nullable=False)
    tier_id = Column(Integer, ForeignKey("tiers.id"), nullable=False, index=True)
    title = Column(String(200), nullable=True)
    report_date = Column(DateTime, nullable=True, index=True)
    ingested_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    tier = relationship("Tier", back_populates="reports")
    fights = relationship("Fight", back_populates="report")


class Fight(Base):
    __tablename__ = "fights"

    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=False, index=True)
    wcl_fight_id = Column(Integer, nullable=False)
    boss_name = Column(String(100), nullable=False, index=True)
    difficulty = Column(Integer, nullable=True)
    is_kill = Column(Boolean, nullable=False, default=False)
    is_wipe_wipe = Column(Boolean, nullable=False, default=False)
    pull_number = Column(Integer, nullable=True)    # sequential per boss within the report
    duration_ms = Column(BigInteger, nullable=True)
    start_time_ms = Column(BigInteger, nullable=True)   # ms since report start
    end_time_ms = Column(BigInteger, nullable=True)
    # Progression (WCL): fight_pct = overall progress remaining (what WCL shows, 0 on a
    # kill), boss_pct = boss HP % left; last_phase = WCL phase id reached;
    # phase_starts = JSON [[phase_id, ms since report start], ...].
    encounter_id = Column(Integer, nullable=True)
    fight_pct = Column(Float, nullable=True)
    boss_pct = Column(Float, nullable=True)
    last_phase = Column(Integer, nullable=True)
    phase_starts = Column(Text, nullable=True)
    wipe_called_ms = Column(BigInteger, nullable=True)
    # When the boss's soak cast landed (a mechanic's `soak`, e.g. Ula'tek's slam):
    # JSON [ms since report start, ...]. Splashes around it are the soak, not a mistake.
    soak_times = Column(Text, nullable=True)
    # Lost to a wipe trigger (app/mechanics.py WIPE_TRIGGERS, e.g. a viper on Ula'tek): when (ms since
    # report start), which trigger, and its cause (a WipeTrigger.causes key; null = cause unknown).
    # Players put on the record for it: wipe_blames.
    lost_at_ms = Column(BigInteger, nullable=True)
    lost_to = Column(String(50), nullable=True)
    lost_cause = Column(String(30), nullable=True)
    # The trigger loses the pull only at a wipe limit of at least this many deaths (app/death_limit.py):
    # 1 + the deaths before the NPC's first hit. Stored for every trigger, cut at query time.
    lost_from_deaths = Column(Integer, nullable=True)

    __table_args__ = (UniqueConstraint("report_id", "wcl_fight_id", name="uq_fight_report_wcl"),)

    report = relationship("Report", back_populates="fights")
    deaths = relationship("Death", back_populates="fight")
    cast_events = relationship("CastEvent", back_populates="fight")


class Death(Base):
    """The first 5 deaths per pull (MAX_DEATH_LIMIT; a battle-rezzed player dying again counts again), plus any Spirit of Redemption
    before the 5th; the wipe limit (app/death_limit.py) picks how many count."""
    __tablename__ = "deaths"

    id = Column(Integer, primary_key=True)
    fight_id = Column(Integer, ForeignKey("fights.id"), nullable=False, index=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    report_code = Column(String(50), nullable=False)    # denormalised for deep-link building
    death_order = Column(Integer, nullable=False)        # 1-5 within the pull; 0 = Spirit of Redemption (not toward the limit)
    counts_from = Column(Integer, nullable=False,        # counted at a wipe limit >= this: death_order, or 1 + the deaths before a SoR
                         default=lambda ctx: ctx.get_current_parameters()["death_order"] or 1)
    time_ms = Column(BigInteger, nullable=False)         # ms since report start (for deep link)
    ability_name = Column(String(200), nullable=True)
    ability_id = Column(Integer, nullable=True)

    is_wipe_wipe = Column(Boolean, nullable=False, default=False, index=True)
    last_hits = Column(Text, nullable=True)   # JSON: [{name, id}, ...] last 3 hits before death

    fight = relationship("Fight", back_populates="deaths")
    raider = relationship("Raider", back_populates="deaths")


class CastEvent(Base):
    __tablename__ = "cast_events"

    id = Column(Integer, primary_key=True)
    fight_id = Column(Integer, ForeignKey("fights.id"), nullable=False, index=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    report_code = Column(String(50), nullable=False)    # denormalised for deep-link building
    event_type = Column(String(20), nullable=False)      # defensive_cd | hp_pot
    ability_name = Column(String(200), nullable=True)
    ability_id = Column(Integer, nullable=True)
    time_ms = Column(BigInteger, nullable=False)         # ms since report start (for deep link)
    heal_amount = Column(Integer, nullable=True)         # populated for hp_pot events only
    deaths_before = Column(Integer, nullable=False, default=0)   # death events (SoR left out) before it in the pull

    fight = relationship("Fight", back_populates="cast_events")
    raider = relationship("Raider", back_populates="cast_events")


class FightPlayer(Base):
    """Who took part in a pull (from WCL's friendlyPlayers) — lets pages list players
    with zero events, and count pulls per player."""
    __tablename__ = "fight_players"

    id = Column(Integer, primary_key=True)
    fight_id = Column(Integer, ForeignKey("fights.id"), nullable=False, index=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    # Role/spec in *this* pull (WCL playerDetails) — players swap, e.g. a Balance druid
    # tanking as Guardian for one night. Null if WCL didn't say; fall back to Raider.role.
    role = Column(String(20), nullable=True)
    spec = Column(String(50), nullable=True)

    __table_args__ = (UniqueConstraint("fight_id", "raider_id", name="uq_fight_player"),)


class KillParse(Base):
    """A raider's Warcraft Logs parse on one Mythic kill (report rankings, as at import):
    DPS for damage dealers, HPS for healers; tanks get none. The raider page's Parses tab."""
    __tablename__ = "kill_parses"

    id = Column(Integer, primary_key=True)
    fight_id = Column(Integer, ForeignKey("fights.id"), nullable=False, index=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    metric = Column(String(3), nullable=False)          # "dps" or "hps"
    parse_pct = Column(Float, nullable=False)           # WCL rankPercent
    ilvl_parse_pct = Column(Float, nullable=True)       # WCL bracketPercent (vs same item level)
    amount = Column(Float, nullable=True)               # DPS / HPS on that kill
    spec = Column(String(50), nullable=True)

    __table_args__ = (UniqueConstraint("fight_id", "raider_id", name="uq_kill_parse"),)


class MechanicEvent(Base):
    """Raw WCL events for boss mechanics configured in app/mechanics.py (every event,
    every tick — hits are counted from these at query time, so the counting rule can
    change without re-ingesting)."""
    __tablename__ = "mechanic_events"

    id = Column(Integer, primary_key=True)
    fight_id = Column(Integer, ForeignKey("fights.id"), nullable=False, index=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    mechanic = Column(String(50), nullable=False)       # Mechanic.key
    ability_id = Column(Integer, nullable=False)
    time_ms = Column(BigInteger, nullable=False)        # ms since report start
    amount = Column(Integer, nullable=True)             # damage taken; null for debuffs
    detail = Column(String(200), nullable=True)         # e.g. "with Oswin" for collisions


class WipeBlame(Base):
    """A player whose verified mistake lost a pull to a wipe trigger (Fight.lost_to) — e.g. the carrier
    whose egg Caustic Waves hatched, or both carriers of eggs that collided. `manual`: put there by the
    owner (a copy of a ManualBlame, see app/services/manual_blames.py)."""
    __tablename__ = "wipe_blames"

    id = Column(Integer, primary_key=True)
    fight_id = Column(Integer, ForeignKey("fights.id"), nullable=False, index=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    manual = Column(Boolean, nullable=False, default=False)
    note = Column(String(200), nullable=True)

    __table_args__ = (UniqueConstraint("fight_id", "raider_id", name="uq_wipe_blame"),)


class ManualBlame(Base):
    """A blame the owner added by hand on the Bosses page, keyed by log and pull (not by row ids), so it
    survives a re-import; copied into wipe_blames after every import."""
    __tablename__ = "manual_blames"

    id = Column(Integer, primary_key=True)
    report_code = Column(String(32), nullable=False)
    wcl_fight_id = Column(Integer, nullable=False)
    raider_name = Column(String(100), nullable=False)
    note = Column(String(200), nullable=True)
    # True: an automatic blame the owner took off (10-25 pull 27: the viper was Isolde's egg, VOD, not the
    # Lunavar/Dellaris "collision" the positions suggested). No button yet: added on request.
    removed = Column(Boolean, nullable=False, default=False, server_default=false())
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("report_code", "wcl_fight_id", "raider_name", name="uq_manual_blame"),)


class ManualCause(Base):
    """A wipe-trigger cause the owner set by hand from the VOD (10-25 pull 27: Isolde died carrying an egg, nobody's
    fault), keyed by log and pull so a re-import keeps it; copied into Fight.lost_cause after every import
    (app/services/manual_blames.py). Its players' automatic blames are taken off with ManualBlame.removed."""
    __tablename__ = "manual_causes"

    id = Column(Integer, primary_key=True)
    report_code = Column(String(32), nullable=False)
    wcl_fight_id = Column(Integer, nullable=False)
    cause = Column(String(30), nullable=False)          # a WipeTrigger.causes key
    note = Column(String(200), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("report_code", "wcl_fight_id", name="uq_manual_cause"),)


class ScrubbedMechanic(Base):
    """A mechanic the owner took off one pull (e.g. 11-01 pull 25: the tank turned Ula'tek, so the raid's
    Caustic Waves hits weren't their fault). Keyed by log and pull so a re-import keeps it; counted_events
    skips that mechanic's events on that pull for everyone."""
    __tablename__ = "scrubbed_mechanics"

    id = Column(Integer, primary_key=True)
    report_code = Column(String(32), nullable=False)
    wcl_fight_id = Column(Integer, nullable=False)
    mechanic = Column(String(50), nullable=False)       # Mechanic.key
    note = Column(String(200), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("report_code", "wcl_fight_id", "mechanic", name="uq_scrubbed_mechanic"),)


class RaiderRename(Base):
    """One player under an old and a new character name (app/services/raider_names.py): the import files
    the old name under the new one. Per guild database; edited on the app's Guilds page."""
    __tablename__ = "raider_renames"

    id = Column(Integer, primary_key=True)
    old_name = Column(String(100), nullable=False)
    new_name = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("old_name", name="uq_raider_rename_old"),)


class ImproveReference(Base):
    """Improve tab: the top-player reference group for one boss + class + spec + metric + item-level
    bracket + difficulty — the best recent WCL parses, with their build (JSON list). Shared by every raider
    of that spec; replaced when it's refetched, so there's one row per group."""
    __tablename__ = "improve_references"

    id = Column(Integer, primary_key=True)
    encounter_id = Column(Integer, nullable=False)
    class_name = Column(String(50), nullable=False)
    spec = Column(String(50), nullable=False)
    metric = Column(String(3), nullable=False)          # dps | hps
    bracket = Column(Integer, nullable=False)           # WCL item-level bracket
    difficulty = Column(Integer, nullable=False, default=5)   # of the pulls compared (app/difficulty.py)
    fetched_at = Column(DateTime, nullable=False)
    refs = Column(Text, nullable=False)

    __table_args__ = (UniqueConstraint("encounter_id", "class_name", "spec", "metric", "bracket", "difficulty",
                                       name="uq_improve_reference"),)


class ImprovePullStats(Base):
    """Improve tab (rotation): one raider's stats for one phase of one pull — active time, casts per ability,
    damage, buff/DoT uptime, energy (JSON, app/rotation.py's window shape). Fetched once per pull; Update
    only fetches pulls not stored yet."""
    __tablename__ = "improve_pull_stats"

    id = Column(Integer, primary_key=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    fight_id = Column(Integer, ForeignKey("fights.id"), nullable=False, index=True)
    phase = Column(Integer, nullable=False)
    stats = Column(Text, nullable=False)

    __table_args__ = (UniqueConstraint("raider_id", "fight_id", "phase", name="uq_improve_pull_stats"),)


class ImproveAnalysis(Base):
    """Improve tab: the latest analysis of one raider on one boss (run on request only, then kept until
    Update). result = JSON for the tab; last_fight_id = the newest of their pulls it covered."""
    __tablename__ = "improve_analyses"

    id = Column(Integer, primary_key=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    boss_name = Column(String(100), nullable=False)
    status = Column(String(10), nullable=False)         # queued | running | done | failed
    message = Column(String(300), nullable=True)        # progress / error text
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_fight_id = Column(Integer, nullable=True)
    result = Column(Text, nullable=True)

    __table_args__ = (UniqueConstraint("raider_id", "boss_name", name="uq_improve_analysis"),)


class TesterPull(Base):
    """Rule tester: one pull read straight from Warcraft Logs (app/services/rule_tester.py), everything that
    hit the players in it with the report's actors and abilities. Kept until an admin removes it from the
    page (owner, 2026-12-30), so its abilities and records are cut from this without reading again."""
    __tablename__ = "tester_pulls"

    id = Column(Integer, primary_key=True)
    report_code = Column(String(32), nullable=False)
    wcl_fight_id = Column(Integer, nullable=False)
    boss = Column(String(100), nullable=True)
    difficulty = Column(Integer, nullable=True)          # as Warcraft Logs numbers it (app/difficulty.py)
    events = Column(Integer, nullable=False, default=0)
    data = Column(Text, nullable=False)                  # JSON: rule_tester.read_pull's answer
    read_at = Column(DateTime, nullable=False)

    __table_args__ = (UniqueConstraint("report_code", "wcl_fight_id", name="uq_tester_pull"),)


class EncounterPhase(Base):
    """Phase names per encounter (WCL report.phases), e.g. 2 -> 'Stage Two: ...'."""
    __tablename__ = "encounter_phases"

    id = Column(Integer, primary_key=True)
    encounter_id = Column(Integer, nullable=False)
    phase_id = Column(Integer, nullable=False)
    name = Column(String(200), nullable=False)
    is_intermission = Column(Boolean, nullable=False, default=False)

    __table_args__ = (UniqueConstraint("encounter_id", "phase_id", name="uq_encounter_phase"),)


class UtilityEvent(Base):
    """Interrupts and dispels done by a raider (WCL Interrupts / Dispels events)."""
    __tablename__ = "utility_events"

    id = Column(Integer, primary_key=True)
    fight_id = Column(Integer, ForeignKey("fights.id"), nullable=False, index=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    kind = Column(String(10), nullable=False)          # interrupt | dispel
    ability_id = Column(Integer, nullable=True)        # the raider's spell (e.g. Kick)
    target_ability_id = Column(Integer, nullable=True) # what was interrupted / dispelled
    target_name = Column(String(200), nullable=True)
    time_ms = Column(BigInteger, nullable=False)


class TrackedAbility(Base):
    """Configurable list of ability IDs the ingestion pipeline watches for CastEvents."""
    __tablename__ = "tracked_abilities"

    id = Column(Integer, primary_key=True)
    ability_id = Column(Integer, unique=True, nullable=False)
    ability_name = Column(String(200), nullable=True)
    category = Column(String(20), nullable=False)   # defensive_cd | hp_pot
    wcl_data_type = Column(String(10), nullable=False, server_default="cast")  # cast | heal
    spec_filter = Column(String(50), nullable=True)  # if set, only record events for raiders with this spec_name


class RaiderNote(Base):
    __tablename__ = "raider_notes"

    id = Column(Integer, primary_key=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), nullable=False, index=True)
    boss_name = Column(String(100), nullable=True)      # null = general note for the raider
    officer_comment = Column(Text, nullable=True)
    focus_next_tier = Column(Text, nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("raider_id", "boss_name", name="uq_note_raider_boss"),)

    raider = relationship("Raider", back_populates="notes")


class RaiderStatus(Base):
    __tablename__ = "raider_status"

    id = Column(Integer, primary_key=True)
    raider_id = Column(Integer, ForeignKey("raiders.id"), unique=True, nullable=False)
    status = Column(String(10), nullable=False, default="yellow")   # green | yellow | red
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    raider = relationship("Raider", back_populates="status")
