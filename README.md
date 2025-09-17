# GitHub Actions Cache Usage Reporter

A Python script that collects and summarizes **GitHub Actions cache usage** for repositories in your **account** or **organization**.  
It uses the GitHub REST API and can output results both to the console and as a CSV file.

---

## ✨ Features

- Collects cache usage for **all repositories** you own, collaborate on, or belong to (`--user` mode).
- Collects cache usage for an **organization** with a single API call (`--org` mode).
- Shows **per-repository cache size and entry count**, sorted by size.
- Prints progress while fetching repositories and cache usage.
- Handles API **rate limiting** automatically (waits until reset).
- Optional **CSV export** for further analysis.
- Optional **HTTP request logging** for debugging.

---

## 🔑 Authentication

The script requires a **GitHub Personal Access Token** in the environment variable `GITHUB_TOKEN`.

### Fine-grained PAT (recommended)
- **Repository access**: all or selected repositories.
- **Permissions**:
  - `Actions → Read-only`.
- **Organization access**: required if using `--org`.

### Classic PAT (legacy)
- `repo` → required for private repositories.
- `read:org` → required if using `--org`.

---

## 🚀 Installation

```bash
# clone the repo or copy the script
python3 -m venv .venv
source .venv/bin/activate
pip install requests
````

Put your token in the environment:

```bash
export GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxx
```

---

## 🖥️ Usage

### User mode

Enumerates all repositories accessible by the user, then queries cache usage per repo.

```bash
python cache_usage.py --user --affiliation owner --visibility all --csv my_caches.csv
```

* `--affiliation` → owner, collaborator, organization\_member
* `--visibility` → all, public, private

### Organization mode

Faster if you want to summarize an entire organization.

```bash
python cache_usage.py --org my-org --csv org_caches.csv
```

### Verbose logging

* `-v` → INFO logs (progress messages)
* `-vv` → DEBUG logs (includes HTTP request lines if `--http-log` is set)

```bash
python cache_usage.py --user -vv --http-log
```

---

## 📊 Example output

```text
Discovering repositories via /user/repos ...
  Collected 50 repositories so far...
Discovered 120 repositories. Querying cache usage per repo ...
  [10/120] Last: my-org/service-a -> 250.32 MB (4 entries)
  [20/120] Last: my-org/service-b -> 1.20 GB (12 entries)
  ...

Repository                    Cache Size  Entries
-------------------------------------------------
my-org/big-repo                  3.45 GB      42
my-org/medium-repo               1.20 GB      12
my-org/small-repo              123.45 MB       3
-------------------------------------------------
TOTAL: 5.00 GB across 120 repositories
CSV saved: my_caches.csv
```

---

## ⚠️ Notes

* Cache usage numbers may be delayed by several minutes (API updates periodically).
* GitHub cache quota is **10 GB per repository**. Older caches are evicted automatically.
* If you hit API rate limits, the script will pause until reset.

---

## 📄 License

MIT
