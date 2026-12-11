# Live Football Data Sync Runbook

## Confirm a sync failure

1. Check the Django application logs for `matches.views` errors around the
   `/matches/sync/` request. The log record includes the upstream endpoint,
   error type, and status code; it does not include the API token.
2. Check the sync response:
   - **503**: `FOOTBALL_DATA_API_KEY` is missing. Set it in the repository-root
     `.env` file and restart Django.
   - **504**: football-data.org did not respond before the request timeout.
   - **502**: the upstream API returned an error, the network request failed,
     or the response could not be parsed.
3. Check football-data.org availability, the token, plan access, and request
   limits. The application uses the `PD` competition for LaLiga.

## Recover

After correcting the token, connectivity, or upstream issue, visit
`/matches/sync/` again. A successful response confirms the standings and
upcoming fixture were ingested; return to `/` to view the refreshed dashboard.

The dashboard currently has no historical-data fallback. It retains the last
successfully synced database records if an upstream sync fails.
