"""WCLClient fetching behaviour: per-fight parallel queries, paging, retries, cache."""
import threading
import time
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.services import wcl as wcl_mod
from app.services.wcl import WCLClient
from app.services.wcl_cache import WCLCache


def _page(events, next_ts=None):
    return {"reportData": {"report": {"events": {"data": events, "nextPageTimestamp": next_ts}}}}


def test_deaths_fetched_one_query_per_fight_in_fight_order():
    client = WCLClient("id", "secret", user_token="tok")
    seen = []

    def fake_query(gql, variables, cache_report=None):
        (fid,) = variables["fightIds"]
        seen.append(fid)
        time.sleep(0.01 * (5 - fid))   # later fights answer first
        return _page([{"fight": fid, "timestamp": fid * 100}])

    with patch.object(client, "query", side_effect=fake_query):
        events = client.fetch_all_deaths("CODE", [1, 2, 3, 4])

    assert sorted(seen) == [1, 2, 3, 4]
    assert [e["fight"] for e in events] == [1, 2, 3, 4]   # order independent of completion order


def test_paging_follows_next_page_timestamp():
    client = WCLClient("id", "secret", user_token="tok")
    pages = {None: _page([{"timestamp": 1}], next_ts=50), 50: _page([{"timestamp": 60}])}
    with patch.object(client, "query", side_effect=lambda g, v, cache_report=None: pages[v["startTime"]]):
        assert [e["timestamp"] for e in client.fetch_all_casts("CODE", [1], [99])] == [1, 60]


def test_concurrent_requests_are_capped():
    client = WCLClient("id", "secret", user_token="tok")
    in_flight, peak, lock = 0, 0, threading.Lock()

    def fake_post(url, **kwargs):
        nonlocal in_flight, peak
        with lock:
            in_flight += 1
            peak = max(peak, in_flight)
        time.sleep(0.02)
        with lock:
            in_flight -= 1
        return httpx.Response(200, json={"data": _page([])}, request=httpx.Request("POST", url))

    with patch.object(wcl_mod, "_post_with_retry", side_effect=fake_post):
        client.fetch_all_deaths("CODE", list(range(1, 21)))
    assert 1 < peak <= wcl_mod.MAX_CONCURRENT_REQUESTS


def test_rate_limit_is_retried(monkeypatch):
    monkeypatch.setattr(wcl_mod.time, "sleep", lambda s: None)
    req = httpx.Request("POST", "https://x")
    responses = [httpx.Response(429, headers={"Retry-After": "1"}, request=req), httpx.Response(200, request=req)]
    with patch.object(wcl_mod.httpx, "post", side_effect=responses) as post:
        assert wcl_mod._post_with_retry("https://x").status_code == 200
    assert post.call_count == 2


def test_cache_serves_repeat_queries_and_drops_them_when_report_changes(tmp_path):
    cache = WCLCache(tmp_path / "cache.db")
    client = WCLClient("id", "secret", user_token="tok", cache=cache)
    post = MagicMock(return_value=httpx.Response(200, json={"data": _page([{"timestamp": 5}])},
                                                 request=httpx.Request("POST", "https://x")))
    with patch.object(wcl_mod, "_post_with_retry", post):
        cache.sync_report("CODE", 1000)
        client.fetch_all_casts("CODE", [1], [99])
        client.fetch_all_casts("CODE", [1], [99])
        assert post.call_count == 1                 # second call served from cache

        cache.sync_report("CODE", 1000)              # unchanged report keeps the cache
        client.fetch_all_casts("CODE", [1], [99])
        assert post.call_count == 1

        cache.sync_report("CODE", 2000)              # report grew (live logging) -> refetch
        assert client.fetch_all_casts("CODE", [1], [99]) == [{"timestamp": 5}]
        assert post.call_count == 2


def test_report_metadata_is_never_cached(tmp_path):
    client = WCLClient("id", "secret", user_token="tok", cache=WCLCache(tmp_path / "cache.db"))
    post = MagicMock(return_value=httpx.Response(200, json={"data": {"reportData": {"report": {}}}},
                                                 request=httpx.Request("POST", "https://x")))
    with patch.object(wcl_mod, "_post_with_retry", post):
        client.fetch_report("CODE")
        client.fetch_report("CODE")
    assert post.call_count == 2


def test_failed_fight_query_fails_the_whole_fetch():
    client = WCLClient("id", "secret", user_token="tok")

    def fake_query(gql, variables, cache_report=None):
        if variables["fightIds"] == [3]:
            raise ValueError("WCL GraphQL error")
        return _page([])

    with patch.object(client, "query", side_effect=fake_query), pytest.raises(ValueError):
        client.fetch_all_deaths("CODE", [1, 2, 3, 4])


def test_rankings_dps_for_damage_dealers_hps_for_healers_none_for_tanks():
    client = WCLClient("id", "secret", user_token="tok")

    def fake_query(gql, variables, cache_report=None):
        assert cache_report is None     # never cached: WCL ranks a kill minutes after upload
        assert "timeframe: Historical" in gql   # the percentile at the kill, like the WCL character page
        hps = variables["metric"] == "hps"
        roles = {
            "tanks": {"characters": [{"name": "Tank", "rankPercent": 50}]},
            "healers": {"characters": [{"name": "Heals", "rankPercent": 88 if hps else 3, "bracketPercent": 90,
                                        "amount": 50000, "spec": "Holy"}]},
            "dps": {"characters": [{"name": "Dps", "rankPercent": 1 if hps else 71, "bracketPercent": 65,
                                    "amount": 90000, "spec": "Arms"},
                                   {"name": "Unranked", "rankPercent": None}]},
        }
        return {"reportData": {"report": {"rankings": {"data": [{"fightID": 7, "roles": roles}]}}}}

    with patch.object(client, "query", side_effect=fake_query):
        got = client.fetch_rankings("CODE", [7])

    assert got == {7: {
        "Dps": {"metric": "dps", "parse": 71, "ilvl_parse": 65, "amount": 90000, "spec": "Arms"},
        "Heals": {"metric": "hps", "parse": 88, "ilvl_parse": 90, "amount": 50000, "spec": "Holy"},
    }}
