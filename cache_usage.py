#!/usr/bin/env python3
"""
cache_usage_verbose.py
Collect GitHub Actions cache usage per repository with clear, live progress.

Features:
- English-only output
- Verbose INFO/DEBUG logging
- Optional HTTP request logging (--http-log) with method, URL, status, and remaining rate limit
- Visible progress for: repo discovery and per-repo usage requests
- Safe rate-limit handling (auto-sleeps until reset)
- CSV export

Requirements:
  pip install requests

Token:
  Export a Personal Access Token as GITHUB_TOKEN.
  - Classic PAT: scopes 'repo' (for private) and 'read:org' (for --org mode)
  - Fine-grained PAT: repository selection + Actions: Read-only (and org access if --org)
"""

import os
import sys
import time
import csv
import argparse
import logging
import requests
from typing import Dict, Iterable, List, Tuple

API = "https://api.github.com"
API_VERSION = "2022-11-28"

def setup_logging(verbosity: int, http_log: bool) -> None:
    """Configure root logger."""
    level = logging.WARNING
    if verbosity == 1:
        level = logging.INFO
    elif verbosity >= 2:
        level = logging.DEBUG
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-5s | %(message)s",
        datefmt="%H:%M:%S",
    )
    if http_log:
        logging.getLogger("http").setLevel(logging.DEBUG)

def headers(token: str) -> Dict[str, str]:
    h = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": "cache-usage-script/1.0",
    }
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h

def log_http(method: str, url: str, r: requests.Response, *, start_ts: float) -> None:
    dur = (time.time() - start_ts) * 1000
    rl_rem = r.headers.get("X-RateLimit-Remaining", "?")
    rl_lim = r.headers.get("X-RateLimit-Limit", "?")
    rl_rst = r.headers.get("X-RateLimit-Reset")
    extra = ""
    if rl_rst:
        try:
            extra = f", reset in {max(0, int(rl_rst) - int(time.time()))}s"
        except Exception:
            pass
    logging.debug(
        f"[HTTP] {method} {url} -> {r.status_code} in {dur:.0f}ms | "
        f"ratelimit {rl_rem}/{rl_lim}{extra}"
    )

def request(method: str, url: str, token: str, *, params=None) -> requests.Response:
    """Single HTTP request with rate-limit handling and logging."""
    start_ts = time.time()
    r = requests.request(method, url, headers=headers(token), params=params)
    log_http(method, url, r, start_ts=start_ts)

    # Handle secondary rate limit / abuse or standard limit
    if r.status_code in (403, 429):
        remaining = r.headers.get("X-RateLimit-Remaining")
        if remaining == "0":
            reset = int(r.headers.get("X-RateLimit-Reset", "0"))
            wait = max(0, reset - int(time.time())) + 1
            logging.warning(f"Rate limit reached. Sleeping {wait}s until reset...")
            time.sleep(wait)
            start_ts = time.time()
            r = requests.request(method, url, headers=headers(token), params=params)
            log_http(method, url, r, start_ts=start_ts)

    r.raise_for_status()
    return r

def paginate(url: str, token: str, params: Dict = None) -> Iterable[requests.Response]:
    """Yield pages following RFC5988 Link headers."""
    if params is None:
        params = {}
    params = {**params, "per_page": 100}
    while True:
        r = request("GET", url, token, params=params)
        yield r
        # Parse next link
        next_url = None
        link = r.headers.get("Link") or r.headers.get("link")
        if link:
            for part in link.split(","):
                if 'rel="next"' in part:
                    next_url = part[part.find("<")+1:part.find(">")]
                    break
        if not next_url:
            break
        url, params = next_url, None  # next URL already contains params

def human_bytes(n: int) -> str:
    size = float(n)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024.0:
            return f"{size:,.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} PB"

def fetch_org_usage(org: str, token: str) -> Tuple[List[Tuple[str, int, int]], int]:
    url = f"{API}/orgs/{org}/actions/cache/usage-by-repository"
    logging.info(f"Fetching cache usage by repository for org '{org}' ...")
    rows: List[Tuple[str, int, int]] = []
    total = 0
    page_idx = 0
    for r in paginate(url, token):
        page_idx += 1
        data = r.json()
        items = data.get("repository_cache_usages", [])
        logging.info(f"  Page {page_idx}: {len(items)} repositories")
        for item in items:
            full = item["full_name"]
            size = int(item.get("active_caches_size_in_bytes", 0))
            cnt = int(item.get("active_caches_count", 0))
            rows.append((full, size, cnt))
            total += size
    return rows, total

def fetch_user_usage(token: str, affiliation: str, visibility: str) -> Tuple[List[Tuple[str, int, int]], int]:
    """List repos visible to the user, then query usage per repo."""
    repo_url = f"{API}/user/repos"
    logging.info("Discovering repositories via /user/repos ...")
    repos: List[Tuple[str, str, str]] = []
    total_seen = 0
    for r in paginate(repo_url, token, params={"affiliation": affiliation, "visibility": visibility}):
        data = r.json()
        repos.extend((repo["owner"]["login"], repo["name"], repo["full_name"]) for repo in data)
        total_seen += len(data)
        logging.info(f"  Collected {total_seen} repositories so far...")

    logging.info(f"Discovered {len(repos)} repositories. Querying cache usage per repo ...")
    rows: List[Tuple[str, int, int]] = []
    total = 0

    for idx, (owner, name, full) in enumerate(repos, start=1):
        url = f"{API}/repos/{owner}/{name}/actions/cache/usage"
        try:
            r = request("GET", url, token)
            data = r.json()
            size = int(data.get("active_caches_size_in_bytes", 0))
            cnt = int(data.get("active_caches_count", 0))
            rows.append((full, size, cnt))
            total += size
            #if idx % 10 == 0 or idx == len(repos):
            if True:
                logging.info(f"  [{idx}/{len(repos)}] Last: {full} -> {human_bytes(size)} ({cnt} entries)")
        except requests.HTTPError as e:
            logging.warning(f"  [{idx}/{len(repos)}] Skipping {full}: {e}")
            rows.append((full, 0, 0))

    return rows, total

def print_table(rows: List[Tuple[str, int, int]]) -> None:
    width = max(10, *(len(r[0]) for r in rows)) if rows else 10
    print(f"\n{'Repository'.ljust(width)}  {'Cache Size'.rjust(12)}  {'Entries'.rjust(7)}")
    print("-" * (width + 24))
    for full, size, cnt in rows:
        print(f"{full.ljust(width)}  {human_bytes(size).rjust(12)}  {str(cnt).rjust(7)}")
    print("-" * (width + 24))

def main() -> None:
    ap = argparse.ArgumentParser(description="Summarize GitHub Actions cache usage per repository with visible progress.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--org", help="Organization login (faster: a single org endpoint)")
    mode.add_argument("--user", action="store_true", help="User mode: enumerate /user/repos and query each repo")
    ap.add_argument("--affiliation", default="owner,collaborator,organization_member", help="(user mode) owner,collaborator,organization_member")
    ap.add_argument("--visibility", default="all", help="(user mode) all/public/private")
    ap.add_argument("--csv", help="Path to export CSV")
    ap.add_argument("-v", "--verbose", action="count", default=0, help="Increase log verbosity (-v for INFO, -vv for DEBUG)")
    ap.add_argument("--http-log", action="store_true", help="Log each HTTP request/response line")
    args = ap.parse_args()

    setup_logging(args.verbose, args.http_log)

    token = os.getenv("GITHUB_TOKEN")
    if not token:
        logging.error("GITHUB_TOKEN environment variable is missing.")
        sys.exit(1)

    try:
        if args.org:
            rows, total = fetch_org_usage(args.org, token)
        else:
            rows, total = fetch_user_usage(token, args.affiliation, args.visibility)

        rows.sort(key=lambda x: x[1], reverse=True)
        print_table(rows)
        print(f"TOTAL: {human_bytes(total)} across {len(rows)} repositories")

        if args.csv:
            with open(args.csv, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["full_name", "active_caches_size_in_bytes", "active_caches_count"])
                for full, size, cnt in rows:
                    w.writerow([full, size, cnt])
            print(f"CSV saved: {args.csv}")
    except requests.HTTPError as e:
        logging.exception("GitHub API error")
        sys.exit(2)
    except KeyboardInterrupt:
        logging.warning("Interrupted by user.")
        sys.exit(130)

if __name__ == "__main__":
    main()
