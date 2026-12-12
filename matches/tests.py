from datetime import datetime
from unittest.mock import Mock, call, patch

import requests
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from .client import SportsApiClient, SportsApiError
from .models import League, LeagueTableEntry, Match, Player, Team


class MatchDashboardAcceptanceTest(TestCase):
    def test_match_displays_on_dashboard_at_exact_time_boundary(self):
        """
        Acceptance Test: Verifies that an upcoming match exactly at the 
        current time boundary correctly renders on the UI boundary layout.
        """
        league = League.objects.create(name="Primera Division", competition_code="PD")
        home = Team.objects.create(name="FC Barcelona")
        away = Team.objects.create(name="Real Madrid")
        espanyol = Team.objects.create(name="RCD Espanyol de Barcelona")
        LeagueTableEntry.objects.create(
            league=league,
            team=home,
            position=1,
            points=45,
        )
        LeagueTableEntry.objects.create(
            league=league,
            team=espanyol,
            position=2,
            points=40,
        )
        Player.objects.create(
            team=home,
            name="Pedri",
            jersey_number=8,
            position="MF",
        )
        legacy_league = League.objects.create(name="LaLiga")
        legacy_team = Team.objects.create(name="Old Fake Club")
        LeagueTableEntry.objects.create(
            league=legacy_league,
            team=legacy_team,
            position=1,
        )
        
        boundary_time = datetime(2099, 10, 19, 21, 0, tzinfo=timezone.UTC)
        
        Match.objects.create(
            league=league,
            home_team=home,
            away_team=away,
            match_date=boundary_time
        )
        Match.objects.create(
            league=legacy_league,
            home_team=home,
            away_team=legacy_team,
            match_date=boundary_time,
        )

        url = reverse('standings_dashboard')  
        with patch("matches.views.timezone.now", return_value=boundary_time):
            response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "FC Barcelona")
        self.assertContains(response, "Real Madrid")
        self.assertContains(response, "RCD Espanyol de Barcelona")
        self.assertContains(response, "Pedri")
        self.assertContains(response, 'id="match-countdown"')
        self.assertNotContains(response, "Old Fake Club")
        self.assertEqual(response.content.decode().count('class="barca-row"'), 1)


class LeagueTablePropertyUnitTest(SimpleTestCase):
    def test_goal_difference_calculation_with_negative_differential(self):
        """
        Unit Test: Asserts the pure calculation behavior of the domain logic.
        Runs completely in-memory with zero database dependencies (Fast & Isolated).
        """
        # 1. Arrange - Construct objects cleanly in memory without .create() or .save()
        mock_team = Team(name="Málaga CF")
        entry = LeagueTableEntry(
            team=mock_team,
            goals_for=4,
            goals_against=13
        )
        
        # 2. Act - Invoke the pure computing business logic surface
        gd = entry.goal_difference
        
        # 3. Assert - Check the computational outcome instead of database boilerplate
        self.assertEqual(gd, -9)


class SportsApiClientTest(SimpleTestCase):
    def test_fetch_latest_match_maps_standings_and_next_fixture(self):
        standings_response = Mock()
        standings_response.json.return_value = {
            "competition": {"name": "Primera Division", "area": {"name": "Spain"}},
            "season": {"startDate": "2098-08-01", "endDate": "2099-05-31"},
            "standings": [
                {
                    "type": "TOTAL",
                    "table": [
                        {
                            "position": 1,
                            "team": {"id": 81, "name": "FC Barcelona", "tla": "FCB"},
                            "playedGames": 10,
                            "won": 8,
                            "draw": 1,
                            "lost": 1,
                            "points": 25,
                            "goalsFor": 24,
                            "goalsAgainst": 8,
                        }
                    ],
                }
            ],
        }
        matches_response = Mock()
        matches_response.json.return_value = {
            "matches": [
                {
                    "utcDate": "2098-12-01T20:00:00Z",
                    "homeTeam": {"id": 90, "name": "Real Betis Balompié"},
                    "awayTeam": {"id": 86, "name": "Real Madrid CF"},
                    "venue": "Estadio Benito Villamarín",
                },
                {
                    "utcDate": "2099-01-03T20:00:00Z",
                    "homeTeam": {"id": 90, "name": "Real Betis Balompié"},
                    "awayTeam": {"id": 81, "name": "FC Barcelona"},
                }
            ]
        }
        team_response = Mock()
        team_response.json.return_value = {
            "venue": "Spotify Camp Nou",
            "squad": [
                {"name": "Pedri", "shirtNumber": 8, "position": "Midfield"},
                {"name": "Player without number", "shirtNumber": None, "position": "Unknown"},
            ]
        }
        home_team_response = Mock()
        home_team_response.json.return_value = {"venue": "Estadio Benito Villamarín"}
        session = Mock()
        session.get.side_effect = [
            standings_response,
            matches_response,
            team_response,
            home_team_response,
        ]

        result = SportsApiClient(api_key="test-token", session=session).fetch_latest_match()

        self.assertEqual(result["league"]["season"], "2098/2099")
        self.assertEqual(result["league"]["code"], "PD")
        self.assertEqual(result["standings"][0]["points"], 25)
        self.assertEqual(result["match_details"]["home_team"], "Real Betis Balompié")
        self.assertEqual(result["match_details"]["away_team"], "FC Barcelona")
        self.assertEqual(
            result["match_details"]["stadium"],
            "Estadio Benito Villamarín",
        )
        self.assertEqual(
            result["squad"],
            [
                {"name": "Pedri", "number": 8, "position": "MF"},
                {"name": "Player without number", "number": None, "position": "OT"},
            ],
        )
        self.assertIsNone(result["squad_error"])
        self.assertIsNone(result["venue_error"])
        session.get.assert_has_calls(
            [
                call(
                    "https://api.football-data.org/v4/competitions/PD/standings",
                    headers={"X-Auth-Token": "test-token"},
                    params=None,
                    timeout=10,
                ),
                call(
                    "https://api.football-data.org/v4/competitions/PD/matches",
                    headers={"X-Auth-Token": "test-token"},
                    params={
                        "dateFrom": datetime.now(timezone.UTC).date().isoformat(),
                        "dateTo": "2099-06-01",
                        "limit": 500,
                    },
                    timeout=10,
                ),
                call(
                    "https://api.football-data.org/v4/teams/81",
                    headers={"X-Auth-Token": "test-token"},
                    params=None,
                    timeout=10,
                ),
                call(
                    "https://api.football-data.org/v4/teams/90",
                    headers={"X-Auth-Token": "test-token"},
                    params=None,
                    timeout=10,
                ),
            ]
        )

    def test_fetch_requires_api_token(self):
        client = SportsApiClient(api_key="")

        with self.assertRaisesRegex(SportsApiError, "FOOTBALL_DATA_API_KEY"):
            client.fetch_latest_match()

    def test_http_error_includes_status_from_falsey_response(self):
        response = requests.Response()
        response.status_code = 403
        session = Mock()
        session.get.side_effect = requests.HTTPError(
            "403 Client Error",
            response=response,
        )

        with self.assertRaises(SportsApiError) as error:
            SportsApiClient(api_key="test-token", session=session)._get_json("matches")

        self.assertIn("HTTP 403", str(error.exception))

    def test_http_error_includes_provider_message(self):
        response = requests.Response()
        response.status_code = 400
        response._content = b'{"error":"dateFrom and dateTo must be set together"}'
        session = Mock()
        session.get.side_effect = requests.HTTPError(
            "400 Client Error",
            response=response,
        )

        with self.assertRaises(SportsApiError) as error:
            SportsApiClient(api_key="test-token", session=session)._get_json("matches")

        self.assertIn("dateFrom and dateTo", str(error.exception))

    def test_squad_endpoint_failure_does_not_discard_standings_or_fixture(self):
        standings_response = Mock()
        standings_response.json.return_value = {
            "competition": {"name": "Primera Division", "area": {"name": "Spain"}},
            "season": {"startDate": "2098-08-01", "endDate": "2099-05-31"},
            "standings": [
                {
                    "type": "TOTAL",
                    "table": [
                        {
                            "position": 1,
                            "team": {"id": 81, "name": "FC Barcelona", "tla": "FCB"},
                            "playedGames": 10,
                            "won": 8,
                            "draw": 1,
                            "lost": 1,
                            "points": 25,
                            "goalsFor": 24,
                            "goalsAgainst": 8,
                        }
                    ],
                }
            ],
        }
        matches_response = Mock()
        matches_response.json.return_value = {"matches": []}
        squad_response = requests.Response()
        squad_response.status_code = 403
        session = Mock()
        session.get.side_effect = [
            standings_response,
            matches_response,
            requests.HTTPError("403 Client Error", response=squad_response),
        ]

        result = SportsApiClient(api_key="test-token", session=session).fetch_latest_match()

        self.assertEqual(len(result["standings"]), 1)
        self.assertIsNone(result["squad"])
        self.assertIn("HTTP 403", result["squad_error"])


class SportsApiSyncTest(TestCase):
    @patch("matches.views.SportsApiClient.fetch_latest_match")
    def test_sync_persists_api_standings_and_next_match(self, fetch_latest_match):
        fetch_latest_match.return_value = {
            "league": {
                "name": "Primera Division",
                "code": "PD",
                "country": "Spain",
                "season": "2098/2099",
            },
            "standings": [
                {
                    "team": "FC Barcelona",
                    "short_name": "Barcelona",
                    "position": 1,
                    "played": 10,
                    "wins": 8,
                    "draws": 1,
                    "losses": 1,
                    "points": 25,
                    "gf": 24,
                    "ga": 8,
                }
            ],
            "match_details": {
                "home_team": "FC Barcelona",
                "away_team": "Real Madrid",
                "date": "2099-01-03T20:00:00Z",
                "stadium": "Spotify Camp Nou",
            },
            "squad": [
                {"name": "Pedri", "number": 8, "position": "MF"},
            ],
            "squad_error": None,
            "venue_error": None,
        }

        response = self.client.get(reverse("sync_match"))

        self.assertEqual(response.status_code, 200)
        entry = LeagueTableEntry.objects.get(team__name="FC Barcelona")
        self.assertEqual(entry.points, 25)
        match = Match.objects.get(home_team__name="FC Barcelona")
        self.assertEqual(match.away_team.name, "Real Madrid")
        self.assertEqual(match.stadium, "Spotify Camp Nou")
        self.assertTrue(Player.objects.filter(team__name="FC Barcelona", name="Pedri").exists())
        self.assertContains(response, "Sync complete")
        self.assertContains(response, "result-card")

    @patch("matches.views.SportsApiClient.fetch_latest_match")
    def test_sync_failure_renders_styled_result_page(self, fetch_latest_match):
        fetch_latest_match.side_effect = SportsApiError("upstream unavailable", 502)

        response = self.client.get(reverse("sync_match"))

        self.assertEqual(response.status_code, 502)
        self.assertContains(response, "Sync couldn’t complete", status_code=502)
        self.assertContains(response, "result-card", status_code=502)
