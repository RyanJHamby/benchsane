# SPDX-License-Identifier: Apache-2.0
"""Post or update benchsane's report as one sticky comment on the pull request (the Action's comment-on-pr input).

Runs only when a workflow opts in. It never fails the job: a fork PR's read-only token, a missing
`pull-requests: write` permission, a push event or an API error each print a warning and exit 0, because the
verdict and the job's exit code come from the benchmark step, not from the comment.

The comment starts with a hidden marker naming the key (`comment-key`, default `benchsane`), so each run edits
the same comment instead of adding one, and two jobs (a matrix, say) can keep separate comments. Only a comment
written by `comment-author` (default github-actions[bot], the GITHUB_TOKEN's identity) is ever edited, so a
person who pastes the marker into their own comment can't get it overwritten.

This file lives outside the benchsane package on purpose: the package itself opens no network connections
(tests/test_offline.py), and only this opt-in step of the Action talks to the GitHub API.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

MAX_BODY = 65_000  # GitHub rejects comment bodies over 65,536 characters
MAX_PAGES = 30     # 3,000 comments is far past any PR this is meant for


def marker(key: str) -> str:
    return f"<!-- benchsane:sticky:{key} -->"


def body(report: str, key: str, run_url: str | None) -> str:
    """The comment: marker, report, and a link to the run. A report too long for a comment is cut, with a pointer."""
    tail = f"\n\n<sub>Updated by [this run]({run_url}). The job summary has the full report.</sub>\n" if run_url else "\n"
    head = marker(key) + "\n"
    room = MAX_BODY - len(head) - len(tail)
    if len(report) > room:
        cut = "\n\n_The report was cut to fit a comment; see the job summary for all of it._"
        report = report[: room - len(cut)].rsplit("\n", 1)[0] + cut
    return head + report.rstrip("\n") + tail


def find(comments: list[dict[str, Any]], key: str, author: str) -> dict[str, Any] | None:
    """The newest comment by `author` that starts with this key's marker, if any."""
    m = marker(key)
    mine = [c for c in comments if (c.get("user") or {}).get("login") == author and (c.get("body") or "").startswith(m)]
    return mine[-1] if mine else None


class Api:
    def __init__(self, url: str, token: str, timeout: float = 30):
        self.url, self.token, self.timeout = url.rstrip("/"), token, timeout

    def call(self, method: str, path: str, data: dict[str, Any] | None = None) -> Any:
        req = urllib.request.Request(self.url + path, method=method,
                                     data=None if data is None else json.dumps(data).encode(),
                                     headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                                              "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "benchsane-action",
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read() or b"null")

    def comments(self, repo: str, number: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            got = self.call("GET", f"/repos/{repo}/issues/{number}/comments?per_page=100&page={page}")
            out += got
            if len(got) < 100:
                break
        return out


def upsert(api: Api, repo: str, number: int, text: str, key: str, author: str) -> tuple[str, str]:
    """Edit this key's comment, or create it. Returns (created|updated, html_url)."""
    old = find(api.comments(repo, number), key, author)
    if old:
        return "updated", api.call("PATCH", f"/repos/{repo}/issues/comments/{old['id']}", {"body": text})["html_url"]
    return "created", api.call("POST", f"/repos/{repo}/issues/{number}/comments", {"body": text})["html_url"]


def warn(msg: str) -> int:
    print(f"::warning title=benchsane comment::{msg}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--report", required=True, help="Markdown report to post")
    p.add_argument("--key", default="benchsane", help="sticky-comment key; one comment per key per PR")
    p.add_argument("--author", default="github-actions[bot]", help="login whose comment is edited (the token's identity)")
    a = p.parse_args(argv)
    token = os.environ.get("BENCHSANE_GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    try:
        with open(os.environ.get("GITHUB_EVENT_PATH", ""), encoding="utf-8") as f:
            number = ((json.load(f).get("pull_request") or {}).get("number"))
    except (OSError, ValueError):
        number = None
    if not number:
        return warn("comment-on-pr only comments on pull_request events; skipped.")
    if not os.path.isfile(a.report) or not os.path.getsize(a.report):
        return warn("no report was written (the benchmark step stopped early), so there is nothing to post.")
    if not token or not repo:
        return warn("no token or repository in the environment; set github-token. Skipped.")
    server, run_id = os.environ.get("GITHUB_SERVER_URL", "https://github.com"), os.environ.get("GITHUB_RUN_ID")
    run_url = f"{server}/{repo}/actions/runs/{run_id}" if run_id else None
    with open(a.report, encoding="utf-8", errors="replace") as f:
        text = body(f.read(), a.key, run_url)
    api = Api(os.environ.get("GITHUB_API_URL", "https://api.github.com"), token)
    try:
        action, url = upsert(api, repo, int(number), text, a.key, a.author)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            return warn(f"GitHub refused the comment (HTTP {e.code}). The job needs `permissions: pull-requests: write`, "
                        "and a pull request from a fork gets a read-only token, so it can't be commented on. "
                        "The verdict is in the job summary either way.")
        return warn(f"GitHub API error HTTP {e.code} while commenting; the verdict is in the job summary.")
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as e:
        return warn(f"couldn't reach the GitHub API to comment ({type(e).__name__}); the verdict is in the job summary.")
    print(f"benchsane: {action} the PR comment: {url}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"comment-url={url}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
