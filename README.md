# FC Barcelona Matchday Dashboard

A Django dashboard for FC Barcelona supporters. It retrieves LaLiga standings
and FC Barcelona's next LaLiga fixture from [football-data.org](https://www.football-data.org/),
then displays a live browser countdown to kickoff.

## Local setup

1. Install Python and create/activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install project dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Register at football-data.org for an API token. Create a `.env` file in the
   repository root and add:

   ```dotenv
   FOOTBALL_DATA_API_KEY=your_token_here
   ```

   Keep the token private. `.env` is ignored by Git.

4. Apply migrations and start Django:

   ```powershell
   python manage.py migrate
   python manage.py runserver
   ```

5. Open <http://127.0.0.1:8000/> and select **Trigger Live Network API Sync**.
   The sync fetches the LaLiga standings and FC Barcelona's next LaLiga fixture.
   Refresh the dashboard after a successful sync; the countdown updates every
   second in the browser.

The app uses the football-data.org v4 `competitions/PD/standings` and
`teams/{id}/matches` endpoints. API access, update frequency, and available
competitions depend on your football-data.org plan.
