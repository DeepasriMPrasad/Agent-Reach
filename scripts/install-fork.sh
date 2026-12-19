#!/bin/bash
# Install or restore this fork of Agent Reach on macOS/Linux, ready for every Claude Code session.
# Run from anywhere:  bash <clone>/scripts/install-fork.sh [git-ref]   (default ref: main)
# Safe to re-run, e.g. after `agent-reach update`, which reinstalls the upstream release.
# Never asks for or stores keys or logins; those stay with the user.
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
REF="${1:-main}"
SOURCE="git+https://github.com/DeepasriMPrasad/Agent-Reach@${REF}"
export PATH="$HOME/.local/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
    echo "uv is missing. Install it first (see docs/install.md), then run this again." >&2
    exit 1
fi

echo "1/5 Installing Agent Reach from ${SOURCE}"
uv tool install --force "$SOURCE"

echo "2/5 Refreshing tools and the agent skill (English)"
AGENT_REACH_LANG=en agent-reach update --sync-only >/dev/null

echo "3/5 Re-applying the OpenCLI Reddit search fallback"
if [ -d "$HOME/.agent-reach/tools/npm-global/lib/node_modules/@jackwener/opencli" ]; then
    /usr/bin/env python3 -I "$REPO_ROOT/scripts/patches/opencli-reddit-search-fallback.py" \
        || echo "   skipped: OpenCLI changed; Reddit search still works without the patch"
else
    echo "   skipped: OpenCLI not installed yet (run 'agent-reach add reddit', then this script again)"
fi

echo "4/5 Making 'agent-reach' visible to non-interactive shells"
LINKED=""
for dir in /opt/homebrew/bin /usr/local/bin; do
    if [ -d "$dir" ] && [ -w "$dir" ]; then
        if [ -e "$dir/agent-reach" ] && [ ! -L "$dir/agent-reach" ]; then
            echo "   left alone: $dir/agent-reach is a real file, not our link"
        else
            ln -sfn "$HOME/.local/bin/agent-reach" "$dir/agent-reach"
            LINKED="$dir/agent-reach"
        fi
        break
    fi
done
echo "   ${LINKED:-no writable folder on the default PATH; sessions will need ~/.local/bin on PATH}"

echo "5/5 Installing the local-setup skill for Claude Code"
mkdir -p "$HOME/.claude/skills/agent-reach-local-setup"
cp "$REPO_ROOT/claude-skills/agent-reach-local-setup/SKILL.md" "$HOME/.claude/skills/agent-reach-local-setup/SKILL.md"

agent-reach version
echo "Done. Optional keys (you type them): agent-reach configure firecrawl-key"
