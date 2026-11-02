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


def _sub_queries(variables):
    """The per-fight queries in a request: [(n or None, fight id, startTime)] — n is the
    alias number in a batched request, None for a plain single query."""
    if "fightIds" in variables:
        return [(None, variables["fightIds"][0], variables.get("startTime"))]
    return [(int(k.rsplit("_", 1)[1]), v[0], variables.get(f"startTime_{k.rsplit('_', 1)[1]}"))
            for k, v in variables.items() if k.startswith("fightIds_")]


def _answer(variables, page_for):
    """A WCL answer to a single or batched request; page_for(fid, startTime) -> events page."""
    subs = _sub_queries(variables)
    if subs[0][0] is None:
        return {"reportData": {"report": {"events": page_for(subs[0][1], subs[0][2])}}}
    return {"reportData": {"report": {f"q{n}": page_for(fid, st) for n, fid, st in subs}}}


def _events_page(events, next_ts=None):
    return {"data": events, "nextPageTimestamp": next_ts}


def test_deaths_fetched_one_query_per_fight_in_fight_order(monkeypatch):
    monkeypatch.setattr(wcl_mod, "BATCH_SIZE", 2)
    client = WCLClient("id", "secret", user_token="tok")
    seen = []

    def fake_query(gql, variables, cache_report=None):
        fids = [fid for _, fid, _ in _sub_queries(variables)]
        seen.append(fids)
        time.sleep(0.01 * (5 - fids[0]))   # later fights answer first
        return _answer(variables, lambda fid, _: _events_page([{"fight": fid, "timestamp": fid * 100}]))

    with patch.object(client, "query", side_effect=fake_query):
        events = client.fetch_all_deaths("CODE", [1, 2, 3, 4, 5])

    assert sorted(seen) == [[1, 2], [3, 4], [5]]          # BATCH_SIZE fights per request
    assert [e["fight"] for e in events] == [1, 2, 3, 4, 5]   # order independent of completion order


def test_batched_request_is_the_single_queries_side_by_side():
    gql, variables = wcl_mod._batch_query([
        (wcl_mod.GET_DEBUFFS_QUERY, {"code": "C", "fightIds": [1], "filter": "f1", "startTime": None}),
        (wcl_mod.GET_PLAYER_DETAILS_QUERY, {"code": "C", "fightIds": [2]}),
    ])
    assert variables == {"code": "C", "fightIds_0": [1], "filter_0": "f1", "startTime_0": None, "fightIds_1": [2]}
    assert gql.startswith("query Batch($code: String!, $fightIds_0: [Int]!, $filter_0: String!, "
                          "$startTime_0: Float, $fightIds_1: [Int]!)")
    assert "q0: events(" in gql and "filterExpression: $filter_0" in gql and "hostilityType: Friendlies" in gql
    assert "q1: playerDetails(fightIDs: $fightIds_1)" in gql
    assert "$fightIds)" not in gql and "$filter\n" not in gql   # every variable renamed


def test_batched_answers_are_cached_as_the_single_queries(tmp_path):
    """A batch fills the cache under each per-fight query's own key, so a later fetch of any of
    those fights alone — or the old one-request-per-fight code's cache — is served locally."""
    cache = WCLCache(tmp_path / "cache.db")
    client = WCLClient("id", "secret", user_token="tok", cache=cache)
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"]["variables"])
        data = _answer(kwargs["json"]["variables"], lambda fid, _: _events_page([{"fight": fid}]))
        return httpx.Response(200, json={"data": data}, request=httpx.Request("POST", url))

    with patch.object(wcl_mod, "_post_with_retry", side_effect=fake_post):
        assert [e["fight"] for e in client.fetch_all_deaths("CODE", [1, 2, 3])] == [1, 2, 3]
        assert len(calls) == 1
        alone = client.query(wcl_mod.GET_PLAYER_DEATHS_QUERY,
                             {"code": "CODE", "fightIds": [2], "startTime": None}, cache_report="CODE")
        assert alone == _page([{"fight": 2}])
        client.fetch_all_deaths("CODE", [1, 2, 3, 4])    # only fight 4 is new
    assert len(calls) == 2 and calls[1]["fightIds"] == [4]


def test_paging_inside_a_batch_asks_again_only_for_unfinished_fights():
    client = WCLClient("id", "secret", user_token="tok")
    seen = []

    def page_for(fid, start):
        if fid == 2 and start is None:
            return _events_page([{"fight": 2, "timestamp": 1}], next_ts=50)
        return _events_page([{"fight": fid, "timestamp": start or 0}])

    def fake_query(gql, variables, cache_report=None):
        seen.append([(fid, st) for _, fid, st in _sub_queries(variables)])
        return _answer(variables, page_for)

    with patch.object(client, "query", side_effect=fake_query):
        events = client.fetch_all_deaths("CODE", [1, 2, 3])
    assert seen == [[(1, None), (2, None), (3, None)], [(2, 50)]]
    assert [(e["fight"], e["timestamp"]) for e in events] == [(1, 0), (2, 1), (2, 50), (3, 0)]


def test_paging_follows_next_page_timestamp():
    client = WCLClient("id", "secret", user_token="tok")
    pages = {None: _page([{"timestamp": 1}], next_ts=50), 50: _page([{"timestamp": 60}])}
    with patch.object(client, "query", side_effect=lambda g, v, cache_report=None: pages[v["startTime"]]):
        assert [e["timestamp"] for e in client.fetch_all_casts("CODE", [1], [99])] == [1, 60]


def test_concurrent_requests_are_capped(monkeypatch):
    monkeypatch.setattr(wcl_mod, "BATCH_SIZE", 1)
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


def test_failed_fight_query_fails_the_whole_fetch(monkeypatch):
    monkeypatch.setattr(wcl_mod, "BATCH_SIZE", 2)
    client = WCLClient("id", "secret", user_token="tok")

    def fake_query(gql, variables, cache_report=None):
        if any(fid == 3 for _, fid, _ in _sub_queries(variables)):
            raise ValueError("WCL GraphQL error")
        return _answer(variables, lambda fid, _: _events_page([]))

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
                                   {"name": "Unranked", "rankPercent": None},
                                   {"name": "Live", "rankPercent": "-", "bracketPercent": 0}]},
        }
        return {"reportData": {"report": {"rankings": {"data": [{"fightID": 7, "roles": roles}]}}}}

    with patch.object(client, "query", side_effect=fake_query):
        got = client.fetch_rankings("CODE", [7])

    assert got == {7: {
        "Dps": {"metric": "dps", "parse": 71, "ilvl_parse": 65, "amount": 90000, "spec": "Arms"},
        "Heals": {"metric": "hps", "parse": 88, "ilvl_parse": 90, "amount": 50000, "spec": "Holy"},
    }}
