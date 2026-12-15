# Pro Clubs Build Planner

FC 27 Pro Clubs build planner and level-70 optimizer for our group. Separate
Streamlit app from Palace Stats; shares the same Drive folder for storage.

Run locally: `cd build_planner && ../.venv/bin/streamlit run app.py`
Tests: `cd build_planner && ../.venv/bin/python -m unittest test_builder test_profiles`

| File | What |
|---|---|
| app.py | the page |
| board.py | attribute board component (drag bars, colour-coded boosts) |
| builder.py | game rules: costs, body/mastery/facility boosts, PlayStyle checks, optimizer, roles |
| profiles.py | saved profiles by email (+ optional PIN) and club facilities |
| storage.py | local CSV / Google Drive backend (copy of streamlit_app/storage.py) |
| builder_data/ | game data + role profiles; see builder_data/README.md for sources |

Streamlit Cloud: main file `build_planner/app.py`. Secrets: `FC_STORAGE_BACKEND = "drive"`,
`FC_DRIVE_FOLDER_ID`, `GOOGLE_SERVICE_ACCOUNT_JSON` (same as Palace Stats), `PLANNER_ADMIN_PASSWORD`.
Data files written: `planner_profiles.csv`, `planner_club_facilities.csv`, `planner_shared_builds.csv`
(on Drive each must already exist in the folder: the service account can update files but not create them).
