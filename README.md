# Pandas Pick & Roll
### An NBA Fantasy Streaming Assistant

Pandas Pick & Roll is a fantasy basketball analytics project built with **Python, pandas, and Power BI**.

The project analyzes NBA schedule data and recent player performance to help fantasy basketball managers identify potential **waiver-wire pickups and streaming opportunities**.

## Goal

Build a data-driven fantasy basketball decision system that combines:

- NBA schedule analysis
- Recent player performance
- Fantasy production
- Minutes trends
- Injury-related opportunity

The long-term goal is to combine these factors into a **Streaming Score** that can be used to identify and compare potential fantasy streaming options.

## Technology

- **Python** — Data collection, processing, and analytics
- **pandas** — Data manipulation and feature engineering
- **nba_api** — NBA data collection
- **nbainjuries** — Official NBA injury reports (published as PDFs)
- **Java** — Needed by nbainjuries to read the injury report PDFs
- **pytest** — Automated tests
- **Power BI** — Planned visualization and dashboard
- **Git / GitHub** — Version control and project management

## Getting Started

1. Use **Python 3.12** and create a virtual environment in the project folder.
2. Install the dependencies:

   ```text
   pip install -r requirements.txt
   ```

   To run the tests as well, install `requirements-dev.txt` instead.

3. Install **Java 8 or newer**. It is only needed to download injury reports; everything else, including the tests, runs without it.
4. Run scripts from the project root with `python -m`, for example:

   ```text
   python -m scripts.data_processing.process_injury_report
   ```

   `python` here means the project's virtual environment. PyCharm's Terminal usually activates it automatically. If `python` isn't found, or opens the Microsoft Store, use its full path instead:

   ```text
   .venv\Scripts\python.exe -m scripts.data_processing.process_injury_report
   ```

The full list of scripts and the order to run them in is in [`DEVELOPMENT.md`](DEVELOPMENT.md).

## Project Architecture

The project is organized into several stages:

**Data Collection → Raw Data → Data Processing → Feature Engineering → Fantasy Analytics → Streaming Score → Power BI Dashboard**

This separation allows raw NBA data to be collected independently from the analytics and scoring logic built on top of it.

## Current Features

### NBA Schedule Analytics

The schedule analytics pipeline currently supports:

- NBA team game-log collection
- Fantasy-week organization
- Games played per team
- Team rest-day analysis
- Back-to-back detection
- Weekly rest summaries
- Schedule advantage scoring

The Schedule Advantage model currently considers:

- **Game volume**
- **Rest advantage**
- **Back-to-back penalties**

The resulting schedule analytics are stored in processed datasets for use by downstream fantasy analysis.

### Recent Player Production

The player production pipeline collects and processes NBA player game logs and calculates recent performance metrics.

Current metrics include:

- Points per game (PPG)
- Rebounds per game (RPG)
- Assists per game (APG)
- Minutes per game (MPG)
- Fantasy points per game

Performance is analyzed across:

- **Last 5 games**
- **Last 10 games**

The pipeline also records the number of games included in each sample.

### Configurable Fantasy Scoring

Fantasy scoring is separated from the analytics logic through a configurable scoring system.

The current configuration supports **Yahoo Fantasy scoring**, including per-game fantasy point calculations.

The architecture is designed to support additional scoring systems, such as:

- ESPN
- Custom league scoring
- Other fantasy formats

### Minutes Trend

The player production pipeline also calculates a short-term **Minutes Trend**:

`Last 5 Games Average MPG − Last 10 Games Average MPG`

A positive value indicates that a player's recent average minutes are higher than their longer-term average, while a negative value indicates a decrease.

A complete 10-game sample is required for the trend to be considered valid.

### Injury Data Layer

The injury data layer turns the NBA's official injury report into a clean table that can be joined to the rest of the project.

It saves each report exactly as published, then links every listed player to their NBA `PLAYER_ID` and team abbreviation. When a player can't be identified with certainty (for example, after a trade), the row is flagged instead of guessed.

This layer provides the **input** for the planned Injury Opportunity analysis: it answers *who is injured, and on which team*, but does not score opportunity yet.

## Data Outputs

Key processed datasets currently include:

- `weekly_schedule.csv`
- `weekly_rest_summary.csv`
- `schedule_advantage.csv`
- `player_recent_production.csv`
- `player_registry.csv` — current-season players and their teams
- `injury_report_pro.csv` — the latest injury report, matched to player IDs (kept locally, not in Git)

These datasets form the foundation for the project's downstream fantasy decision models.

## Project Status

### Completed

- ✅ NBA player data pipeline
- ✅ Historical NBA schedule pipeline
- ✅ Weekly schedule analysis
- ✅ Team rest and back-to-back analysis
- ✅ Schedule Advantage scoring model
- ✅ Recent player production analysis
- ✅ Last 5 / Last 10 performance analysis
- ✅ Configurable fantasy scoring framework
- ✅ Yahoo fantasy scoring
- ✅ Recent fantasy production
- ✅ Minutes Trend feature
- ✅ Injury Data Layer (latest injury report, matched to player IDs)
- ✅ Automated test suite

### Planned

- ⏳ Full-league player data (game logs currently cover a small test sample)
- ⏳ Team information on player production, to connect players to schedule advantage
- ⏳ Streaming Score v1: production, minutes trend, schedule advantage, and injury availability
- ⏳ Injury Opportunity analysis
- ⏳ Additional fantasy scoring configurations
- ⏳ Power BI dashboard

## Development

Development practices, project architecture details, technical debt, and the current development roadmap are documented in [`DEVELOPMENT.md`](DEVELOPMENT.md).

GitHub branches and pull requests are used to develop and review individual features before they are merged into `main`.