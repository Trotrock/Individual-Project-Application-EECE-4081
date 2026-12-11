from datetime import datetime, timezone
import os

import requests


class SportsApiError(Exception):
    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


class SportsApiClient:
    base_url = "https://api.football-data.org/v4"
    competition_code = "PD"

    def __init__(self, api_key=None, session=None):
        self.api_key = api_key if api_key is not None else os.getenv("FOOTBALL_DATA_API_KEY")
        self.session = session or requests.Session()

    def _get_json(self, endpoint, params=None):
        if not self.api_key:
            raise SportsApiError("FOOTBALL_DATA_API_KEY is not configured.", 503)

        try:
            response = self.session.get(
                f"{self.base_url}/{endpoint}",
                headers={"X-Auth-Token": self.api_key},
                params=params,
                timeout=10,
            )
            response.raise_for_status()
            payload = response.json()
        except requests.Timeout as error:
            raise SportsApiError("football-data.org request timed out.", 504) from error
        except requests.HTTPError as error:
            upstream_status = (
                error.response.status_code if error.response is not None else None
            )
            raise SportsApiError(
                f"football-data.org returned HTTP {upstream_status}.",
                502,
            ) from error
        except ValueError as error:
            raise SportsApiError("football-data.org returned invalid JSON.", 502) from error
        except requests.RequestException as error:
            raise SportsApiError("Could not connect to football-data.org.", 502) from error

        if not isinstance(payload, dict):
            raise SportsApiError("football-data.org returned an unexpected response.", 502)
        return payload

    def fetch_latest_match(self):
        standings_data = self._get_json(f"competitions/{self.competition_code}/standings")
        competition = standings_data.get("competition")
        season = standings_data.get("season") or {}
        standings = standings_data.get("standings") or []
        total_standings = next(
            (item for item in standings if item.get("type") == "TOTAL"),
            standings[0] if standings else None,
        )
        table = total_standings.get("table", []) if total_standings else []

        if not isinstance(competition, dict) or not table:
            raise SportsApiError("football-data.org returned no LaLiga standings.", 502)

        team_ids = {}
        normalized_standings = []
        for item in table:
            team_info = item.get("team") or {}
            team_name = team_info.get("name")
            if not team_name:
                continue
            normalized_standings.append(
                {
                    "team": team_name,
                    "short_name": team_info.get("tla", ""),
                    "position": item["position"],
                    "played": item["playedGames"],
                    "wins": item["won"],
                    "draws": item["draw"],
                    "losses": item["lost"],
                    "points": item["points"],
                    "gf": item["goalsFor"],
                    "ga": item["goalsAgainst"],
                }
            )
            if "barcelona" in team_name.casefold():
                team_ids[team_name] = team_info.get("id")

        barcelona_id = next((team_id for team_id in team_ids.values() if team_id), None)
        if not barcelona_id:
            raise SportsApiError("FC Barcelona was not found in the LaLiga standings.", 502)

        today = datetime.now(timezone.utc).date().isoformat()
        matches_data = self._get_json(
            f"teams/{barcelona_id}/matches",
            params={"dateFrom": today, "competitions": self.competition_code},
        )
        matches = matches_data.get("matches") or []
        upcoming_matches = []
        for match in matches:
            kickoff = match.get("utcDate")
            if not kickoff:
                continue
            try:
                kickoff_time = datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
            except ValueError as error:
                raise SportsApiError("football-data.org returned an invalid kickoff time.", 502) from error
            if kickoff_time.tzinfo is not None and kickoff_time > datetime.now(timezone.utc):
                upcoming_matches.append((kickoff_time, match))

        next_match = None
        if upcoming_matches:
            _, match = min(upcoming_matches, key=lambda item: item[0])
            next_match = {
                "home_team": match["homeTeam"]["name"],
                "away_team": match["awayTeam"]["name"],
                "date": match["utcDate"],
                "stadium": match.get("venue") or "Venue not announced",
            }

        season_start = season.get("startDate", "")
        season_end = season.get("endDate", "")
        season_label = (
            f"{season_start[:4]}/{season_end[:4]}"
            if season_start and season_end
            else str(season.get("year", ""))
        )

        return {
            "league": {
                "name": competition["name"],
                "code": self.competition_code,
                "country": (competition.get("area") or {}).get("name", ""),
                "season": season_label,
            },
            "standings": normalized_standings,
            "match_details": next_match,
        }
