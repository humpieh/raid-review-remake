import hashlib
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import httpx

from app import store
from app.services.wcl_cache import WCLCache

logger = logging.getLogger(__name__)

WCL_TOKEN_URL = "https://www.warcraftlogs.com/oauth/token"
WCL_API_URL = "https://www.warcraftlogs.com/api/v2/client"
WCL_USER_API_URL = "https://www.warcraftlogs.com/api/v2/user"

# A hosted deployment's request may only run so long, and the platform ends it there (vercel.json). A wait
# Warcraft Logs asks for that is longer than this isn't sat out inside a request: the caller is told
# instead (WCLRateLimited). The desktop app has no such limit and waits, as it always did.
WAIT_IN_REQUEST_S = 10
# Hosted: when Warcraft Logs allows requests again, as a POSIX time among the storage's settings. Every
# server instance reads it, so none asks before then.
WCL_WAIT_KEY = "wcl_allows_requests_again_at"

TOKEN_TIMEOUT = 30
QUERY_TIMEOUT = 120
MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = [3, 8]
# Rate limited (429) or WCL momentarily unavailable — worth retrying.
RETRY_STATUS_CODES = {429, 502, 503, 504}
# Requests in flight at once per client. Same queries as sequential fetching, so
# the same WCL points; this only caps how bursty we are.
MAX_CONCURRENT_REQUESTS = 6
# Report queries packed into one request (GraphQL aliases). WCL charges at least 1 point
# per request, and a light per-fight query (deaths, interrupts, a mechanic's events) costs
# far less than that on its own: measured 2026-10-24, 6 fights' death queries in one
# request cost 1.35 points instead of 6. Heavy queries cost about the same either way.
BATCH_SIZE = 10


class WCLTimeoutError(Exception):
    """Raised when the WarcraftLogs API repeatedly fails to respond in time."""


class WCLRateLimited(Exception):
    """Warcraft Logs asked to wait for longer than a hosted request may run: `until` is when it allows
    requests again (a POSIX time). The desktop app never sees this: there the client waits it out."""

    def __init__(self, until: float):
        super().__init__(f"Warcraft Logs allows requests again at "
                         f"{datetime.fromtimestamp(until).strftime('%H:%M')}.")
        self.until = until


def _now() -> float:
    """The time, through one door so that tests can move it."""
    return time.time()


def wcl_waiting_until() -> Optional[datetime]:
    """When Warcraft Logs allows requests again, if it said to wait and that time isn't up yet. None on the
    desktop app, where the client waits by itself."""
    if not store.hosted():
        return None
    until = store.get_setting(WCL_WAIT_KEY)
    until = float(until) if until else 0.0
    return datetime.fromtimestamp(until, tz=timezone.utc) if until > _now() else None


def _post_with_retry(url: str, **kwargs) -> httpx.Response:
    """POSTs to the WCL API, retrying on timeouts, rate limiting and 5xx gateway errors.

    WCL's API can be slow to generate large event pages (e.g. long, wipe-heavy
    reports), so a single timeout isn't necessarily a real failure.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(MAX_ATTEMPTS):
        last = attempt == MAX_ATTEMPTS - 1
        try:
            resp = httpx.post(url, **kwargs)
        except httpx.TimeoutException as exc:
            last_exc = exc
            if not last:
                logger.warning(
                    "WCL API request timed out (attempt %d/%d), retrying...",
                    attempt + 1, MAX_ATTEMPTS,
                )
                time.sleep(RETRY_BACKOFF_SECONDS[attempt])
            continue
        if resp.status_code in RETRY_STATUS_CODES and not last:
            retry_after = resp.headers.get("Retry-After", "")
            delay = float(retry_after) if retry_after.isdigit() else RETRY_BACKOFF_SECONDS[attempt]
            if resp.status_code == 429 and store.hosted() and delay > WAIT_IN_REQUEST_S:
                # A hosted request can't wait this long: say when Warcraft Logs is available again, where every
                # server instance looks before asking (wcl_waiting_until).
                until = _now() + delay
                logger.warning("WCL API returned 429: no requests until %s",
                               datetime.fromtimestamp(until).strftime("%H:%M:%S"))
                store.put_setting(WCL_WAIT_KEY, until)
                raise WCLRateLimited(until)
            logger.warning("WCL API returned %d (attempt %d/%d), retrying in %.0fs...",
                           resp.status_code, attempt + 1, MAX_ATTEMPTS, delay)
            time.sleep(delay)
            continue
        return resp
    raise WCLTimeoutError(
        "The WarcraftLogs API is slow to respond right now. This can happen with "
        "large or wipe-heavy reports. Please wait a moment and try again."
    ) from last_exc

GET_REPORT_QUERY = """
query GetReport($code: String!) {
  reportData {
    report(code: $code) {
      title
      startTime
      endTime
      zone {
        id
        name
      }
      fights {
        id
        name
        kill
        startTime
        endTime
        difficulty
        friendlyPlayers
        encounterID
        fightPercentage
        bossPercentage
        lastPhase
        phaseTransitions { id startTime }
        wipeCalledTime
      }
      phases {
        encounterID
        phases { id name isIntermission }
      }
      masterData {
        actors {
          id
          gameID
          name
          type
          subType
          icon
        }
        abilities {
          gameID
          name
          type
        }
      }
    }
  }
}
"""

GET_DEATHS_QUERY = """
query GetDeaths($code: String!, $fightIds: [Int]!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: DamageTaken
        filterExpression: "overkill > 0"
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_PLAYER_DEATHS_QUERY = """
query GetPlayerDeaths($code: String!, $fightIds: [Int]!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: Deaths
        hostilityType: Friendlies
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_RANKINGS_QUERY = """
query GetRankings($code: String!, $fightIds: [Int]!, $metric: ReportRankingMetricType) {
  reportData {
    report(code: $code) {
      rankings(fightIDs: $fightIds, playerMetric: $metric, timeframe: Historical)
    }
  }
}
"""

GET_PLAYER_DETAILS_QUERY = """
query GetPlayerDetails($code: String!, $fightIds: [Int]!) {
  reportData {
    report(code: $code) {
      playerDetails(fightIDs: $fightIds)
    }
  }
}
"""

GET_UTILITY_QUERY = """
query GetUtility($code: String!, $fightIds: [Int]!, $dataType: EventDataType!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: $dataType
        hostilityType: Friendlies
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_HEALS_QUERY = """
query GetHeals($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: Healing
        filterExpression: $filter
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_CASTS_QUERY = """
query GetCasts($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: Casts
        filterExpression: $filter
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_ENEMY_CASTS_QUERY = """
query GetEnemyCasts($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: Casts
        hostilityType: Enemies
        filterExpression: $filter
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_ENEMY_CASTS_AT_QUERY = """
query GetEnemyCastsAt($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: All
        hostilityType: Enemies
        filterExpression: $filter
        includeResources: true
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_DAMAGE_TAKEN_QUERY = """
query GetDamageTaken($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: DamageTaken
        filterExpression: $filter
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_ALL_DAMAGE_TAKEN_QUERY = """
query GetAllDamageTaken($code: String!, $fightIds: [Int]!, $startTime: Float, $endTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: DamageTaken
        limit: 10000
        startTime: $startTime
        endTime: $endTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

# The rule tester's two reads of one pull (app/services/rule_tester.py). Neither has an ability filter, so each
# is bounded in time as well and read whole by WCLClient._whole_events.
GET_ALL_DEBUFFS_QUERY = """
query GetAllDebuffs($code: String!, $fightIds: [Int]!, $startTime: Float, $endTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: Debuffs
        hostilityType: Friendlies
        filterExpression: "type = 'applydebuff'"
        limit: 10000
        startTime: $startTime
        endTime: $endTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_DEBUFFS_QUERY = """
query GetDebuffs($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: Debuffs
        hostilityType: Friendlies
        filterExpression: $filter
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_BUFFS_QUERY = """
query GetBuffs($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: Buffs
        filterExpression: $filter
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""


# The first damage done to one actor (e.g. a spawned add), with its position (includeResources: the
# resource actor of a damage event is its target). `targetID` is the reliable way to pick an actor:
# the filterExpression forms (target.id = ..., target.gameID = ...) silently match nothing.
GET_FIRST_DAMAGE_TO_QUERY = """
query GetFirstDamageTo($code: String!, $fightIds: [Int]!, $targetId: Int!) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: DamageDone
        targetID: $targetId
        includeResources: true
        limit: 1
      ) {
        data
      }
    }
  }
}
"""


GET_ENEMY_POSITIONS_QUERY = """
query GetEnemyPositions($code: String!, $fightIds: [Int]!, $targetId: Int!, $startTime: Float, $endTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: DamageDone
        targetID: $targetId
        includeResources: true
        limit: 10000
        startTime: $startTime
        endTime: $endTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_WINDOW_ALL_QUERY = """
query GetWindowAll($code: String!, $fightIds: [Int]!, $startTime: Float, $endTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: All
        hostilityType: Friendlies
        includeResources: true
        limit: 10000
        startTime: $startTime
        endTime: $endTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_TICKS_QUERY = """
query GetTicks($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float, $endTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: DamageTaken
        hostilityType: Friendlies
        filterExpression: $filter
        limit: 10000
        startTime: $startTime
        endTime: $endTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""

GET_POSITIONS_QUERY = """
query GetPositions($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData {
    report(code: $code) {
      events(
        fightIDs: $fightIds
        dataType: DamageTaken
        filterExpression: $filter
        includeResources: true
        limit: 10000
        startTime: $startTime
      ) {
        data
        nextPageTimestamp
      }
    }
  }
}
"""


GET_CURRENT_USER_QUERY = """
query {
  userData {
    currentUser {
      id
      name
      guilds { id name server { name region { slug } } }
    }
  }
}
"""

LIST_REPORTS_QUERY = """
query ListReports($userID: Int, $guildID: Int, $limit: Int, $zoneID: Int) {
  reportData {
    reports(userID: $userID, guildID: $guildID, limit: $limit, zoneID: $zoneID) {
      data {
        code
        title
        startTime
        endTime
        visibility
        zone { name }
        owner { name }
        guild { name }
      }
    }
  }
}
"""

GET_REPORT_GUILD_QUERY = """
query GetReportGuild($code: String!) {
  reportData {
    report(code: $code) {
      title
      zone { id name }
      guild { id name server { name slug region { slug } } }
    }
  }
}
"""

# Which difficulties a log's boss pulls have: the difficulty check behind the Ingest page's import buttons.
FIGHT_DIFFICULTIES = "fights { difficulty kill }"

# A guild by its id on Warcraft Logs: the lookup behind adding a guild by the address of its page there.
GET_GUILD_QUERY = """
query GetGuild($id: Int!) {
  guildData {
    guild(id: $id) {
      id
      name
      server { name slug region { slug } }
    }
  }
}
"""


_HEADER_RE = re.compile(r"query\s+\w*\s*\((.*?)\)\s*\{", re.S)
_REPORT_BODY_RE = re.compile(r"report\(code: \$code\)\s*\{(.*)\}\s*\}\s*\}\s*$", re.S)


def _report_field(gql: str) -> str:
    """The field a report query asks for: 'events', 'playerDetails', ..."""
    return re.match(r"\s*(\w+)", _REPORT_BODY_RE.search(gql).group(1)).group(1)


def _batch_query(queries: List[tuple]) -> tuple:
    """(gql, variables) for one request asking several report queries [(gql, variables), ...]
    on the same report: each one's `report(code: $code) { ... }` field under an alias q0,
    q1, ..., its variables renamed x -> x_<n>. Each alias answers what the query alone would."""
    decls, fields, variables = ["$code: String!"], [], {"code": queries[0][1]["code"]}
    for n, (gql, query_vars) in enumerate(queries):
        def rename(text, n=n):
            return re.sub(r"\$(\w+)", lambda m: "$code" if m.group(1) == "code" else f"${m.group(1)}_{n}", text)
        decls += [rename(d.strip()) for d in _HEADER_RE.search(gql).group(1).split(",")
                  if not d.strip().startswith("$code:")]
        fields.append(f"q{n}: " + rename(_REPORT_BODY_RE.search(gql).group(1).strip()))
        variables.update({f"{k}_{n}": v for k, v in query_vars.items() if k != "code"})
    gql = ("query Batch(" + ", ".join(decls) + ") {\n  reportData {\n    report(code: $code) {\n"
           + "\n".join(fields) + "\n    }\n  }\n}")
    return gql, variables


class WCLClient:
    def __init__(self, client_id: str, client_secret: str, user_token: Optional[str] = None,
                 cache: Optional[WCLCache] = None, max_in_flight: int = MAX_CONCURRENT_REQUESTS):
        """With `user_token` (from Sign in with Warcraft Logs) queries go to the user
        API and see everything the user can, including unlisted/private reports.

        With `cache`, report event queries are served from / saved to the local raw
        response cache (see WCLCache). Thread-safe: ingestion calls it from several
        threads, and at most `max_in_flight` requests (default MAX_CONCURRENT_REQUESTS) are in flight
        at once — background work that shouldn't compete with imports passes fewer.
        """
        self.client_id = client_id
        self.client_secret = client_secret
        self._user_token = user_token
        self.cache = cache
        self._token: Optional[str] = None
        self._token_expires: Optional[datetime] = None
        self._token_lock = threading.Lock()
        self._request_slots = threading.BoundedSemaphore(max_in_flight)

    def _get_token(self) -> str:
        if self._user_token:
            return self._user_token
        with self._token_lock:
            if self._token and self._token_expires and datetime.utcnow() < self._token_expires:
                return self._token
            resp = _post_with_retry(
                WCL_TOKEN_URL,
                data={"grant_type": "client_credentials"},
                auth=(self.client_id, self.client_secret),
                timeout=TOKEN_TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json()
            self._token = data["access_token"]
            self._token_expires = datetime.utcnow() + timedelta(seconds=data["expires_in"] - 60)
            return self._token

    @staticmethod
    def _cache_key(gql: str, variables: dict) -> str:
        return hashlib.sha256(json.dumps([gql, variables], sort_keys=True).encode()).hexdigest()

    def query(self, gql: str, variables: Optional[dict] = None, cache_report: Optional[str] = None) -> dict:
        """Runs a GraphQL query. `cache_report` (a report code) makes the response
        cacheable under that report — only use it for data that is fixed once the
        report is (see WCLCache.sync_report)."""
        variables = variables or {}
        key = None
        if self.cache and cache_report:
            key = self._cache_key(gql, variables)
            cached = self.cache.get(key)
            if cached is not None:
                return cached
        waiting = wcl_waiting_until()
        if waiting:      # hosted: Warcraft Logs said to wait, and the time isn't up
            raise WCLRateLimited(waiting.timestamp())
        token = self._get_token()
        with self._request_slots:
            resp = _post_with_retry(
                WCL_USER_API_URL if self._user_token else WCL_API_URL,
                json={"query": gql, "variables": variables},
                headers={"Authorization": f"Bearer {token}"},
                timeout=QUERY_TIMEOUT,
            )
        resp.raise_for_status()
        data = resp.json()
        if "errors" in data:
            raise ValueError(f"WCL GraphQL error: {data['errors']}")
        if key:
            self.cache.put(cache_report, key, data["data"])
        return data["data"]

    def _query_many(self, code: str, queries: List[tuple]) -> List[dict]:
        """Runs report queries [(gql, variables), ...] on one report — each exactly as
        `query(gql, variables, cache_report=code)` would — and returns their data in order.
        Cache misses go BATCH_SIZE to a request (see _batch_query), in parallel; each answer
        is cached under its own query's key, as if it had been run alone."""
        results: list = [None] * len(queries)
        misses = []
        for i, (gql, variables) in enumerate(queries):
            cached = self.cache.get(self._cache_key(gql, variables)) if self.cache else None
            if cached is not None:
                results[i] = cached
            else:
                misses.append(i)

        def run(chunk: list[int]) -> None:
            if len(chunk) == 1:   # alone: the plain query
                gql, variables = queries[chunk[0]]
                results[chunk[0]] = self.query(gql, variables, cache_report=code)
                return
            gql, variables = _batch_query([queries[i] for i in chunk])
            report = self.query(gql, variables)["reportData"]["report"]
            for n, i in enumerate(chunk):
                data = {"reportData": {"report": None if report is None else {
                    _report_field(queries[i][0]): report[f"q{n}"]}}}
                if self.cache:
                    self.cache.put(code, self._cache_key(*queries[i]), data)
                results[i] = data

        chunks = [misses[i:i + BATCH_SIZE] for i in range(0, len(misses), BATCH_SIZE)]
        with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_REQUESTS) as pool:
            list(pool.map(run, chunks))   # list(): re-raises the first failure
        return results

    def _paged_events_per_fight(self, gql: str, variables_by_fight: dict) -> List[dict]:
        """Runs one paged events query per fight and concatenates the results in the order
        given. Every page is the same query (and cache key) as fetching that fight on its
        own, following WCL's nextPageTimestamp cursor; the pages are just requested
        together (see _query_many)."""
        variables_list = list(variables_by_fight.values())
        if not variables_list:
            return []
        events: list[list[dict]] = [[] for _ in variables_list]
        next_page = {i: v.get("startTime") for i, v in enumerate(variables_list)}   # query index -> startTime
        while next_page:
            todo = list(next_page)
            pages = self._query_many(variables_list[0]["code"],
                                     [(gql, {**variables_list[i], "startTime": next_page[i]}) for i in todo])
            next_page = {}
            for i, data in zip(todo, pages):
                page = data["reportData"]["report"]["events"]
                events[i].extend(page["data"])
                if page.get("nextPageTimestamp"):
                    next_page[i] = page["nextPageTimestamp"]
        return [ev for fight_events in events for ev in fight_events]

    PAGE_EVENTS = 10_000       # the `limit` of every events question here: a page that comes back this full may be cut
    LEAST_WINDOW_MS = 2_000    # a fight is read in windows of time no finer than this

    def _whole_events(self, gql: str, code: str, fight_id: int, start: int, end: int) -> List[dict]:
        """Every event of one fight for one events question without an ability filter (the rule tester's read of a
        pull). Warcraft Logs hands out one full page of such a read and an almost empty next page, long before the
        fight ends (see fetch_damage_taken_for_fights), so the fight is read as one window of time, and a window
        whose page came back full is read again as its two halves, until no page is full. A full page isn't
        trusted even when a next page answered: that is what a cut read looks like."""
        def key(event):
            return tuple(sorted((k, str(v)) for k, v in event.items()))

        events, full = [], False
        variables = {"code": code, "fightIds": [fight_id], "startTime": start, "endTime": end}
        while True:
            page = self.query(gql, variables)["reportData"]["report"]["events"]
            events.extend(page["data"])
            full = full or len(page["data"]) >= self.PAGE_EVENTS
            if not page.get("nextPageTimestamp"):
                break
            variables = {**variables, "startTime": page["nextPageTimestamp"]}
        if not full or end - start <= self.LEAST_WINDOW_MS:
            return events
        middle = (start + end) // 2
        first = self._whole_events(gql, code, fight_id, start, middle)
        second = self._whole_events(gql, code, fight_id, middle, end)
        at_middle = {key(e) for e in first if e.get("timestamp") == middle}   # a bound may count on both sides
        return first + [e for e in second if e.get("timestamp") != middle or key(e) not in at_middle]

    def fetch_report(self, code: str) -> dict:
        # Never cached: it's how we notice a report changed (see WCLCache.sync_report).
        return self.query(GET_REPORT_QUERY, {"code": code})

    def fetch_current_user(self) -> dict:
        """The signed-in user and their guilds (user API only)."""
        return self.query(GET_CURRENT_USER_QUERY)["userData"]["currentUser"]

    def fetch_reports(self, user_id: Optional[int] = None, guild_id: Optional[int] = None, limit: int = 25,
                      zone_id: Optional[int] = None) -> List[dict]:
        """Most recent reports for a user's personal logs or a guild (optionally one raid only), newest first."""
        data = self.query(LIST_REPORTS_QUERY, {"userID": user_id, "guildID": guild_id, "limit": limit, "zoneID": zone_id})
        return data["reportData"]["reports"]["data"]

    def fetch_report_guild(self, code: str) -> dict:
        """A report's title, raid (zone) and guild (None for a personal log)."""
        return self.query(GET_REPORT_GUILD_QUERY, {"code": code})["reportData"]["report"]

    def fetch_guild(self, guild_id: int) -> Optional[dict]:
        """A guild's id, name and server, by its id on Warcraft Logs (None if there is no such guild). Used when a
        guild is added by the address of its page there (…/guild/id/<n>)."""
        return self.query(GET_GUILD_QUERY, {"id": guild_id})["guildData"]["guild"]

    def fetch_fight_difficulties(self, codes: List[str]) -> dict:
        """Each log's fights as {difficulty, kill}, by code, up to 25 logs in one request; None for a log Warcraft
        Logs would not show. The difficulty check behind the Ingest page's import buttons (app/services/
        log_kinds.py): 1 point a log and 0.15 s a log, measured on 2026-12-24."""
        found = {}
        for start in range(0, len(codes), 25):
            part = codes[start:start + 25]
            reports = ", ".join(f'r{i}: report(code: "{code}") {{ {FIGHT_DIFFICULTIES} }}'
                                for i, code in enumerate(part))
            data = self.query("{ reportData { " + reports + " } }")["reportData"]
            for i, code in enumerate(part):
                found[code] = data[f"r{i}"]["fights"] if data.get(f"r{i}") else None
        return found

    def fetch_all_deaths(self, code: str, fight_ids: List[int]) -> List[dict]:
        """WCL's own death events (dataType Deaths) — the authoritative "who died, when".

        These usually carry no killing ability, so it's taken from fetch_overkill_hits
        (or the last hits before death). Don't use overkill damage to decide *who*
        died: a killing blow often has no overkill (absorbs), and overkill can be
        survived (Cheat Death, Cauterize) — an audit of 450 pulls found 35% wrong.
        One query per fight, in parallel.
        """
        return self._paged_events_per_fight(GET_PLAYER_DEATHS_QUERY, {
            fid: {"code": code, "fightIds": [fid]} for fid in fight_ids
        })

    def fetch_utility(self, code: str, fight_ids: List[int]) -> List[dict]:
        """Interrupts and dispels done by players (WCL Interrupts / Dispels events,
        type 'interrupt' / 'dispel'), one query per fight and type, in parallel."""
        events: List[dict] = []
        for data_type in ("Interrupts", "Dispels"):
            events += self._paged_events_per_fight(GET_UTILITY_QUERY, {
                fid: {"code": code, "fightIds": [fid], "dataType": data_type} for fid in fight_ids
            })
        return events

    def fetch_debuff_events(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """All debuff events on players (apply, remove, refresh, ...) for the given IDs,
        one query per fight in parallel."""
        filter_expr = f"ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        return self._paged_events_per_fight(GET_DEBUFFS_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": filter_expr} for fid in fight_ids
        })

    def fetch_buff_applications(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """applybuff events on players for the given buff IDs, one query per fight in parallel."""
        filter_expr = f"type = 'applybuff' AND ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        return self._paged_events_per_fight(GET_BUFFS_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": filter_expr} for fid in fight_ids
        })

    def fetch_overkill_hits(self, code: str, fight_ids: List[int]) -> List[dict]:
        """DamageTaken events with overkill > 0 — used only to name the killing ability
        of a death. One query per fight, in parallel (a single query over every
        fight is slow for WCL to scan, and multi-fight event queries can stop
        paginating at the first fight boundary)."""
        return self._paged_events_per_fight(GET_DEATHS_QUERY, {
            fid: {"code": code, "fightIds": [fid]} for fid in fight_ids
        })

    def fetch_damage_taken_for_fights(self, code: str, target_names_by_fight: dict) -> List[dict]:
        """Fetches DamageTaken events for the given fights, scoped to specific target
        names (the raiders whose deaths need last-hit context). One query per fight,
        run in parallel.

        Querying one fight at a time, filtered to `target.type = 'Player'` (every
        player in the raid), hits an undocumented WCL limit around ~10000 events on
        fights with heavy raid-wide damage: the first page returns a full page plus a
        nextPageTimestamp cursor, but the following page silently returns zero events
        and no cursor, well before the fight actually ends — truncating last-hit data
        for deaths that happen later in the pull. Scoping the filter to just the (at
        most 2) raiders who actually died in that fight keeps event volume low enough
        to avoid the truncation. `target.id IN (...)` is not a valid WCL filter field
        (silently matches nothing); `target.name IN (...)` is.
        """
        variables_by_fight = {}
        for fid, names in target_names_by_fight.items():
            if not names:
                continue
            quoted = ", ".join('"{}"'.format(n.replace('"', '\\"')) for n in names)
            variables_by_fight[fid] = {"code": code, "fightIds": [fid], "filter": f"target.name in ({quoted})"}
        return self._paged_events_per_fight(GET_DAMAGE_TAKEN_QUERY, variables_by_fight)

    def fetch_player_roles(self, code: str, fight_ids: List[int]) -> dict:
        """{fight_id: {actor_id: (role, spec)}} — who tanked/healed/DPSed in each pull,
        per WCL playerDetails. One query per fight (a multi-fight query merges roles)."""
        _ROLES = {"tanks": "tank", "healers": "healer", "dps": "dps"}

        def roles(data):
            details = (data["reportData"]["report"]["playerDetails"] or {}).get("data", {}).get("playerDetails", {})
            return {
                p["id"]: (_ROLES[group], ((p.get("specs") or [{}])[0] or {}).get("spec"))
                for group, players in details.items() if group in _ROLES
                for p in players
            }

        answers = self._query_many(code, [(GET_PLAYER_DETAILS_QUERY, {"code": code, "fightIds": [fid]})
                                          for fid in fight_ids])
        return {fid: roles(data) for fid, data in zip(fight_ids, answers)}

    def fetch_rankings(self, code: str, fight_ids: List[int]) -> dict:
        """{fight_id: {player name: {metric, parse, ilvl_parse, amount, spec}}} for kills: WCL's
        parse % per player — DPS rankings for damage dealers, HPS for healers, none for tanks.
        Historical = the percentile at the time of the kill, as the WCL character page shows it
        (WCL's default, Today, ranks against today's logs and keeps dropping as the tier goes on).
        Not cached: WCL ranks a kill a few minutes after it's uploaded, and an empty answer
        must not stick (the next import asks again for kills that have no parses yet)."""
        out: dict[int, dict[str, dict]] = {}
        for metric, group in (("dps", "dps"), ("hps", "healers")):
            data = self.query(GET_RANKINGS_QUERY, {"code": code, "fightIds": fight_ids, "metric": metric})
            for fight in ((data["reportData"]["report"] or {}).get("rankings") or {}).get("data") or []:
                for ch in ((fight.get("roles") or {}).get(group) or {}).get("characters") or []:
                    # Not ranked yet: None, or "-" on a log still being uploaded live (2026-11-02). Left
                    # out, so the next import asks again; a "-" once failed the whole import.
                    if not isinstance(ch.get("rankPercent"), (int, float)):
                        continue
                    out.setdefault(fight["fightID"], {})[ch["name"]] = {
                        "metric": metric, "parse": ch["rankPercent"], "ilvl_parse": ch.get("bracketPercent"),
                        "amount": ch.get("amount"), "spec": ch.get("spec")}
        return out

    def fetch_first_hits(self, code: str, fight_ids: List[int], actor_ids: List[int]) -> dict:
        """{fight id: (ms, (x, y) in yards or None)} — the first time any of the actors (report actor ids,
        e.g. every Blightscale Viper actor) took damage in each fight, and where it was; fights where
        none did are left out. One event per fight and actor (limit 1), batched."""
        pairs = [(fid, aid) for fid in fight_ids for aid in actor_ids]
        answers = self._query_many(code, [(GET_FIRST_DAMAGE_TO_QUERY, {"code": code, "fightIds": [fid], "targetId": aid})
                                          for fid, aid in pairs])
        first: dict[int, tuple] = {}
        for (fid, _), data in zip(pairs, answers):
            for ev in ((data["reportData"]["report"] or {}).get("events") or {}).get("data") or []:
                if fid not in first or ev["timestamp"] < first[fid][0]:
                    first[fid] = (ev["timestamp"], (ev["x"] / 100, ev["y"] / 100) if "x" in ev else None)
        return first

    def fetch_positions(self, code: str, fight_ids: List[int], ability_id) -> List[dict]:
        """Damage taken from one ability or several (e.g. a debuff's periodic damage on its carrier) with the
        target's position (x/y, WCL hundredths of a yard), one query per fight. Slimmed to the fields
        used, since resource data is large."""
        ids = ability_id if isinstance(ability_id, (list, tuple)) else [ability_id]
        events = self._paged_events_per_fight(GET_POSITIONS_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": f"ability.id IN ({', '.join(str(i) for i in ids)})"}
            for fid in fight_ids})
        return [{k: e[k] for k in ("fight", "timestamp", "targetID", "x", "y") if k in e} for e in events]

    def fetch_window_positions(self, code: str, windows: dict) -> List[dict]:
        """Where every friendly actor stood in a window {fight id: (start ms, end ms)}: every event with resources
        (x/y in WCL hundredths of a yard; resourceActor 1 = the source's, 2 = the target's), one query per fight.
        Returns [{"fight", "timestamp", "actor", "x", "y"}]; the caller keeps the players."""
        events = self._paged_events_per_fight(GET_WINDOW_ALL_QUERY, {
            fid: {"code": code, "fightIds": [fid], "startTime": start, "endTime": end} for fid, (start, end) in windows.items()})
        out = []
        for e in events:
            if "x" not in e:
                continue
            who = e.get("sourceID") if e.get("resourceActor") == 1 else e.get("targetID")
            out.append({"fight": e.get("fight"), "timestamp": e["timestamp"], "actor": who, "x": e["x"], "y": e["y"]})
        return out

    def fetch_tick_times(self, code: str, windows: dict, ability_id: int) -> List[dict]:
        """When one ability hit players, per fight in a window {fight id: (start ms, end ms)}, one query per fight.
        Slimmed to fight and timestamp."""
        events = self._paged_events_per_fight(GET_TICKS_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": f"ability.id = {ability_id}", "startTime": start, "endTime": end}
            for fid, (start, end) in windows.items()})
        return [{"fight": e.get("fight"), "timestamp": e["timestamp"]} for e in events]

    def fetch_enemy_positions(self, code: str, windows: dict, actor_ids: List[int]) -> List[dict]:
        """Damage done to the given NPCs (report actor ids: targetID works on DamageDone only, a
        filterExpression on target.gameID matches nothing) with their position (x/y, WCL hundredths of a yard), per fight in a window
        {fight id: (start ms, end ms)}, one query per fight and actor. Slimmed to the fields used."""
        events = self._paged_events_per_fight(GET_ENEMY_POSITIONS_QUERY, {
            (fid, aid): {"code": code, "fightIds": [fid], "targetId": aid, "startTime": start, "endTime": end}
            for fid, (start, end) in windows.items() for aid in actor_ids})
        return [{k: e[k] for k in ("fight", "timestamp", "targetID", "targetInstance", "x", "y", "hitPoints") if k in e}
                for e in events]

    def fetch_damage_taken_by_ability(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """DamageTaken events for the given ability IDs (boss mechanics), one query per
        fight in parallel — ticking mechanics can produce many events per pull."""
        filter_expr = f"ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        return self._paged_events_per_fight(GET_DAMAGE_TAKEN_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": filter_expr} for fid in fight_ids
        })

    def fetch_debuff_applications(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """applydebuff events on players for the given ability IDs, one query per fight in parallel."""
        filter_expr = f"type = 'applydebuff' AND ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        return self._paged_events_per_fight(GET_DEBUFFS_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": filter_expr} for fid in fight_ids
        })

    def fetch_all_damage_taken(self, code: str, fight_id: int, start: int, end: int) -> List[dict]:
        """Every DamageTaken event of one fight, whichever the ability and with no filter (the rule tester lists
        what hit the players: app/services/rule_tester.py), read whole (`_whole_events`)."""
        return self._whole_events(GET_ALL_DAMAGE_TAKEN_QUERY, code, fight_id, start, end)

    def fetch_all_debuff_applications(self, code: str, fight_id: int, start: int, end: int) -> List[dict]:
        """Every applydebuff event on players in one fight, whichever the ability (the rule tester), read whole."""
        return self._whole_events(GET_ALL_DEBUFFS_QUERY, code, fight_id, start, end)

    def fetch_all_heals(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """Healing events for the given ability IDs (HP pots / healthstones and self-healing
        defensives), one query per fight (a multi-fight events query can stop paginating at
        the first fight boundary — see fetch_overkill_hits)."""
        filter_expr = f"ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        return self._paged_events_per_fight(GET_HEALS_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": filter_expr} for fid in fight_ids
        })

    def fetch_all_buffs(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """applybuff events for the given ability IDs (passive procs and self-buffs), one query per fight."""
        filter_expr = f"type = 'applybuff' AND ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        return self._paged_events_per_fight(GET_BUFFS_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": filter_expr} for fid in fight_ids
        })

    def fetch_enemy_casts(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """Finished casts (type 'cast') by the boss and its adds for the given IDs, one query per fight in parallel."""
        filter_expr = f"type = 'cast' AND ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        return self._paged_events_per_fight(GET_ENEMY_CASTS_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": filter_expr} for fid in fight_ids
        })

    def fetch_enemy_casts_at(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """fetch_enemy_casts with where the caster stood and faced (x/y in WCL hundredths of a yard, facing in
        hundredths of a radian), one query per fight. Slimmed to the fields used. dataType All: Casts leaves out
        casts by some NPCs (the Coiled Altar's orbs)."""
        filter_expr = f"type = 'cast' AND ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        events = self._paged_events_per_fight(GET_ENEMY_CASTS_AT_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": filter_expr} for fid in fight_ids})
        keep = ("fight", "timestamp", "type", "abilityGameID", "sourceID", "sourceInstance", "x", "y", "facing")
        return [{k: e[k] for k in keep if k in e} for e in events]

    def fetch_all_casts(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """Cast events for the given ability IDs, one query per fight."""
        filter_expr = f"ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        return self._paged_events_per_fight(GET_CASTS_QUERY, {
            fid: {"code": code, "fightIds": [fid], "filter": filter_expr} for fid in fight_ids
        })
