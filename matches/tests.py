from django.test import TestCase, SimpleTestCase
from django.urls import reverse
from django.utils import timezone
from datetime import datetime
from unittest.mock import Mock, call, patch
import requests
from .client import SportsApiClient, SportsApiError
from .models import Match, Team, League, LeagueTableEntry

class MatchDashboardAcceptanceTest(TestCase):
    def test_match_displays_on_dashboard_at_exact_time_boundary(self):
        """
        Acceptance Test: Verifies that an upcoming match exactly at the 
        current time boundary correctly renders on the UI boundary layout.
        """
        league = League.objects.create(name="Primera Division", competition_code="PD")
        home = Team.objects.create(name="FC Barcelona")
        away = Team.objects.create(name="Real Madrid")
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
        self.assertContains(response, 'id="match-countdown"')
        self.assertNotContains(response, "Old Fake Club")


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
                    "utcDate": "2099-01-03T20:00:00Z",
                    "homeTeam": {"name": "FC Barcelona"},
                    "awayTeam": {"name": "Real Madrid"},
                    "venue": "Spotify Camp Nou",
                }
            ]
        }
        session = Mock()
        session.get.side_effect = [standings_response, matches_response]

        result = SportsApiClient(api_key="test-token", session=session).fetch_latest_match()

        self.assertEqual(result["league"]["season"], "2098/2099")
        self.assertEqual(result["league"]["code"], "PD")
        self.assertEqual(result["standings"][0]["points"], 25)
        self.assertEqual(result["match_details"]["away_team"], "Real Madrid")
        session.get.assert_has_calls(
            [
                call(
                    "https://api.football-data.org/v4/competitions/PD/standings",
                    headers={"X-Auth-Token": "test-token"},
                    params=None,
                    timeout=10,
                ),
                call(
                    "https://api.football-data.org/v4/teams/81/matches",
                    headers={"X-Auth-Token": "test-token"},
                    params={
                        "dateFrom": datetime.now(timezone.UTC).date().isoformat(),
                        "competitions": "PD",
                    },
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
        }

        response = self.client.get(reverse("sync_match"))

        self.assertEqual(response.status_code, 200)
        entry = LeagueTableEntry.objects.get(team__name="FC Barcelona")
        self.assertEqual(entry.points, 25)
        match = Match.objects.get(home_team__name="FC Barcelona")
        self.assertEqual(match.away_team.name, "Real Madrid")
        self.assertEqual(match.stadium, "Spotify Camp Nou")
