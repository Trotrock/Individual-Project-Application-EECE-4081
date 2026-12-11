import logging
from datetime import datetime

from django.db import models, transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone

from .client import SportsApiClient, SportsApiError
from .models import League, LeagueTableEntry, Match, Team


def standings_dashboard(request):
    la_liga_table = LeagueTableEntry.objects.filter(
        league__competition_code=SportsApiClient.competition_code
    ).select_related("team")

    next_match = Match.objects.filter(
        (models.Q(home_team__name__icontains="Barcelona")
         | models.Q(away_team__name__icontains="Barcelona")),
        league__competition_code=SportsApiClient.competition_code,
        match_date__gte=timezone.now(),
    ).select_related("home_team", "away_team").order_by("match_date").first()

    context = {
        'la_liga_table': la_liga_table,
        'next_match': next_match,
    }
    return render(request, 'matches/dashboard.html', context)


def sync_and_render_match(_request):
    logger = logging.getLogger("matches.views")
    logger.info("Initiating external sports API match sync")
    client = SportsApiClient()

    try:
        api_data = client.fetch_latest_match()
    except SportsApiError as error:
        logger.error("Failed to complete match sync operation", extra={
            "extra_data": {
                "api_endpoint": "https://api.football-data.org/v4",
                "error_type": type(error).__name__,
                "status_code": error.status_code,
                "error_msg": str(error),
            }
        })
        return HttpResponse(
            "Live sync failed. Check FOOTBALL_DATA_API_KEY and the application logs.",
            status=error.status_code,
        )

    league_data = api_data["league"]
    with transaction.atomic():
        league, _ = League.objects.update_or_create(
            name=league_data["name"],
            defaults={
                "competition_code": league_data["code"],
                "country": league_data["country"],
                "season": league_data["season"],
            },
        )

        updated_team_names = []
        for standing in api_data["standings"]:
            team, _ = Team.objects.update_or_create(
                name=standing["team"],
                defaults={"short_name": standing["short_name"]},
            )
            updated_team_names.append(team.name)
            LeagueTableEntry.objects.update_or_create(
                league=league,
                team=team,
                defaults={
                    "position": standing["position"],
                    "points": standing["points"],
                    "matches_played": standing["played"],
                    "wins": standing["wins"],
                    "losses": standing["losses"],
                    "draws": standing["draws"],
                    "goals_for": standing["gf"],
                    "goals_against": standing["ga"],
                },
            )

        LeagueTableEntry.objects.filter(league=league).exclude(
            team__name__in=updated_team_names
        ).delete()

        barcelona = Team.objects.filter(name__icontains="Barcelona").first()
        if barcelona:
            upcoming_barcelona_matches = Match.objects.filter(
                league=league,
                match_date__gte=timezone.now(),
            ).filter(
                models.Q(home_team=barcelona) | models.Q(away_team=barcelona)
            )
            upcoming_barcelona_matches.delete()

        match_info = api_data["match_details"]
        if match_info:
            home_team, _ = Team.objects.get_or_create(name=match_info["home_team"])
            away_team, _ = Team.objects.get_or_create(name=match_info["away_team"])
            match_date = datetime.fromisoformat(
                match_info["date"].replace("Z", "+00:00")
            )
            Match.objects.create(
                league=league,
                home_team=home_team,
                away_team=away_team,
                match_date=match_date,
                stadium=match_info["stadium"],
            )

    logger.info("Successfully completed ingestion sync pipeline processing", extra={
        "extra_data": {"league_name": league.name, "status_code": 200}
    })
    return HttpResponse(
        "<h3>Live data sync complete.</h3>"
        "<p><a href='/'>Return to the dashboard</a> to see the updated standings and fixture.</p>"
    )


logger = logging.getLogger(__name__)


def match_detail_view(request, match_id):
    logger.info(f"Fetching record data for match", extra={
        "extra_data": {"match_id": match_id}
    })
    
    try:
        raise ValueError("Match data payload corrupt")
        
    except Exception as e:
        logger.error("Failed to retrieve match metrics", extra={
            "extra_data": {"match_id": match_id, "error_msg": str(e), "status_code": 500}
        })
        return JsonResponse({"status": "error", "message": "Internal error"}, status=500)