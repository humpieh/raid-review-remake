import logging
import time
from datetime import datetime, timedelta
from typing import List, Optional

import httpx

logger = logging.getLogger(__name__)

WCL_TOKEN_URL = "https://www.warcraftlogs.com/oauth/token"
WCL_API_URL = "https://www.warcraftlogs.com/api/v2/client"
WCL_USER_API_URL = "https://www.warcraftlogs.com/api/v2/user"

TOKEN_TIMEOUT = 30
QUERY_TIMEOUT = 120
MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = [3, 8]


class WCLTimeoutError(Exception):
    """Raised when the WarcraftLogs API repeatedly fails to respond in time."""


def _post_with_retry(url: str, **kwargs) -> httpx.Response:
    """POSTs to the WCL API, retrying on read/connect timeouts.

    WCL's API can be slow to generate large event pages (e.g. long, wipe-heavy
    reports), so a single timeout isn't necessarily a real failure.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            return httpx.post(url, **kwargs)
        except httpx.TimeoutException as exc:
            last_exc = exc
            if attempt < MAX_ATTEMPTS - 1:
                logger.warning(
                    "WCL API request timed out (attempt %d/%d), retrying...",
                    attempt + 1, MAX_ATTEMPTS,
                )
                time.sleep(RETRY_BACKOFF_SECONDS[attempt])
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
      fights(difficulty: 5) {
        id
        name
        kill
        startTime
        endTime
        difficulty
      }
      masterData {
        actors {
          id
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
query ListReports($userID: Int, $guildID: Int, $limit: Int) {
  reportData {
    reports(userID: $userID, guildID: $guildID, limit: $limit) {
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


class WCLClient:
    def __init__(self, client_id: str, client_secret: str, user_token: Optional[str] = None):
        """With `user_token` (from Sign in with Warcraft Logs) queries go to the user
        API and see everything the user can, including unlisted/private reports."""
        self.client_id = client_id
        self.client_secret = client_secret
        self._user_token = user_token
        self._token: Optional[str] = None
        self._token_expires: Optional[datetime] = None

    def _get_token(self) -> str:
        if self._user_token:
            return self._user_token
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

    def query(self, gql: str, variables: Optional[dict] = None) -> dict:
        token = self._get_token()
        resp = _post_with_retry(
            WCL_USER_API_URL if self._user_token else WCL_API_URL,
            json={"query": gql, "variables": variables or {}},
            headers={"Authorization": f"Bearer {token}"},
            timeout=QUERY_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        if "errors" in data:
            raise ValueError(f"WCL GraphQL error: {data['errors']}")
        return data["data"]

    def fetch_report(self, code: str) -> dict:
        return self.query(GET_REPORT_QUERY, {"code": code})

    def fetch_current_user(self) -> dict:
        """The signed-in user and their guilds (user API only)."""
        return self.query(GET_CURRENT_USER_QUERY)["userData"]["currentUser"]

    def fetch_reports(self, user_id: Optional[int] = None, guild_id: Optional[int] = None, limit: int = 25) -> List[dict]:
        """Most recent reports for a user's personal logs or a guild, newest first."""
        data = self.query(LIST_REPORTS_QUERY, {"userID": user_id, "guildID": guild_id, "limit": limit})
        return data["reportData"]["reports"]["data"]

    def fetch_all_deaths(self, code: str, fight_ids: List[int]) -> List[dict]:
        """Fetches all death events across the given fights, handling WCL pagination."""
        events: list[dict] = []
        start_time = None
        while True:
            data = self.query(GET_DEATHS_QUERY, {
                "code": code,
                "fightIds": fight_ids,
                "startTime": start_time,
            })
            page = data["reportData"]["report"]["events"]
            events.extend(page["data"])
            next_ts = page.get("nextPageTimestamp")
            if not next_ts:
                break
            start_time = next_ts
        return events

    def fetch_damage_taken_for_fights(self, code: str, target_names_by_fight: dict) -> List[dict]:
        """Fetches DamageTaken events for the given fights, scoped to specific target
        names (the raiders whose deaths need last-hit context).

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
        events: list[dict] = []
        for fid, names in target_names_by_fight.items():
            if not names:
                continue
            quoted = ", ".join('"{}"'.format(n.replace('"', '\\"')) for n in names)
            filter_expr = f"target.name in ({quoted})"
            start_time = None
            while True:
                data = self.query(GET_DAMAGE_TAKEN_QUERY, {
                    "code": code,
                    "fightIds": [fid],
                    "filter": filter_expr,
                    "startTime": start_time,
                })
                page = data["reportData"]["report"]["events"]
                events.extend(page["data"])
                next_ts = page.get("nextPageTimestamp")
                if not next_ts:
                    break
                start_time = next_ts
        return events

    def fetch_all_heals(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """Fetches healing events for the given ability IDs (used for HP pots / healthstones)."""
        filter_expr = f"ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        events: list[dict] = []
        start_time = None
        while True:
            data = self.query(GET_HEALS_QUERY, {
                "code": code,
                "fightIds": fight_ids,
                "filter": filter_expr,
                "startTime": start_time,
            })
            page = data["reportData"]["report"]["events"]
            events.extend(page["data"])
            next_ts = page.get("nextPageTimestamp")
            if not next_ts:
                break
            start_time = next_ts
        return events

    def fetch_all_buffs(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """Fetches applybuff events for the given ability IDs (used for passive procs and self-buffs)."""
        filter_expr = f"type = 'applybuff' AND ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        events: list[dict] = []
        start_time = None
        while True:
            data = self.query(GET_BUFFS_QUERY, {
                "code": code,
                "fightIds": fight_ids,
                "filter": filter_expr,
                "startTime": start_time,
            })
            page = data["reportData"]["report"]["events"]
            events.extend(page["data"])
            next_ts = page.get("nextPageTimestamp")
            if not next_ts:
                break
            start_time = next_ts
        return events

    def fetch_all_casts(self, code: str, fight_ids: List[int], ability_ids: List[int]) -> List[dict]:
        """Fetches cast events for the given ability IDs, handling WCL pagination."""
        filter_expr = f"ability.id IN ({', '.join(str(i) for i in ability_ids)})"
        events: list[dict] = []
        start_time = None
        while True:
            data = self.query(GET_CASTS_QUERY, {
                "code": code,
                "fightIds": fight_ids,
                "filter": filter_expr,
                "startTime": start_time,
            })
            page = data["reportData"]["report"]["events"]
            events.extend(page["data"])
            next_ts = page.get("nextPageTimestamp")
            if not next_ts:
                break
            start_time = next_ts
        return events
