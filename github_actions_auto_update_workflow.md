name: Update TOTO Jackpot

on:
  # Runs every Mon & Thu at 12:30 UTC (8:30 PM SGT), ~2 hrs after the 6:30 PM draw
  schedule:
    - cron: "30 12 * * 1,4"
  # Allows manual one-click test runs from the GitHub Actions tab
  workflow_dispatch:

permissions:
  contents: write

jobs:
  scrape-and-commit:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install dependencies
        run: pip install requests beautifulsoup4

      - name: Run TOTO scraper
        run: python scripts/scrape_toto.py

      - name: Commit & push updated data.json
        run: |
          if [ -n "$(git status --porcelain data.json)" ]; then
            git config user.name "github-actions[bot]"
            git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
            git add data.json
            git commit -m "chore: update live TOTO jackpot"
            git push
          else
            echo "No changes to data.json."
          fi