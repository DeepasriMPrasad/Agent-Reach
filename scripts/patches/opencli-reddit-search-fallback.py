"""Reddit search fallback for OpenCLI 2.0.3 (installed by Agent Reach).

When Reddit's network-security filter blocks /by_id post hydration (HTTP 403),
return the ranked posts using the fields already on the search page that loaded
(id, title, subreddit, link, time, and votes/comments when shown) instead of
failing. Nothing else changes: no retries, no extra requests, other errors still
fail as before. Re-run after `agent-reach update`, which reinstalls OpenCLI.
Usage: python3 apply-reddit-search-fallback.py [--revert]
"""
import shutil
import sys
from pathlib import Path

D = Path.home() / ".agent-reach/tools/npm-global/lib/node_modules/@jackwener/opencli/clis/reddit"
# Backups of the original files live beside Agent Reach, never in a source checkout.
ORIG = Path.home() / ".agent-reach/patches/orig"
MARK = "/* agent-reach-patch: reddit-search-html-fallback */"

def edit(path, pairs):
    s = path.read_text()
    if MARK in s:
        return "already patched"
    for old, new in pairs:
        if s.count(old) != 1:
            sys.exit(f"{path.name}: expected code not found; OpenCLI changed, patch not applied")
        s = s.replace(old, new)
    ORIG.mkdir(parents=True, exist_ok=True)
    if not (ORIG / path.name).exists():
        shutil.copy2(path, ORIG / path.name)
    path.write_text(MARK + "\n" + s)
    return "patched"

WS = [
("    const seenIds = new Set();\n",
 "    const seenIds = new Set();\n"
 "    // Fields visible on the search page, used only if /by_id hydration is blocked.\n"
 "    const htmlRows = new Map();\n"
 "    const count = (re, text) => { const m = text.match(re); if (!m) return 0; const n = parseFloat(m[1].replace(/,/g, '')); return Math.round(/k/i.test(m[1]) ? n * 1000 : n); };\n"),
("            const id = [...unitIds][0];\n",
 "            const id = [...unitIds][0];\n"
 "            if (!htmlRows.has(id)) {\n"
 "                let ctx = {};\n"
 "                try { ctx = JSON.parse(unit.querySelector('search-telemetry-tracker[data-faceplate-tracking-context]').getAttribute('data-faceplate-tracking-context')) || {}; } catch { ctx = {}; }\n"
 "                const link = unit.querySelector('a[data-testid=\"post-title\"][href], a[href*=\"/comments/\"]');\n"
 "                let permalink = link ? link.getAttribute('href') || '' : '';\n"
 "                try { permalink = new URL(permalink, origin).origin === origin ? new URL(permalink, origin).pathname : ''; } catch { permalink = ''; }\n"
 "                const ts = unit.querySelector('faceplate-timeago[ts]')?.getAttribute('ts') || unit.querySelector('time[datetime]')?.getAttribute('datetime') || '';\n"
 "                const created = ts ? Math.floor(Date.parse(ts) / 1000) || 0 : 0;\n"
 "                let text = (unit.textContent || '').replace(/\\s+/g, ' ');\n"
 "                for (const num of unit.querySelectorAll('faceplate-number[number]')) {\n"
 "                    const after = (num.parentElement?.textContent || '').replace(/\\s+/g, ' ');\n"
 "                    const kind = /comment/i.test(after) ? 'comments' : /vote/i.test(after) ? 'votes' : '';\n"
 "                    if (kind) text += ' ' + num.getAttribute('number') + ' ' + kind;\n"
 "                }\n"
 "                const sub = typeof ctx.subreddit?.name === 'string' ? ctx.subreddit.name : '';\n"
 "                htmlRows.set(id, { kind: 't3', data: {\n"
 "                    id: id.slice(3), name: id,\n"
 "                    title: (typeof ctx.post?.title === 'string' && ctx.post.title) || (link?.textContent || '').trim(),\n"
 "                    subreddit: sub, subreddit_name_prefixed: sub ? 'r/' + sub : '',\n"
 "                    author: '', permalink, created_utc: created,\n"
 "                    score: count(/([\\d.,]+[kK]?)\\s+votes?\\b/, text),\n"
 "                    num_comments: count(/([\\d.,]+[kK]?)\\s+comments?\\b/, text),\n"
 "                } });\n"
 "            }\n"),
("        if (result.kind !== 'ok') return result;\n",
 "        if (result.kind === 'fetch-failed' && result.failure?.reason === 'blocked') {\n"
 "            const rows = ids.map(id => htmlRows.get(id)).filter(row => row && row.data.title && row.data.permalink);\n"
 "            if (!rows.length) return result;\n"
 "            return { kind: 'ok', rows, missing: ids.length - rows.length, capped: Boolean(next && ids.length < limit), htmlOnly: true };\n"
 "        }\n"
 "        if (result.kind !== 'ok') return result;\n"),
]
SEARCH = [
("        if (result.capped) log.warn(",
 "        if (result.htmlOnly) log.warn('Reddit blocked post details (/by_id); results use only the search page fields: no author or body text.');\n"
 "        if (result.capped) log.warn("),
]

if "--revert" in sys.argv:
    for name in ("web-search.js", "search.js"):
        if (ORIG / name).exists():
            shutil.copy2(ORIG / name, D / name)
            print(name, "restored")
    sys.exit(0)
print("web-search.js:", edit(D / "web-search.js", WS))
print("search.js:", edit(D / "search.js", SEARCH))
