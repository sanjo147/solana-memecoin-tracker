"""Command-line access to the agent's data tools (used by the Claude-app scheduled task).

    python lookup.py rugcheck <mint>
    python lookup.py detail   <mint>
    python lookup.py history  <mint>
    python lookup.py newpools
    python lookup.py search   <text>
"""

import json
import sys

import data_sources as ds
import storage

COMMANDS = {
    "rugcheck": ds.rugcheck_report,
    "detail": ds.token_detail,
    "history": storage.history,
    "newpools": ds.new_pools,
    "search": ds.search,
}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    fn = COMMANDS[sys.argv[1]]
    result = fn(*sys.argv[2:3]) if sys.argv[1] != "newpools" else fn()
    print(json.dumps(result, indent=1, default=str))
