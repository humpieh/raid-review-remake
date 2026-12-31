"""The raid order of each raid's bosses (app/mechanics.py): what every page sorts its boss list by."""
from app.mechanics import BOSS_ORDER, RAID_ORDER, boss_order_key


def test_each_raids_bosses_list_in_the_games_order():
    """Owner (2026-12-31): The Worldcore is the next raid. Its bosses list in the game's order from its first log,
    under the names the combat logs carry (the game's own names of the encounters: the game's journal table,
    docs/the-worldcore.md), and the last raid keeps its order."""
    assert RAID_ORDER["The Worldcore"] == (
        "Azhemoth", "Keth'rezar, Oblivion's Grasp", "Forgewatcher Eccutus", "Vixilath", "Gemellus Prime",
        "The Oracle", "Echo of Archaedas", "Xal'atath")
    assert RAID_ORDER["The Venomous Abyss"] == (
        "Nek'zali the Soulcoiler", "Entombed Sentinels", "The Lost Explorers", "Vashnik the Malignant",
        "Sszorak", "The Twin Fangs", "The Coiled Altar", "Ula'tek")
    for raid in RAID_ORDER.values():
        assert sorted(reversed(raid), key=boss_order_key) == list(raid)
    assert len(BOSS_ORDER) == len(set(BOSS_ORDER)) == 16            # every boss once: a name stands for one place
    assert boss_order_key("Azhemoth") < boss_order_key("Nek'zali the Soulcoiler") < boss_order_key("Unlisted Boss")
