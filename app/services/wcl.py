import logging
from datetime import datetime, timedelta
from typing import List, Optional

import httpx

logger = logging.getLogger(__name__)

WCL_TOKEN_URL = "https://www.warcraftlogs.com/oauth/token"
WCL_API_URL = "https://www.warcraftlogs.com/api/v2/client"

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


class WCLClient:
    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self._token: Optional[str] = None
        self._token_expires: Optional[datetime] = None

    def _get_token(self) -> str:
        if self._token and self._token_expires and datetime.utcnow() < self._token_expires:
            return self._token
        resp = httpx.post(
            WCL_TOKEN_URL,
            data={"grant_type": "client_credentials"},
            auth=(self.client_id, self.client_secret),
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        self._token = data["access_token"]
        self._token_expires = datetime.utcnow() + timedelta(seconds=data["expires_in"] - 60)
        return self._token

    def query(self, gql: str, variables: Optional[dict] = None) -> dict:
        token = self._get_token()
        resp = httpx.post(
            WCL_API_URL,
            json={"query": gql, "variables": variables or {}},
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        if "errors" in data:
            raise ValueError(f"WCL GraphQL error: {data['errors']}")
        return data["data"]

    def fetch_report(self, code: str) -> dict:
        return self.query(GET_REPORT_QUERY, {"code": code})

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

    def fetch_damage_taken_for_fights(self, code: str, fight_ids: List[int]) -> List[dict]:
        """Fetches all DamageTaken events for the given fights (for last-3-hits display).
        Queries one fight at a time to avoid WCL pagination stopping at fight boundaries."""
        events: list[dict] = []
        for fid in fight_ids:
            start_time = None
            while True:
                data = self.query(GET_DAMAGE_TAKEN_QUERY, {
                    "code": code,
                    "fightIds": [fid],
                    "filter": "target.type = 'Player'",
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
