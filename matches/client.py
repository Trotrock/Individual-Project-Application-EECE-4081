from datetime import date, datetime, timedelta, timezone
import os

import requests


class SportsApiError(Exception):
    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


class SportsApiClient:
    base_url = "https://api.football-data.org/v4"
    competition_code = "PD"
    position_codes = {
        "goalkeeper": "GK",
        "defence": "DF",
        "defense": "DF",
        "defender": "DF",
        "midfield": "MF",
        "midfielder": "MF",
        "offence": "FW",
        "offense": "FW",
        "attacker": "FW",
        "forward": "FW",
    }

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
            response = error.response
            upstream_status = response.status_code if response is not None else None
            upstream_message = None
            if response is not None:
                try:
                    error_payload = response.json()
                except (requests.RequestException, ValueError):
                    error_payload = {}
                if isinstance(error_payload, dict):
                    upstream_message = error_payload.get("error")
            message = f"football-data.org /{endpoint} returned HTTP {upstream_status}."
            if isinstance(upstream_message, str):
                message += f" {upstream_message[:300]}"
            raise SportsApiError(
                message,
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

        barcelona_id = None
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
            if team_name.casefold() == "fc barcelona":
                barcelona_id = team_info.get("id")

        if not barcelona_id:
            raise SportsApiError("FC Barcelona was not found in the LaLiga standings.", 502)

        today = datetime.now(timezone.utc).date()
        season_end = season.get("endDate")
        if not isinstance(season_end, str):
            raise SportsApiError("football-data.org did not return the season end date.", 502)
        try:
            season_end_date = date.fromisoformat(season_end)
        except ValueError as error:
            raise SportsApiError("football-data.org returned an invalid season end date.", 502) from error
        date_to = max(season_end_date + timedelta(days=1), today + timedelta(days=1))

        matches_data = self._get_json(
            f"competitions/{self.competition_code}/matches",
            params={
                "dateFrom": today.isoformat(),
                "dateTo": date_to.isoformat(),
                "limit": 500,
            },
        )
        matches = matches_data.get("matches") or []
        upcoming_matches = []
        for match in matches:
            home_team = match.get("homeTeam") or {}
            away_team = match.get("awayTeam") or {}
            if barcelona_id not in (home_team.get("id"), away_team.get("id")):
                continue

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
        next_match_payload = None
        if upcoming_matches:
            _, match = min(upcoming_matches, key=lambda item: item[0])
            next_match_payload = match
            next_match = {
                "home_team": match["homeTeam"]["name"],
                "away_team": match["awayTeam"]["name"],
                "date": match["utcDate"],
                "stadium": match.get("venue") or (match["homeTeam"].get("venue")),
            }

        squad = None
        squad_error = None
        team_data = {}
        try:
            team_data = self._get_json(f"teams/{barcelona_id}")
            provider_squad = team_data.get("squad")
            if not isinstance(provider_squad, list):
                raise SportsApiError(
                    "football-data.org did not return FC Barcelona squad data.",
                    502,
                )
            squad = []
            for player in provider_squad:
                if (
                    not isinstance(player, dict)
                    or not isinstance(player.get("name"), str)
                    or not player["name"].strip()
                ):
                    continue
                position = self.position_codes.get(
                    str(player.get("position", "")).casefold(),
                    "OT",
                )
                number = player.get("shirtNumber")
                if not isinstance(number, int) or number < 0:
                    number = None
                squad.append(
                    {
                        "name": player["name"],
                        "number": number,
                        "position": position,
                    }
                )
        except SportsApiError as error:
            squad_error = str(error)

        venue_error = None
        if next_match and next_match_payload and not next_match["stadium"]:
            home_team = next_match_payload.get("homeTeam") or {}
            home_team_id = home_team.get("id")
            home_team_venue = None
            if home_team_id == barcelona_id:
                home_team_venue = team_data.get("venue")
                if not home_team_venue and squad_error:
                    venue_error = squad_error
            elif home_team_id:
                try:
                    home_team_data = self._get_json(f"teams/{home_team_id}")
                    home_team_venue = home_team_data.get("venue")
                except SportsApiError as error:
                    venue_error = str(error)
            if not home_team_venue and not venue_error:
                venue_error = "football-data.org did not provide the home team's venue."
            next_match["stadium"] = home_team_venue or "Venue not announced"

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
            "squad": squad,
            "squad_error": squad_error,
            "venue_error": venue_error,
        }
