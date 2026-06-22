#!/usr/bin/env sh
# Publish this repository to GitHub as a PUBLIC repo, idempotently.
#
# It reads a token from ~/.config/gh_push_token, creates EdgeF-4/shopify-market-pipeline
# through the GitHub API only if it does not already exist, points origin at it,
# and pushes main. Running it again is safe: the create step is skipped if the
# repo already exists, and the push simply syncs.
#
# The token is used only for the push URL and is not written into .git/config.
set -e

OWNER="EdgeF-4"
REPO="shopify-market-pipeline"
TOKEN_FILE="$HOME/.config/gh_push_token"
API="https://api.github.com"

if [ ! -f "$TOKEN_FILE" ]; then
  echo "token file not found: $TOKEN_FILE" >&2
  exit 1
fi
TOKEN=$(tr -d ' \t\r\n' < "$TOKEN_FILE")
if [ -z "$TOKEN" ]; then
  echo "token file is empty: $TOKEN_FILE" >&2
  exit 1
fi

# Create the repo only if it does not already exist.
status=$(curl -s -o /dev/null -w "%{http_code}" \
  -H "Authorization: token $TOKEN" -H "Accept: application/vnd.github+json" \
  "$API/repos/$OWNER/$REPO")
if [ "$status" = "200" ]; then
  echo "repo $OWNER/$REPO already exists, skipping create"
elif [ "$status" = "404" ]; then
  echo "creating public repo $OWNER/$REPO"
  curl -s -o /dev/null -w "create -> HTTP %{http_code}\n" \
    -X POST -H "Authorization: token $TOKEN" -H "Accept: application/vnd.github+json" \
    "$API/user/repos" \
    -d "{\"name\":\"$REPO\",\"private\":false,\"description\":\"Multi-market Shopify data pipeline: raw staging, idempotent modeled upserts per market, a read API, and a dashboard.\"}"
else
  echo "unexpected status checking repo existence: HTTP $status" >&2
  exit 1
fi

# Point origin at the clean (tokenless) URL, idempotently.
CLEAN_URL="https://github.com/$OWNER/$REPO.git"
if git remote | grep -qx origin; then
  git remote set-url origin "$CLEAN_URL"
else
  git remote add origin "$CLEAN_URL"
fi

# Push main using an ephemeral authenticated URL so the token is not stored.
git push "https://$TOKEN@github.com/$OWNER/$REPO.git" main

echo "published: https://github.com/$OWNER/$REPO"
