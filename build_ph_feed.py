build_ph_feed.pyname: Build Product Hunt Feed

on:
  schedule:
    - cron: '0 */1 * * *'   # hourly
  workflow_dispatch:

permissions:
  contents: write

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with:
          token: ${{ secrets.GITHUB_TOKEN }}
          fetch-depth: 0

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.12'

      - name: Build feed
        run: python build_ph_feed.py

      - name: Commit feed if changed
        run: |
          git config user.name "feed-bot"
          git config user.email "action@github.com"
          git add feed.xml
          git diff --cached --quiet && echo "NO_CHANGES" || git commit -m "feed update $(date -u +%FT%TZ)"
          git push
