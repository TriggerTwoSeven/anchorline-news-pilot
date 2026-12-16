#!/usr/bin/env bash
# One-shot: prompts for each key (hidden), stores it as a GitHub Actions secret, then starts the first run.
set -e
R=TriggerTwoSeven/anchorline-news-pilot
for n in ALPACA_KEY_ID ALPACA_SECRET_KEY OPENROUTER_API_KEY MAIL_ADDRESS MAIL_APP_PASSWORD; do
  printf "%s: " "$n"; read -rs v; echo
  printf "%s" "$v" | gh secret set "$n" -R "$R"
done
gh workflow run trade -R "$R" -f command=cycle
echo "Secrets saved. First run started: https://github.com/$R/actions"
