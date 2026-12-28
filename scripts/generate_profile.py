# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx", "polars"]
# ///

"""Generate light and dark SVG profile cards (treemap, language evolution,
and coding rhythm heatmap) from the GitHub GraphQL API.

Uses GITHUB_TOKEN (or `gh auth token` locally). When the token includes
private repo access, private repos are included with anonymized names
unless SHOW_PRIVATE_NAMES=1 is set.
"""

from __future__ import annotations

import base64
import calendar
import datetime as dt
import html
import os
import subprocess
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import polars as pl

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "profile"
USERNAME = os.environ.get("GITHUB_USER", "Harry2687")
LOCAL_TZ = ZoneInfo(os.environ.get("PROFILE_TZ", "Australia/Perth"))
SHOW_PRIVATE_NAMES = os.environ.get("SHOW_PRIVATE_NAMES", "0") == "1"


def parse_tz_schedule(raw: str) -> list[tuple[dt.date, ZoneInfo]]:
    rules = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        date_str, tz_name = item.split(":", 1)
        rules.append(
            (dt.date.fromisoformat(date_str.strip()), ZoneInfo(tz_name.strip()))
        )
    return sorted(rules, key=lambda r: r[0])


TZ_SCHEDULE = parse_tz_schedule(
    os.environ.get("PROFILE_TZ_SCHEDULE", "2026-10-17:Australia/Sydney")
)


def to_local_time(ts: dt.datetime) -> dt.datetime:
    tz = LOCAL_TZ
    for start_date, rule_tz in TZ_SCHEDULE:
        if ts.astimezone(rule_tz).date() >= start_date:
            tz = rule_tz
    return ts.astimezone(tz)


EXCLUDE_LANGS = {
    "HTML",
    "CSS",
    "SCSS",
    "Less",
    "Makefile",
    "Dockerfile",
    "Shell",
    "TeX",
    "Typst",
    "Nix",
    "Astro",
    "PLpgSQL",
    "Markdown",
    "JSON",
    "YAML",
    "TOML",
}

EXT_LANG_MAP = {
    ".py": "Python",
    ".pyi": "Python",
    ".pyw": "Python",
    ".ipynb": "Jupyter Notebook",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".c": "C",
    ".h": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".cxx": "C++",
    ".hh": "C++",
    ".hpp": "C++",
    ".hxx": "C++",
    ".r": "R",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".swift": "Swift",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".lua": "Lua",
    ".zig": "Zig",
    ".sql": "SQL",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".dart": "Dart",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".hs": "Haskell",
    ".scala": "Scala",
    ".jl": "Julia",
    ".pl": "Perl",
    ".pm": "Perl",
}


def detect_lang(path: str, repo_langs: set[str]) -> str | None:
    ext = Path(path).suffix.lower()
    lang = EXT_LANG_MAP.get(ext)
    if ext == ".h" and "C++" in repo_langs and "C" not in repo_langs:
        lang = "C++"
    if lang and lang not in EXCLUDE_LANGS:
        return lang
    return None


FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"

THEMES = {
    "light": {
        "bg": "#ffffff",
        "surface": "#f6f8fa",
        "border": "#d0d7de",
        "border_subtle": "#eaeef2",
        "text": "#1f2328",
        "muted": "#656d76",
        "subtle": "#8c959f",
        "accent": "#0969da",
        "bar_muted": "#d0d7de",
        "heat": ["#eff2f5", "#b6e3ff", "#54aeff", "#0969da", "#0550ae", "#0a3069"],
        "lang_colors": {
            "Python": "#3572A5",
            "Go": "#00ADD8",
            "TypeScript": "#3178c6",
            "Rust": "#dea584",
            "C": "#555555",
            "R": "#198CE7",
            "JavaScript": "#f1e05a",
            "Other": "#8c959f",
        },
    },
    "dark": {
        "bg": "#0d1117",
        "surface": "#161b22",
        "border": "#30363d",
        "border_subtle": "#21262d",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "subtle": "#6e7681",
        "accent": "#58a6ff",
        "bar_muted": "#30363d",
        "heat": ["#161b22", "#0c2d6b", "#1158c7", "#1f6feb", "#58a6ff", "#a5d6ff"],
        "lang_colors": {
            "Python": "#3572A5",
            "Go": "#00ADD8",
            "TypeScript": "#3178c6",
            "Rust": "#dea584",
            "C": "#555555",
            "R": "#198CE7",
            "JavaScript": "#f1e05a",
            "Other": "#6e7681",
        },
    },
}


def get_token() -> str:
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    res = subprocess.run(
        ["gh", "auth", "token"], check=True, capture_output=True, text=True
    )
    return res.stdout.strip()


def month_windows(today: dt.date | None = None) -> list[tuple[str, str, str]]:
    today = today or dt.date.today()
    windows = []
    for offset in range(11, -1, -1):
        year = today.year
        month = today.month - offset
        while month <= 0:
            month += 12
            year -= 1
        last_day = calendar.monthrange(year, month)[1]
        start = dt.date(year, month, 1)
        end = min(dt.date(year, month, last_day), today)
        windows.append(
            (
                start.strftime("%b"),
                f"{start.isoformat()}T00:00:00Z",
                f"{end.isoformat()}T23:59:59Z",
            )
        )
    return windows


def graphql(client: httpx.Client, token: str, query: str) -> dict:
    resp = client.post(
        "https://api.github.com/graphql",
        headers={"Authorization": f"Bearer {token}"},
        json={"query": query},
        timeout=45.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    if "errors" in payload:
        raise RuntimeError(f"GraphQL errors: {payload['errors']}")
    return payload["data"]


def core_lang_weights(edges: list[dict], primary: str | None) -> dict[str, float]:
    filtered = [
        (e["node"]["name"], float(e["size"]))
        for e in edges
        if e["node"]["name"] not in EXCLUDE_LANGS and e["size"] > 0
    ]
    if not filtered:
        if primary and primary not in EXCLUDE_LANGS:
            return {primary: 1.0}
        return {}
    total = sum(sz for _, sz in filtered)
    return {name: sz / total for name, sz in filtered}


def fetch_commit_history(
    client: httpx.Client,
    token: str,
    full_name: str,
    user_id: str,
    since_iso: str,
    until_iso: str,
) -> list[tuple[str, dt.datetime]]:
    owner, name = full_name.split("/", 1)
    cursor: str | None = None
    out: list[tuple[str, dt.datetime]] = []
    while True:
        after_clause = f', after: "{cursor}"' if cursor else ""
        q = f"""query {{
  repository(owner: "{owner}", name: "{name}") {{
    defaultBranchRef {{
      target {{
        ... on Commit {{
          history(first: 100, since: "{since_iso}", until: "{until_iso}", author: {{id: "{user_id}"}}{after_clause}) {{
            pageInfo {{ hasNextPage endCursor }}
            nodes {{ oid committedDate }}
          }}
        }}
      }}
    }}
  }}
}}"""
        data = graphql(client, token, q)
        branch = (data.get("repository") or {}).get("defaultBranchRef")
        if not branch:
            break
        hist = (branch.get("target") or {}).get("history")
        if not hist:
            break
        for node in hist["nodes"]:
            out.append((node["oid"], dt.datetime.fromisoformat(node["committedDate"])))
        if not hist["pageInfo"]["hasNextPage"]:
            break
        cursor = hist["pageInfo"]["endCursor"]
    return out


def fetch_commit_lang_weights(
    full_name: str,
    shas: list[str],
    is_private: bool,
    token: str | None,
    repo_langs: set[str],
) -> dict[str, dict[str, float]] | None:
    """Compute per-commit language weights from changed files via a blobless clone."""
    if not shas:
        return {}
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    # Send auth only for private repos; Actions GITHUB_TOKEN rejects other public repos.
    if is_private and token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.https://github.com/.extraheader"
        env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: basic {basic}"

    url = f"https://github.com/{full_name}.git"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            repo_dir = Path(tmp) / "repo.git"
            clone = subprocess.run(
                [
                    "git",
                    "clone",
                    "--bare",
                    "--filter=blob:none",
                    "--no-tags",
                    "--single-branch",
                    url,
                    str(repo_dir),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
            if clone.returncode != 0:
                err = (
                    clone.stderr.strip().splitlines()[-1]
                    if clone.stderr.strip()
                    else "unknown error"
                )
                print(f"Falling back to repo weights for {full_name}: {err}")
                return None

            log = subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo_dir),
                    "-c",
                    "core.quotepath=false",
                    "log",
                    "--no-walk",
                    "--no-merges",
                    "--stdin",
                    "--root",
                    "--name-only",
                    "--diff-filter=ACMR",
                    "--format=COMMIT:%H",
                ],
                input="\n".join(shas) + "\n",
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            if log.returncode != 0:
                err = (
                    log.stderr.strip().splitlines()[-1]
                    if log.stderr.strip()
                    else "unknown error"
                )
                print(f"Falling back to repo weights for {full_name}: {err}")
                return None
    except (subprocess.TimeoutExpired, OSError) as exc:
        print(f"Falling back to repo weights for {full_name}: {exc}")
        return None

    counts_by_sha: dict[str, dict[str, float]] = {}
    cur_sha: str | None = None
    for line in log.stdout.splitlines():
        if line.startswith("COMMIT:"):
            cur_sha = line[7:].strip()
            counts_by_sha[cur_sha] = {}
        elif line and cur_sha is not None:
            lang = detect_lang(line, repo_langs)
            if lang:
                counts_by_sha[cur_sha][lang] = (
                    counts_by_sha[cur_sha].get(lang, 0.0) + 1.0
                )

    weights_by_sha: dict[str, dict[str, float]] = {}
    for sha, counts in counts_by_sha.items():
        total = sum(counts.values())
        if total > 0:
            weights_by_sha[sha] = {lang: c / total for lang, c in counts.items()}
    return weights_by_sha


def fetch_private_repos(
    client: httpx.Client,
    token: str,
    user_id: str,
    windows: list[tuple[str, str, str]],
) -> tuple[list[dict], dict[str, list[int]]]:
    """Fetch active private repos when the token permits; return empty otherwise."""
    since_iso = windows[0][1]
    try:
        priv_meta_q = f"""query {{
  viewer {{
    repositories(first: 50, privacy: PRIVATE, orderBy: {{field: PUSHED_AT, direction: DESC}}) {{
      nodes {{
        nameWithOwner
        primaryLanguage {{ name }}
        languages(first: 10, orderBy: {{field: SIZE, direction: DESC}}) {{
          edges {{ size node {{ name }} }}
        }}
        defaultBranchRef {{
          target {{
            ... on Commit {{
              history(first: 1, since: "{since_iso}") {{ totalCount }}
            }}
          }}
        }}
      }}
    }}
  }}
}}"""
        priv_nodes = graphql(client, token, priv_meta_q)["viewer"]["repositories"][
            "nodes"
        ]
    except (httpx.HTTPError, RuntimeError, KeyError, TypeError) as exc:
        print(f"Skipping private repos (token lacks access): {exc}")
        return [], {}

    active_priv = [
        r
        for r in priv_nodes
        if (r.get("defaultBranchRef") or {})
        .get("target", {})
        .get("history", {})
        .get("totalCount", 0)
        > 0
    ]
    if not active_priv:
        return [], {}

    r_aliases = []
    for r_idx, repo in enumerate(active_priv):
        owner, name = repo["nameWithOwner"].split("/", 1)
        h_aliases = [
            f'm{m_idx}: history(first: 1, since: "{ms}", until: "{mu}", author: {{id: "{user_id}"}}) {{ totalCount }}'
            for m_idx, (_, ms, mu) in enumerate(windows)
        ]
        r_aliases.append(
            f'r{r_idx}: repository(owner: "{owner}", name: "{name}") {{ defaultBranchRef {{ target {{ ... on Commit {{ {" ".join(h_aliases)} }} }} }} }}'
        )
    p_hist = graphql(client, token, f"query {{{' '.join(r_aliases)}}}")
    counts_by_repo: dict[str, list[int]] = {}
    for r_idx, repo in enumerate(active_priv):
        tgt = (p_hist[f"r{r_idx}"].get("defaultBranchRef") or {}).get("target", {})
        counts_by_repo[repo["nameWithOwner"]] = [
            tgt.get(f"m{m_idx}", {}).get("totalCount", 0)
            for m_idx in range(len(windows))
        ]
    return active_priv, counts_by_repo


def fetch_data(public_token: str, private_token: str | None = None) -> dict:
    private_token = private_token or public_token
    windows = month_windows()
    month_labels = [w[0] for w in windows]
    since_iso, until_iso = windows[0][1], windows[-1][2]

    aliases = [
        f"""
    m{i}: contributionsCollection(from: "{ms}", to: "{mu}") {{
      commitContributionsByRepository(maxRepositories: 40) {{
        repository {{
          nameWithOwner
          isPrivate
          primaryLanguage {{ name }}
          languages(first: 10, orderBy: {{field: SIZE, direction: DESC}}) {{
            edges {{ size node {{ name }} }}
          }}
        }}
        contributions {{ totalCount }}
      }}
      pullRequestContributionsByRepository(maxRepositories: 40) {{
        repository {{
          nameWithOwner
          isPrivate
          primaryLanguage {{ name }}
        }}
        contributions {{ totalCount }}
      }}
    }}"""
        for i, (_, ms, mu) in enumerate(windows)
    ]

    pub_query = f"""query {{
  user(login: "{USERNAME}") {{
    id
    contributionsCollection(from: "{since_iso}", to: "{until_iso}") {{
      totalPullRequestContributions
    }}
    {"".join(aliases)}
  }}
}}"""

    with httpx.Client() as client:
        user_data = graphql(client, public_token, pub_query)["user"]
        user_id = user_data["id"]
        total_prs = int(
            user_data["contributionsCollection"]["totalPullRequestContributions"]
        )

        active_priv, priv_monthly = fetch_private_repos(
            client, private_token, user_id, windows
        )

        lang_rows: list[dict] = []
        repo_totals: dict[str, dict] = {}
        repo_lang_weights: dict[str, dict[str, float]] = {}
        repo_all_langs: dict[str, set[str]] = {}
        month_index_by_ym = {
            (int(ms[:4]), int(ms[5:7])): i for i, (_, ms, _) in enumerate(windows)
        }

        def record_repo(
            full_name: str,
            is_private: bool,
            primary: str | None,
            lang_edges: list[dict],
            commits: int = 0,
            prs: int = 0,
            m_idx: int = 0,
        ) -> None:
            if full_name not in repo_totals:
                short = (
                    full_name.split("/", 1)[1]
                    if full_name.startswith(f"{USERNAME}/")
                    else full_name
                )
                display = short if (not is_private or SHOW_PRIVATE_NAMES) else "private"
                repo_totals[full_name] = {
                    "key": full_name,
                    "repo": display,
                    "priv_lang": primary or "docs",
                    "is_private": is_private,
                    "is_external": (not is_private)
                    and not full_name.startswith(f"{USERNAME}/"),
                    "language": (
                        primary
                        if (primary and primary not in EXCLUDE_LANGS)
                        else "Other"
                    ),
                    "commits": 0,
                    "prs": 0,
                }
            if lang_edges or full_name not in repo_lang_weights:
                weights = core_lang_weights(lang_edges, primary)
                if weights or full_name not in repo_lang_weights:
                    repo_lang_weights[full_name] = weights
            if lang_edges:
                repo_all_langs.setdefault(full_name, set()).update(
                    e["node"]["name"] for e in lang_edges if e["size"] > 0
                )
            repo_totals[full_name]["commits"] += commits
            repo_totals[full_name]["prs"] += prs

        for m_idx in range(len(windows)):
            m_obj = user_data[f"m{m_idx}"]
            for entry in m_obj["commitContributionsByRepository"]:
                repo = entry["repository"]
                if repo["isPrivate"]:
                    continue
                record_repo(
                    repo["nameWithOwner"],
                    False,
                    (repo["primaryLanguage"] or {}).get("name"),
                    repo["languages"]["edges"],
                    commits=entry["contributions"]["totalCount"],
                    m_idx=m_idx,
                )
            for entry in m_obj["pullRequestContributionsByRepository"]:
                repo = entry["repository"]
                if repo["isPrivate"]:
                    continue
                record_repo(
                    repo["nameWithOwner"],
                    False,
                    (repo["primaryLanguage"] or {}).get("name"),
                    [],
                    prs=entry["contributions"]["totalCount"],
                    m_idx=m_idx,
                )

        for repo in active_priv:
            for m_idx, cnt in enumerate(priv_monthly[repo["nameWithOwner"]]):
                if cnt > 0:
                    record_repo(
                        repo["nameWithOwner"],
                        True,
                        (repo["primaryLanguage"] or {}).get("name"),
                        repo["languages"]["edges"],
                        commits=cnt,
                        m_idx=m_idx,
                    )

        # Use default-branch history as the single commit source across all cards.
        all_timestamps: list[dt.datetime] = []
        fallback_repos = 0
        for full_name, info in repo_totals.items():
            if info["commits"] <= 0:
                continue
            repo_token = private_token if info["is_private"] else public_token
            try:
                repo_commits = fetch_commit_history(
                    client, repo_token, full_name, user_id, since_iso, until_iso
                )
                all_timestamps.extend(ts for _, ts in repo_commits)
                info["commits"] = len(repo_commits)
                shas = [sha for sha, _ in repo_commits]
                commit_weights = fetch_commit_lang_weights(
                    full_name,
                    shas,
                    info["is_private"],
                    private_token if info["is_private"] else None,
                    repo_all_langs.get(full_name, set()),
                )
                if commit_weights is None:
                    fallback_repos += 1
                    repo_wt = repo_lang_weights.get(full_name, {})
                for sha, ts in repo_commits:
                    ts_utc = ts.astimezone(dt.UTC)
                    m_idx = month_index_by_ym.get((ts_utc.year, ts_utc.month))
                    if m_idx is None:
                        continue
                    weights = (
                        repo_wt
                        if commit_weights is None
                        else commit_weights.get(sha, {})
                    )
                    for lang, wt in weights.items():
                        lang_rows.append(
                            {
                                "month": m_idx,
                                "language": lang,
                                "weighted_commits": wt,
                            }
                        )
            except (httpx.HTTPError, RuntimeError, KeyError, TypeError) as exc:
                print(f"Skipping history for {full_name}: {exc}")

    lang_df = pl.DataFrame(lang_rows)
    lang_totals_df = (
        lang_df.group_by("language")
        .agg(pl.col("weighted_commits").sum().alias("total"))
        .sort("total", descending=True)
        .head(5)
    )
    top_langs = lang_totals_df["language"].to_list()
    top_total = float(lang_totals_df["total"].sum()) or 1.0
    avg_shares = {
        row["language"]: float(row["total"]) / top_total * 100.0
        for row in lang_totals_df.iter_rows(named=True)
    }

    grid = pl.DataFrame(
        [
            {"month": m, "language": lang}
            for m in range(len(windows))
            for lang in top_langs
        ]
    )
    monthly_agg = (
        lang_df.filter(pl.col("language").is_in(top_langs))
        .group_by(["month", "language"])
        .agg(pl.col("weighted_commits").sum().alias("wc"))
    )
    monthly = (
        grid.join(monthly_agg, on=["month", "language"], how="left")
        .with_columns(pl.col("wc").fill_null(0.0))
        .sort(["language", "month"])
        .with_columns(
            pl.col("wc")
            .rolling_sum(window_size=3, min_samples=1)
            .over("language")
            .alias("wc_roll")
        )
        .with_columns(
            (
                pl.col("wc_roll")
                / pl.col("wc_roll").sum().over("month").clip(lower_bound=1e-9)
                * 100.0
            ).alias("pct")
        )
        .pivot(on="language", index="month", values="pct")
        .sort("month")
    )

    repos = (
        pl.DataFrame(list(repo_totals.values()))
        .filter(pl.col("commits") > 0)
        .sort("commits", descending=True)
    )

    used_tzs: list[str] = []
    local_ts: list[dt.datetime] = []
    for ts in sorted(all_timestamps):
        loc = to_local_time(ts)
        local_ts.append(loc)
        key = loc.tzinfo.key if isinstance(loc.tzinfo, ZoneInfo) else str(loc.tzinfo)
        if key not in used_tzs:
            used_tzs.append(key)
    if len(used_tzs) == 1:
        tz_label = used_tzs[0]
    elif len(used_tzs) > 1:
        tz_label = " / ".join(z.split("/")[-1].replace("_", " ") for z in used_tzs)
    else:
        tz_label = LOCAL_TZ.key
    hr_grid = pl.DataFrame(
        [{"weekday": d, "hour": h} for d in range(7) for h in range(24)]
    )
    if local_ts:
        ts_df = pl.DataFrame(
            [{"weekday": t.weekday(), "hour": t.hour} for t in local_ts]
        )
        hr_counts = ts_df.group_by(["weekday", "hour"]).len().rename({"len": "count"})
    else:
        hr_counts = pl.DataFrame(
            {"weekday": [], "hour": [], "count": []},
            schema={"weekday": pl.Int64, "hour": pl.Int64, "count": pl.UInt32},
        )
    hourly = (
        hr_grid.join(hr_counts, on=["weekday", "hour"], how="left")
        .with_columns(pl.col("count").fill_null(0).cast(pl.Int64))
        .sort(["weekday", "hour"])
    )

    private_commits = int(repos.filter(pl.col("is_private"))["commits"].sum())
    private_repos = int(repos.filter(pl.col("is_private")).height)

    meta = {
        "total_commits": int(repos["commits"].sum()),
        "total_prs": total_prs,
        "private_commits": private_commits,
        "private_repos": private_repos,
        "repo_count": int(repos.height),
        "timestamped_commits": len(local_ts),
        "fallback_repos": fallback_repos,
        "top_langs": top_langs,
        "avg_shares": avg_shares,
        "since": since_iso[:10],
        "until": until_iso[:10],
        "scope_label": "public + private" if private_commits > 0 else "public repos",
        "tz_label": tz_label,
    }
    return {
        "monthly": monthly,
        "repos": repos,
        "hourly": hourly,
        "month_labels": month_labels,
        "meta": meta,
    }


def smooth_path(points: list[tuple[float, float]]) -> str:
    if not points:
        return ""
    d = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    for i in range(1, len(points)):
        x0, y0 = points[i - 1]
        x1, y1 = points[i]
        cx = (x0 + x1) / 2.0
        d.append(f"C {cx:.2f} {y0:.2f}, {cx:.2f} {y1:.2f}, {x1:.2f} {y1:.2f}")
    return " ".join(d)


def reverse_smooth_path(points: list[tuple[float, float]]) -> str:
    rev = list(reversed(points))
    segs = [f"L {rev[0][0]:.2f} {rev[0][1]:.2f}"]
    for i in range(1, len(rev)):
        x0, y0 = rev[i - 1]
        x1, y1 = rev[i]
        cx = (x0 + x1) / 2.0
        segs.append(f"C {cx:.2f} {y0:.2f}, {cx:.2f} {y1:.2f}, {x1:.2f} {y1:.2f}")
    return " ".join(segs)


def svg_wrap(width: int, height: int, title: str, body: str, t: dict) -> str:
    esc = html.escape(title)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{esc}">
  <title>{esc}</title>
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1"/>
  {body}
</svg>
"""


def render_repo_treemap(data: dict, theme_name: str) -> str:
    t = THEMES[theme_name]
    w, h = 820, 236
    tx, ty, tw, th = 24, 54, 772, 144
    meta = data["meta"]
    records = data["repos"].to_dicts()
    total = sum(r["commits"] for r in records) or 1
    rects: list[tuple[float, float, float, float, dict]] = []

    def slice_layout(
        items: list[dict], x: float, y: float, rw: float, rh: float
    ) -> None:
        if not items:
            return
        if len(items) == 1:
            rects.append((x, y, rw, rh, items[0]))
            return
        s_total = sum(r["commits"] for r in items)
        half = s_total / 2.0
        acc = 0.0
        split_i = 1
        for i, r in enumerate(items[:-1]):
            acc += r["commits"]
            split_i = i + 1
            if acc >= half:
                break
        left_items, right_items = items[:split_i], items[split_i:]
        ratio = sum(r["commits"] for r in left_items) / s_total
        if rw >= rh:
            lw = rw * ratio
            slice_layout(left_items, x, y, lw, rh)
            slice_layout(right_items, x + lw, y, rw - lw, rh)
        else:
            lh = rh * ratio
            slice_layout(left_items, x, y, rw, lh)
            slice_layout(right_items, x, y + lh, rw, rh - lh)

    slice_layout(records, tx, ty, tw, th)

    pad = 2.2
    tiles, used_langs = [], []
    for x, y, rw, rh, r in rects:
        rx, ry = x + pad, y + pad
        rrw, rrh = max(rw - 2 * pad, 2.0), max(rh - 2 * pad, 2.0)
        lang = r["language"]
        if lang not in used_langs:
            used_langs.append(lang)
        color = t["lang_colors"].get(lang, t["lang_colors"]["Other"])
        share = r["commits"] / total * 100.0
        name = r["repo"]
        if r["is_external"] and "/" in name:
            name = name.split("/", 1)[1]
        is_priv = r["is_private"]
        stroke_attr = (
            'stroke="#ffffff" stroke-opacity="0.45" stroke-width="1" stroke-dasharray="3,2"'
            if is_priv
            else ""
        )
        label_svg = ""
        if rrw >= 115 and rrh >= 52:
            max_chars = max(6, int((rrw - 22) / 7.3))
            shown = name if len(name) <= max_chars else name[: max_chars - 1] + "…"
            sub = (
                f"{r['commits']} commits · {r['prs']} PRs"
                if r["prs"] > 0
                else f"{r['commits']} commits"
            )
            tag = f"{'OSS · ' if r['is_external'] else ''}{lang} · {share:.0f}%"
            label_svg = (
                f'<text x="{rx + 10}" y="{ry + 21}" font-family="{FONT_MONO}" font-size="11.5" font-weight="600" fill="#ffffff">{html.escape(shown)}</text>'
                f'<text x="{rx + 10}" y="{ry + 36}" font-family="{FONT_MONO}" font-size="10" fill="#ffffff" fill-opacity="0.88">{sub}</text>'
                f'<text x="{rx + rrw - 9}" y="{ry + rrh - 8}" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" fill="#ffffff" fill-opacity="0.82">{html.escape(tag)}</text>'
            )
        elif rrw >= 62 and rrh >= 34:
            max_chars = max(4, int((rrw - 14) / 6.3))
            shown = name if len(name) <= max_chars else name[: max_chars - 1] + "…"
            sub_line = (
                f"{r['commits']}c · {r['priv_lang']}"
                if is_priv
                else f"{r['commits']}c · {share:.0f}%"
            )
            label_svg = (
                f'<text x="{rx + 7}" y="{ry + 16}" font-family="{FONT_MONO}" font-size="10" font-weight="600" fill="#ffffff">{html.escape(shown)}</text>'
                f'<text x="{rx + 7}" y="{ry + 28}" font-family="{FONT_MONO}" font-size="9" fill="#ffffff" fill-opacity="0.86">{html.escape(sub_line)}</text>'
            )
        elif rrw >= 36 and rrh >= 20:
            label_svg = f'<text x="{rx + rrw / 2:.1f}" y="{ry + rrh / 2 + 3.2:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.5" font-weight="600" fill="#ffffff">{r["commits"]}c</text>'
        tiles.append(
            f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rrw:.1f}" height="{rrh:.1f}" rx="5" fill="{color}" fill-opacity="{"0.90" if theme_name == "dark" else "0.93"}" {stroke_attr}/>'
            f"{label_svg}"
        )

    lx = 24
    legend = []
    for lang in ["Python", "Go", "TypeScript", "Rust", "C", "R", "JavaScript", "Other"]:
        if lang not in used_langs:
            continue
        c = t["lang_colors"].get(lang, t["lang_colors"]["Other"])
        legend.append(
            f'<rect x="{lx}" y="211" width="9" height="9" rx="2" fill="{c}"/>'
            f'<text x="{lx + 14}" y="219.5" font-family="{FONT_SANS}" font-size="11" fill="{t["muted"]}">{lang}</text>'
        )
        lx += 30 + len(lang) * 6.7

    priv_note = (
        f"dashed = private ({meta['private_commits']} commits across {meta['private_repos']} repos)"
        if meta["private_commits"] > 0
        else "public repos only"
    )
    body = f"""
  <text x="24" y="27" font-family="{FONT_SANS}" font-size="14.5" font-weight="600" fill="{t["text"]}">Repository Effort Treemap</text>
  <text x="24" y="42" font-family="{FONT_SANS}" font-size="11.5" fill="{t["muted"]}">Area proportional to commits ({meta["scope_label"]}, past 12 months), colored by primary language</text>
  <text x="796" y="27" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="{t["subtle"]}">{meta["repo_count"]} repos · {meta["total_commits"]} commits · {meta["total_prs"]} PRs</text>

  {"".join(tiles)}
  {"".join(legend)}
  <text x="796" y="219.5" text-anchor="end" font-family="{FONT_MONO}" font-size="10" fill="{t["subtle"]}">{priv_note}</text>
"""
    return svg_wrap(w, h, "Repository Effort Treemap", body, t)


def render_lang_evolution(data: dict, theme_name: str) -> str:
    t = THEMES[theme_name]
    w, h = 820, 216
    px, py, pw, ph = 48, 55, 598, 108
    monthly = data["monthly"]
    month_labels = data["month_labels"]
    meta = data["meta"]
    langs = list(meta["top_langs"])
    n = monthly.height

    stacks: dict[str, tuple[list[float], list[float]]] = {}
    cum = [0.0] * n
    for lang in langs:
        vals = monthly[lang].to_list()
        bot = cum.copy()
        top = [b + v for b, v in zip(bot, vals)]
        stacks[lang] = (bot, top)
        cum = top

    def to_xy(i: int, pct: float) -> tuple[float, float]:
        return (px + i / max(n - 1, 1) * pw, py + ph - (pct / 100.0) * ph)

    avg_shares = meta.get("avg_shares") or {
        lang: float(monthly[lang].mean()) for lang in langs
    }
    active_end_langs = [
        lang for lang in langs if stacks[lang][1][-1] - stacks[lang][0][-1] >= 1.0
    ]
    raw_label_ys = [
        (lang, to_xy(n - 1, (stacks[lang][0][-1] + stacks[lang][1][-1]) / 2.0)[1])
        for lang in active_end_langs
    ]

    min_gap = 18.0
    lo, hi = py + 11.0, py + ph - 3.0
    ys = [ly for _, ly in raw_label_ys]
    for i in range(len(ys)):
        ys[i] = min(ys[i], hi) if i == 0 else min(ys[i], ys[i - 1] - min_gap)
    for i in range(len(ys) - 1, -1, -1):
        ys[i] = max(ys[i], lo) if i == len(ys) - 1 else max(ys[i], ys[i + 1] + min_gap)
    adjusted = {lang: y for (lang, _), y in zip(raw_label_ys, ys)}

    runs: list[list[int]] = []
    for i in range(n):
        if cum[i] > 0.5:
            if runs and runs[-1][-1] == i - 1:
                runs[-1].append(i)
            else:
                runs.append([i])

    step = pw / max(n - 1, 1)
    gap_bands = [
        f'<rect x="{px + i * step - step * 0.5:.1f}" y="{py}" width="{step:.1f}" height="{ph}" fill="{t["surface"]}"/>'
        for i in range(n)
        if cum[i] <= 0.5
    ]

    areas, dividers, end_labels = [], [], []
    for lang in langs:
        bot, top = stacks[lang]
        color = t["lang_colors"].get(lang, t["lang_colors"]["Other"])
        for run in runs:
            if len(run) == 1:
                i = run[0]
                cx, y_top = to_xy(i, top[i])
                _, y_bot = to_xy(i, bot[i])
                bw = min(step * 0.5, 16.0)
                if y_bot - y_top > 0:
                    areas.append(
                        f'<rect x="{cx - bw / 2:.2f}" y="{y_top:.2f}" width="{bw:.2f}" height="{y_bot - y_top:.2f}" fill="{color}" fill-opacity="0.90"/>'
                    )
                continue
            top_pts = [to_xy(i, top[i]) for i in run]
            bot_pts = [to_xy(i, bot[i]) for i in run]
            if run[0] > 0 and cum[run[0] - 1] <= 0.5:
                top_pts.insert(0, (top_pts[0][0] - step * 0.5, top_pts[0][1]))
                bot_pts.insert(0, (bot_pts[0][0] - step * 0.5, bot_pts[0][1]))
            if run[-1] < n - 1 and cum[run[-1] + 1] <= 0.5:
                top_pts.append((top_pts[-1][0] + step * 0.5, top_pts[-1][1]))
                bot_pts.append((bot_pts[-1][0] + step * 0.5, bot_pts[-1][1]))
            d = f"{smooth_path(top_pts)} {reverse_smooth_path(bot_pts)} Z"
            areas.append(f'<path d="{d}" fill="{color}" fill-opacity="0.90"/>')
            dividers.append(
                f'<path d="{smooth_path(top_pts)}" fill="none" stroke="{t["bg"]}" stroke-width="1.2"/>'
            )
        if lang not in adjusted:
            continue
        end_share = top[-1] - bot[-1]
        _, true_y = to_xy(n - 1, (bot[-1] + top[-1]) / 2.0)
        ly = adjusted[lang]
        leader = ""
        if abs(ly - true_y) > 4.0:
            leader = f'<line x1="{px + pw + 4}" y1="{true_y:.1f}" x2="{px + pw + 12}" y2="{ly - 3:.1f}" stroke="{color}" stroke-width="1" stroke-opacity="0.7"/>'
        end_labels.append(
            f"{leader}"
            f'<rect x="{px + pw + 14}" y="{ly - 7.5:.1f}" width="8" height="8" rx="2" fill="{color}"/>'
            f'<text x="{px + pw + 27}" y="{ly:.1f}" font-family="{FONT_SANS}" font-size="11.5" font-weight="600" fill="{t["text"]}">{lang}</text>'
            f'<text x="796" y="{ly:.1f}" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="{t["muted"]}">{end_share:.1f}%</text>'
        )

    y_ticks = [
        f'<text x="{px - 9}" y="{py + ph - (pct / 100.0) * ph + 3.5:.1f}" text-anchor="end" font-family="{FONT_MONO}" font-size="10" fill="{t["subtle"]}">{pct}%</text>'
        for pct in (0, 50, 100)
    ]
    x_ticks = [
        f'<text x="{px + i / max(n - 1, 1) * pw:.1f}" y="{py + ph + 15}" text-anchor="middle" font-family="{FONT_MONO}" font-size="10" fill="{t["subtle"]}">{m}</text>'
        for i, m in enumerate(month_labels)
    ]
    avg_sorted = sorted(langs, key=lambda l: avg_shares[l], reverse=True)
    ax = 96.0
    avg_legend = []
    for lang in avg_sorted:
        pct_str = f"{avg_shares[lang]:.0f}%"
        c = t["lang_colors"].get(lang, t["lang_colors"]["Other"])
        avg_legend.append(
            f'<rect x="{ax:.1f}" y="197.5" width="8" height="8" rx="2" fill="{c}"/>'
            f'<text x="{ax + 12:.1f}" y="205" font-family="{FONT_MONO}" font-size="10.5" fill="{t["muted"]}">{lang} {pct_str}</text>'
        )
        ax += 12 + (len(lang) + len(pct_str) + 1) * 6.5 + 14
    body = f"""
  <text x="24" y="27" font-family="{FONT_SANS}" font-size="14.5" font-weight="600" fill="{t["text"]}">Language Evolution</text>
  <text x="24" y="42" font-family="{FONT_SANS}" font-size="11.5" fill="{t["muted"]}">3-month rolling share of commits by changed files ({meta["scope_label"]}, boilerplate excluded)</text>
  <text x="796" y="27" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="{t["subtle"]}">{meta["since"][:7]} – {meta["until"][:7]}</text>

  <defs>
    <clipPath id="lang-area-clip-{theme_name}">
      <rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="4"/>
    </clipPath>
  </defs>

  <g clip-path="url(#lang-area-clip-{theme_name})">
    {"".join(gap_bands)}
    {"".join(areas)}
    {"".join(dividers)}
  </g>
  <rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="4" fill="none" stroke="{t["border_subtle"]}" stroke-width="1"/>

  {"".join(y_ticks)}
  {"".join(x_ticks)}
  {"".join(end_labels)}

  <line x1="24" y1="189" x2="796" y2="189" stroke="{t["border_subtle"]}" stroke-width="1"/>
  <text x="24" y="205" font-family="{FONT_MONO}" font-size="10.5" fill="{t["subtle"]}">12m share:</text>
  {"".join(avg_legend)}
  <text x="796" y="205" text-anchor="end" font-family="{FONT_MONO}" font-size="10" fill="{t["subtle"]}">right edge = {month_labels[-1]}</text>
"""
    return svg_wrap(w, h, "Language Evolution Chart", body, t)


def render_coding_rhythm(data: dict, theme_name: str) -> str:
    t = THEMES[theme_name]
    w, h = 820, 254
    gx, gy = 64, 84
    cell_w, cell_h, gap = 23.0, 14.5, 3.2
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    palette = t["heat"]
    hourly = data["hourly"]
    meta = data["meta"]
    max_cell = max(int(hourly["count"].max()), 1)

    h_vals = (
        hourly.group_by("hour")
        .agg(pl.col("count").sum().alias("tot"))
        .sort("hour")["tot"]
        .to_list()
    )
    d_vals = (
        hourly.group_by("weekday")
        .agg(pl.col("count").sum().alias("tot"))
        .sort("weekday")["tot"]
        .to_list()
    )
    max_h = max(h_vals) or 1
    max_d = max(d_vals) or 1
    peak_hr = h_vals.index(max_h)
    peak_day = d_vals.index(max_d)

    mh_h, mh_base = 24.0, gy - 6.0
    top_bars = [
        f'<rect x="{gx + hr * (cell_w + gap):.1f}" y="{mh_base - (tot / max_h) * mh_h:.1f}" width="{cell_w:.1f}" height="{max((tot / max_h) * mh_h, 0.8):.1f}" rx="2" fill="{t["accent"] if hr == peak_hr else t["bar_muted"]}"/>'
        for hr, tot in enumerate(h_vals)
        if tot > 0
    ]

    md_x, md_w = gx + 24 * (cell_w + gap) + 8.0, 62.0
    right_bars = []
    for dy, tot in enumerate(d_vals):
        bw = (tot / max_d) * md_w
        by = gy + dy * (cell_h + gap)
        fill = t["accent"] if dy == peak_day else t["bar_muted"]
        right_bars.append(
            f'<rect x="{md_x:.1f}" y="{by + 1.5:.1f}" width="{max(bw, 2):.1f}" height="{cell_h - 3:.1f}" rx="2" fill="{fill}"/>'
            f'<text x="{md_x + bw + 5:.1f}" y="{by + 10.5:.1f}" font-family="{FONT_MONO}" font-size="9.5" fill="{t["accent"] if dy == peak_day else t["subtle"]}">{tot}</text>'
        )

    cells = []
    for row in hourly.iter_rows(named=True):
        val = row["count"]
        idx = (
            0
            if val == 0
            else min(
                len(palette) - 1, 1 + int(val / max_cell * (len(palette) - 2) + 0.01)
            )
        )
        x = gx + row["hour"] * (cell_w + gap)
        y = gy + row["weekday"] * (cell_h + gap)
        cells.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3" fill="{palette[idx]}"/>'
        )

    day_labels = [
        f'<text x="{gx - 9}" y="{gy + i * (cell_h + gap) + 10.5:.1f}" text-anchor="end" font-family="{FONT_MONO}" font-size="10" fill="{t["accent"] if i == peak_day else t["subtle"]}" font-weight="{"600" if i == peak_day else "400"}">{d}</text>'
        for i, d in enumerate(days)
    ]
    hour_labels = [
        f'<text x="{gx + hr * (cell_w + gap) + cell_w / 2.0:.1f}" y="{gy + 7 * (cell_h + gap) + 11:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.5" fill="{t["subtle"]}">{hr:02d}</text>'
        for hr in [0, 3, 6, 9, 12, 15, 18, 21]
    ]

    leg_x, leg_y = gx, 232
    leg = [
        f'<text x="{leg_x}" y="{leg_y + 8.5}" font-family="{FONT_SANS}" font-size="10" fill="{t["subtle"]}">Less</text>'
    ]
    for i, c in enumerate(palette):
        leg.append(
            f'<rect x="{leg_x + 26 + i * 13}" y="{leg_y}" width="9" height="9" rx="2" fill="{c}"/>'
        )
    leg.append(
        f'<text x="{leg_x + 26 + len(palette) * 13 + 4}" y="{leg_y + 8.5}" font-family="{FONT_SANS}" font-size="10" fill="{t["subtle"]}">More</text>'
    )

    body = f"""
  <text x="24" y="27" font-family="{FONT_SANS}" font-size="14.5" font-weight="600" fill="{t["text"]}">Commit Rhythm</text>
  <text x="24" y="42" font-family="{FONT_SANS}" font-size="11.5" fill="{t["muted"]}">{meta["timestamped_commits"]} commits across weekday x hour (local time)</text>
  <text x="796" y="27" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="{t["accent"]}">peak: {days[peak_day]} / {peak_hr:02d}:00</text>

  {"".join(top_bars)}
  {"".join(right_bars)}
  {"".join(day_labels)}
  {"".join(cells)}
  {"".join(hour_labels)}
  {"".join(leg)}
  <text x="796" y="{leg_y + 8.5}" text-anchor="end" font-family="{FONT_MONO}" font-size="10" fill="{t["subtle"]}">{meta["scope_label"]} · {meta["tz_label"]}</text>
"""
    return svg_wrap(w, h, "Commit Rhythm Heatmap", body, t)


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    public_token = get_token()
    private_token = os.environ.get("PRIVATE_GITHUB_TOKEN") or public_token
    data = fetch_data(public_token, private_token)
    print("Generated profile cards:", data["meta"])

    cards = {
        "repo-treemap": render_repo_treemap,
        "lang-evolution": render_lang_evolution,
        "coding-rhythm": render_coding_rhythm,
    }
    for name, fn in cards.items():
        for theme in ("light", "dark"):
            (OUT_DIR / f"{name}-{theme}.svg").write_text(
                fn(data, theme), encoding="utf-8"
            )


if __name__ == "__main__":
    main()
