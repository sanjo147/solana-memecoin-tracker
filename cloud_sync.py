"""Send the newest AI brief to the GitHub Pages copy of the website (the phone site).

The brief is written to `latest-brief.json` on the repo's `briefs` branch, then the Pages workflow
is started in "brief" mode, which republishes the site with it (about a minute, no market re-run).
Uses the GitHub CLI (`gh`) and its saved sign-in; nothing is stored in this project.

    python cloud_sync.py     # send the newest saved brief again
"""

from __future__ import annotations

import base64
import json
import subprocess
import sys

import config
import storage

FILE = "latest-brief.json"


def _gh(*args: str, body: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["gh", *args], input=json.dumps(body) if body is not None else None,
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


def _api(path: str, method: str = "GET", body: dict | None = None) -> tuple[bool, dict]:
    args = ["api", "-X", method, path]
    if body is not None:
        args += ["--input", "-"]
    r = _gh(*args, body=body)
    try:
        data = json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError:
        data = {}
    return r.returncode == 0, data


def push_brief(brief: dict) -> str:
    """Upload one brief ({key, created_at, html}) and start a site rebuild. Returns a status line."""
    repo, branch = config.GITHUB_REPO, config.BRIEF_BRANCH
    if not repo:
        return "Phone site: not set up (GITHUB_REPO is empty in config.py)."
    try:
        ok, _ = _api(f"repos/{repo}/git/ref/heads/{branch}")
        if not ok:  # first run: create the branch from main
            ok, main = _api(f"repos/{repo}/git/ref/heads/main")
            if not ok:
                return "Phone site: couldn't reach GitHub (check `gh auth status` and the network)."
            ok, _ = _api(f"repos/{repo}/git/refs", "POST",
                         {"ref": f"refs/heads/{branch}", "sha": main["object"]["sha"]})
            if not ok:
                return f"Phone site: couldn't create the '{branch}' branch on GitHub."

        ok, existing = _api(f"repos/{repo}/contents/{FILE}?ref={branch}")
        payload = {"key": brief["key"], "created_at": brief["created_at"], "html": brief["html"]}
        body = {
            "message": f"AI brief for {brief['key']}",
            "content": base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if ok and existing.get("sha"):
            body["sha"] = existing["sha"]
        ok, _ = _api(f"repos/{repo}/contents/{FILE}", "PUT", body)
        if not ok:
            return "Phone site: GitHub refused the upload (check `gh auth status`)."

        r = _gh("workflow", "run", config.PAGES_WORKFLOW, "--repo", repo, "--ref", "main", "-f", "mode=brief")
        if r.returncode != 0:
            return "Phone site: brief uploaded; it appears with the next hourly cloud run."
        return "Phone site: brief uploaded; it shows there in about a minute."
    except FileNotFoundError:
        return "Phone site: GitHub CLI (gh) isn't installed, so the brief stays on this PC."
    except subprocess.TimeoutExpired:
        return "Phone site: GitHub didn't answer in time; the brief stays on this PC for now."


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    brief = storage.latest_report("ai")
    if not brief:
        print("No AI brief saved yet.")
        return 1
    print(push_brief(brief))
    return 0


if __name__ == "__main__":
    sys.exit(main())
