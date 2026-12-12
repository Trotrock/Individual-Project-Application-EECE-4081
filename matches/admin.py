from django.contrib import admin

from .models import League, LeagueTableEntry, Match, Player, Team, TeamFormation

admin.site.register(League)
admin.site.register(Team)
admin.site.register(LeagueTableEntry)
admin.site.register(Player)
admin.site.register(Match)
admin.site.register(TeamFormation)
