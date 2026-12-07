# Development Guide

## 1. Project Overview

**Pandas Pick & Roll** is an NBA fantasy basketball analytics project designed to identify waiver-wire pickups and streaming opportunities.

The project analyzes NBA data to produce fantasy-relevant features including:

- Schedule advantage
- Recent player production
- Minutes trends
- Injury opportunity
- Fantasy production
- Streaming score

The long-term goal is to provide these insights through a Power BI dashboard.

---

## 2. Project Architecture

The project follows this general pipeline:

```text
NBA Data
   ↓
Data Collection
   ↓
Raw Data
   ↓
Data Processing
   ↓
Feature Engineering
   ↓
Analytics Models
   ↓
Streaming Score
   ↓
Power BI Dashboard
```

The project separates raw data, processed data, feature engineering, and analytical outputs so that each stage can be validated independently.

---

## 3. Project Structure

```text
fantasy-streaming-assistant/
├── data/
│   ├── raw/
│   │   └── injury_reports/   (saved locally, not tracked in Git)
│   └── processed/
│
├── scripts/
│   ├── data_collection/
│   └── data_processing/
│
├── tests/
├── dashboard/
├── sql/
├── utils/
├── config/
│
├── README.md
├── DEVELOPMENT.md
├── pytest.ini
├── requirements.txt
└── requirements-dev.txt
```

---

## 4. Coding Standards

### Python

- Use descriptive variable and function names.
- Avoid generic names such as `df`, `data`, or `temp` outside of quick exploration.
- Use type hints for functions.
- Add docstrings to functions.
- Keep scripts focused on a single responsibility.
- Prefer reusable functions over duplicated logic.

### DataFrames

DataFrames should describe the data they contain.

Good:

```python
players
team_game_logs
weekly_schedule
player_recent_production
streaming_scores
```

Avoid:

```python
df
data
temp
```

### Data Processing

- Convert date columns to `datetime64` before performing date calculations.
- Assign games to fantasy weeks using the Monday of that week (`WEEK_START`).
- Keep raw datasets separate from processed analytical datasets.
- Validate transformations before creating downstream features.

---

## 5. Data Modeling Principles

The project distinguishes between:

1. **Human-readable classifications**
   - Example: `SCHEDULE_RATING`

2. **Numeric scores**
   - Example: future `SCHEDULE_SCORE`

3. **Composite analytics**
   - Example: future `STREAMING_SCORE`

This separation keeps individual analytical components understandable and makes the final Streaming Score easier to explain and tune.

---

## 6. Feature Development Workflow

For each new feature:

1. Define the purpose of the feature.
2. Identify the required input dataset(s).
3. Implement the transformation.
4. Validate the output.
5. Check edge cases and missing data.
6. Remove temporary debugging code.
7. Save the processed output.
8. Commit the completed feature to a dedicated Git branch.
9. Open a pull request.
10. Review the changes before merging into `main`.

Intermediate calculations should be preserved when they provide useful transparency or may be required by future features.

### Running tests

Install runtime and development dependencies, then run pytest from the project root:

```text
pip install -r requirements-dev.txt
pytest
```

Test configuration lives in `pytest.ini`. Tests are stored in `tests/` and can import `utils` and `config` directly.

Tests must run offline:

- No network access (NBA Stats API, injury report downloads).
- No Java runtime (`nbainjuries` starts a JVM when imported).
- No reads or writes to the real `data/` folder; use in-code fixtures or pytest's `tmp_path`.

Any future test that requires internet access must be marked with `@pytest.mark.network`.

Shared test helpers: a fake version of `nbainjuries` and small hand-made injury reports live in `tests/injury_report_fakes.py`; shared pytest fixtures live in `tests/conftest.py`.

---

## 7. Git Workflow

Development should use feature branches rather than making feature changes directly on `main`.

### Standard workflow

```text
main
 ↓
Create feature branch
 ↓
Develop + test
 ↓
Commit
 ↓
Push branch
 ↓
Open Pull Request
 ↓
Review
 ↓
Merge into main
 ↓
Delete feature branch
```

### Branch naming

Use descriptive feature branches such as:

```text
feature/minutes-trend
feature/injury-opportunity
feature/streaming-score
```

### Commit messages

Commits should describe meaningful changes.

Good:

```text
Add NBA schedule data collection
Add minutes trend feature
Refactor file paths using pathlib
```

Avoid:

```text
Update stuff
Fix code
Changes
```

### Pull Requests

Pull requests should contain:

- A clear title
- A short description of the change
- Relevant validation or testing information
- The files/features affected

For completed features, prefer a **squash merge** when appropriate so the `main` branch maintains a clean feature-level history.

---

## 8. Current Analytical Pipeline

### Schedule Analytics

The schedule pipeline currently produces:

- Weekly schedule information
- Team rest analysis
- Back-to-back detection
- Schedule Advantage

The Version 1 Schedule Advantage model uses:

- Game Score
- Rest Score
- Back-to-Back Penalty

The model intentionally uses transparent scoring rules so that its behavior can be understood, debugged, and tuned later.

### Player Analytics

The player production pipeline currently produces:

- Last 5-game averages
- Last 10-game averages
- Games played within each rolling window
- Points, rebounds, assists, and minutes averages
- Fantasy-point averages
- Minutes Trend

Minutes Trend currently compares:

```text
Last 5-game average MPG
        -
Last 10-game average MPG
```

A complete 10-game window is required for a valid Minutes Trend value.

### Fantasy Production

The project currently supports configurable points-based fantasy scoring.

The pipeline follows:

```text
Player Game Logs
       ↓
Processed Player Game Logs
       ↓
Fantasy Scoring Configuration
       ↓
Per-Game Fantasy Points
       ↓
Recent Player Production
       ↓
Last 5 / Last 10 Fantasy Averages
```

The initial scoring configuration is based on Yahoo Fantasy points scoring.

Fantasy scoring is separated from calculation logic through configurable scoring dictionaries so that additional scoring systems can be added without rewriting the underlying calculation logic.

Per-game fantasy points are calculated using vectorized pandas operations rather than row-wise `DataFrame.apply()`.

The reusable `calculate_fantasy_points()` utility remains available for individual stat-line calculations, testing, and validation.

### Injury Data Layer

The injury data layer turns the NBA's official injury report into a table keyed by `PLAYER_ID` and `TEAM_ABBREVIATION`:

```text
NBA injury report (PDF)
       ↓  get_injury_report.py
data/raw/injury_reports/injury_report_YYYY-MM-DD_HHMM.csv   (as received)
       ↓  process_injury_report.py
       ├─ remove placeholder rows        (utils/nba_injuries.py)
       ├─ team name → abbreviation       (utils/nba_teams.py)
       └─ player name → PLAYER_ID        (utils/name_matching.py + player_registry.csv)
       ↓
data/processed/injury_report_pro.csv
```

#### How to run

Run from the project root, in this order:

```text
python -m scripts.data_collection.get_player_registry
python -m scripts.data_collection.get_injury_report
python -m scripts.data_processing.process_injury_report
```

| Script | Needs | When to re-run |
|---|---|---|
| `get_player_registry` | Internet | After trades or signings (it refreshes `data/raw/player_registry.csv`) |
| `get_injury_report` | Internet **and Java** | Whenever you want the current report. Add `--at "YYYY-MM-DD HH:MM"` (US Eastern) to save a specific past report |
| `process_injury_report` | Nothing (offline) | After saving a new report; it always uses the newest saved one |

`get_injury_report` skips reports that are already saved, so it is safe to run repeatedly.

If `python` isn't found, use `.venv\Scripts\python.exe` instead (see the README's Getting Started).

When something expected goes wrong (no report published yet, no saved reports, a badly typed `--at` time), the scripts print a one-line `Error:` message saying what to do and exit with code 1. A full traceback means a bug.

#### Match status

Every row of `injury_report_pro.csv` has a `MATCH_STATUS`:

| Status | Meaning | `PLAYER_ID` |
|---|---|---|
| `matched` | Exactly one player with this name on this team | Filled |
| `team_mismatch` | Name is unique in the league, but the registry has him on another team (often a recent trade) | Filled |
| `ambiguous` | Two or more players could be this person | Blank |
| `unmatched` | No player with this name in the registry | Blank |

`process_injury_report` prints every row that is not `matched`.

#### Design rules

- **Raw = as received.** Raw reports keep everything, including `NOT YET SUBMITTED` placeholder rows for teams that haven't reported yet. Cleaning happens during processing, so it can be fixed and re-run.
- **Report slots are US Eastern time.** Reports are published every 15 minutes since 2025-12-22 09:00, and hourly before that. `round_to_report_slot()` holds this rule.
- **Never guess a player ID.** A wrong ID is worse than a blank one; uncertain rows are flagged, not forced.
- **Java is loaded lazily.** Importing `utils.nba_injuries` does not start Java; only downloading a report does. A test protects this, so the test suite runs without Java.

---

## 9. Current Project Status

### Completed

#### Data Collection

- NBA player data collection
- Active player dataset
- Team game log collection
- Player game log collection
- Player registry collection (current-season players and teams)
- Injury report collection

#### Data Processing

- Team game log processing
- Player game log processing
- Player game log deduplication
- Chronological sorting
- Centralized project paths

#### Schedule Analytics

- Weekly schedule analytics
- Team rest analysis
- Back-to-back detection
- Schedule Advantage model

#### Player Analytics

- Recent Player Production
- Last 5-game production averages
- Last 10-game production averages
- Games played within rolling windows
- Minutes Trend

#### Fantasy Production

- Configurable fantasy scoring architecture
- Yahoo Fantasy points configuration
- Reusable fantasy-point calculation utility
- Per-game fantasy-point calculation
- Last 5-game fantasy averages
- Last 10-game fantasy averages

#### Injury Data

- Injury report processing (latest report, matched to player IDs and teams)

#### Testing

- Automated, offline test suite (`pytest`)

---

## 10. Current Development Focus

The immediate goal is a **first working Streaming Score across the whole league**, even if each part is simple. A rough version of the full pipeline shows which parts most need improving, so depth comes after the pipeline works end to end.

Priorities, in order:

1. **Full-league game logs** — turn off `TEST_MODE` in `get_player_game_logs.py` and load players from `player_registry.csv`.
2. **Team on player production** — add `TEAM_ABBREVIATION` to `player_recent_production.csv` (via the registry), so players can be joined to `schedule_advantage.csv`.
3. **Streaming Score v1** — combine recent production, minutes trend, and schedule advantage, and exclude players listed as Out in `injury_report_pro.csv`.
4. **Injury Opportunity v1** — teammates listed as Out, combined with a player's minutes trend. Minutes are not assumed to transfer one-to-one.
5. **Power BI dashboard integration**

---

## 11. Technical Debt

### Data Collection

- Add retry logic for `nba_api` requests.
- Add request throttling.
- Continue collection after individual player failures.
- Log failed player IDs.
- `get_player_game_logs.py` has `TEST_MODE = True`, so game logs cover only 10 players.
- Retire `active_players.csv` and `analyze_players.py`, then `players.csv` and `get_players.py`, in favour of `player_registry.csv` (one list of current players, with teams). Planned for its own branch.
- `get_player_registry.py` stores `DOWNLOADED_AT` on every row, so each refresh rewrites the whole file even when no roster changed. Skip saving when rosters are unchanged, or store the download time once, so Git diffs show only real roster changes.

### Consistency

- `player_recent_production.csv` uses `Player_ID`, while newer code uses `PLAYER_ID`. Standardize on `PLAYER_ID`.

### Injury Data (deferred on purpose; build when a feature needs it)

- Injury history: backfilling past reports and processing more than the latest one.
- Manual player-ID overrides for rows that can't be matched automatically.
- SQL storage (for example SQLite or DuckDB) for injury history and Power BI.

### Testing

- ~~Add automated tests for fantasy scoring calculations.~~ Done: `tests/test_fantasy_scoring.py`.
- Add validation for scoring configurations.
- Expand test coverage for player production calculations.

### Configuration

- Complete ESPN scoring configuration.
- Implement custom league scoring configuration.
- Add validation for configurable scoring dictionaries.

---

## 12. Long-Term Goals

After the initial Pick & Roll system is fully developed, the project will expand toward 9-category fantasy basketball analysis.

Potential future capabilities include:

- 9-cat category analysis
- Category-specific player strengths and weaknesses
- Z-score based player evaluation
- Punt-category analysis
- 9-cat waiver and streaming recommendations

---

## 13. Design Principles

The project prioritizes:

- **Transparency** — individual analytical components should be understandable.
- **Modularity** — features should be reusable and independently testable.
- **Separation of concerns** — collection, processing, feature engineering, and analytics remain distinct.
- **Explainability** — scoring models should be understandable before being made more sophisticated.
- **Validation** — new features should be validated before becoming inputs to downstream models.
- **Extensibility** — scoring systems and analytical features should be configurable where practical.