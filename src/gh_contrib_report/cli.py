"""
CLI tool to generate structured Markdown and PDF contribution reports
from any GitHub repository using the GitHub REST API.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt

from gh_contrib_report import __version__


def print_progress(current, total, prefix="", suffix="", bar_len=24):
    """Render a standardized inline progress bar in the terminal."""
    total = max(total, 1)
    ratio = min(current / total, 1.0)
    filled = int(bar_len * ratio)
    bar = "â–ˆ" * filled + "â–‘" * (bar_len - filled)
    end_char = "\n" if current >= total else ""
    line = f"\r{prefix:<24} [{bar}] {ratio * 100:5.1f}% | {suffix}"
    print(f"{line:<96}", end=end_char, flush=True)


def load_github_token(cli_token=None, work_dir=None):
    """Resolve GitHub token from CLI flag, GITHUB_TOKEN env var, or local .env file."""
    token = (cli_token or "").strip() or os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        return token

    env_path = (work_dir or Path.cwd()) / ".env"
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("GITHUB_TOKEN="):
                val = line.split("=", 1)[1].strip().strip('"').strip("'")
                if val:
                    return val
    return None


def load_optional_md(path_str):
    """Load an optional Markdown file if provided and non-empty."""
    if not path_str:
        return ""
    path = Path(path_str)
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    return ""


def clean_inline(text, limit=None):
    """Collapse newlines and repeated whitespace so Markdown lists/tables stay intact."""
    cleaned = " ".join((text or "").split())
    if limit and len(cleaned) > limit:
        return cleaned[:limit] + "..."
    return cleaned


def extract_issue_number(url):
    """Extract the issue or PR number from a GitHub API URL."""
    if not url:
        return None
    tail = url.rstrip("/").split("/")[-1]
    return int(tail) if tail.isdigit() else None


def parse_last_page(link_header, current_page):
    """Extract the last page number from the GitHub API Link header."""
    if link_header:
        match = re.search(r'[?&]page=(\d+)>;\s*rel="last"', link_header)
        if match:
            return int(match.group(1))
    return current_page


def fmt_date(iso_str):
    """Format an ISO-8601 timestamp as YYYY-MM-DD HH:MM."""
    if not iso_str:
        return "N/A"
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")


def fmt_day(iso_str):
    """Extract the YYYY-MM-DD date component for distinct-day counting."""
    if not iso_str:
        return "N/A"
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).strftime("%Y-%m-%d")


def format_math_html(text):
    """Convert simple inline LaTeX math ($...$) into clean HTML for PDF rendering."""

    def _replace(match):
        expr = match.group(1)
        expr = (
            expr.replace(r"\log", "log")
            .replace(r"\bmod", "mod")
            .replace(r"\cdot", "Â·")
            .replace(r"\le", "â‰¤")
            .replace(r"\ge", "â‰¥")
            .replace(r"\neq", "â‰ ")
        )
        expr = re.sub(r"\\([a-zA-Z]+)", r"\1", expr)
        return f"<em>{expr}</em>"

    return re.sub(r"(?<!\\)\$([^$\n]+?)\$", _replace, text)


def api_get_all(base_url, endpoint, token=None, params=None, progress_prefix=None):
    """Fetch all paginated results from a GitHub REST API endpoint."""
    results = []
    page = 1
    total_pages = 1
    params = dict(params or {})
    params["per_page"] = 100

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"gh-contrib-report/{__version__}",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    while True:
        params["page"] = page
        query = urllib.parse.urlencode(params)
        url = f"{base_url}{endpoint}?{query}"
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                total_pages = max(total_pages, parse_last_page(resp.headers.get("Link"), page))
                if data:
                    results.extend(data)
                has_more = bool(data) and len(data) == 100 and page < total_pages
                if progress_prefix:
                    done_step = page if has_more else total_pages
                    print_progress(
                        done_step,
                        total_pages,
                        prefix=progress_prefix,
                        suffix=f"{len(results)} items",
                    )
                if not has_more:
                    break
                page += 1
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            if exc.code == 401:
                print("\n[ERROR 401] Invalid or expired GITHUB_TOKEN.")
            elif exc.code == 403 and "rate limit" in body.lower():
                print(
                    "\n[ERROR 403] GitHub API rate limit reached (60 req/h unauthenticated).\n"
                    "Set GITHUB_TOKEN or pass --token to increase the limit to 5,000 req/h."
                )
            else:
                print(f"\n[ERROR {exc.code}] Request failed for {url}: {body}")
            sys.exit(1)

    return results


def generate_charts(
    charts_dir,
    my_prs,
    my_reviews,
    my_inline_comments,
    my_issues,
    my_issue_comments,
    commits,
    timeline,
):
    """Generate summary PNG charts and return a list of (title, relative_path)."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")
    generated = []
    total_charts = 3

    # 1. Pie chart: Contribution distribution
    categories = {
        "Pull Requests": len(my_prs),
        "Code Reviews": len(my_reviews),
        "Inline Comments": len(my_inline_comments),
        "Issues Opened": len(my_issues),
        "Discussion Comments": len(my_issue_comments),
        "Commits": len(commits),
    }
    categories = {k: v for k, v in categories.items() if v > 0}
    if categories:
        _fig, ax = plt.subplots(figsize=(7, 5))
        ax.pie(
            categories.values(),
            labels=categories.keys(),
            autopct="%1.1f%%",
            startangle=140,
            pctdistance=0.82,
        )
        ax.set_title("Contribution Distribution by Type", fontweight="bold")
        plt.tight_layout()
        filename = "contribution_distribution.png"
        plt.savefig(charts_dir / filename, dpi=150)
        plt.close()
        generated.append(("Contribution Distribution", f"{charts_dir.name}/{filename}"))
    print_progress(1, total_charts, prefix="[6/8] Charts", suffix="1/3 distribution")

    # 2. Bar chart: Weekly activity cadence
    weeks = Counter()
    for dt, _, _, _ in timeline:
        if dt:
            parsed = datetime.fromisoformat(dt.replace("Z", "+00:00"))
            year, week, _ = parsed.isocalendar()
            weeks[f"{year}-W{week:02d}"] += 1

    if weeks:
        keys = sorted(weeks.keys())
        values = [weeks[k] for k in keys]
        __fig, ax = plt.subplots(figsize=(8, 4))
        ax.bar(keys, values, color="#2b6cb0")
        ax.set_title("Weekly Contribution Cadence", fontweight="bold")
        ax.set_xlabel("ISO Week (Year-Week)")
        ax.set_ylabel("Interactions")
        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()
        filename = "weekly_activity.png"
        plt.savefig(charts_dir / filename, dpi=150)
        plt.close()
        generated.append(("Weekly Contribution Cadence", f"{charts_dir.name}/{filename}"))
    print_progress(2, total_charts, prefix="[6/8] Charts", suffix="2/3 weekly cadence")

    # 3. Horizontal bar chart: Review outcomes
    state_labels = {
        "APPROVED": "APPROVED",
        "CHANGES_REQUESTED": "CHANGES REQUESTED",
        "COMMENTED": "COMMENTED",
    }
    states = Counter(state_labels.get(r["state"], r["state"]) for r in my_reviews)
    if states:
        __fig, ax = plt.subplots(figsize=(7, 3.5))
        labels = list(states.keys())
        vals = list(states.values())
        colors = {
            "APPROVED": "#2f855a",
            "CHANGES REQUESTED": "#c53030",
            "COMMENTED": "#3182ce",
        }
        bar_colors = [colors.get(lbl, "#718096") for lbl in labels]
        ax.barh(labels, vals, color=bar_colors)
        ax.set_title("Code Review Outcomes", fontweight="bold")
        ax.set_xlabel("Count")
        plt.tight_layout()
        filename = "review_outcomes.png"
        plt.savefig(charts_dir / filename, dpi=150)
        plt.close()
        generated.append(("Code Review Outcomes", f"{charts_dir.name}/{filename}"))
    print_progress(3, total_charts, prefix="[6/8] Charts", suffix=f"{len(generated)} generated")

    return generated


def find_headless_browser():
    """Locate Microsoft Edge or Google Chrome for headless PDF export."""
    candidates = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return str(path)
    return None


def generate_pdf(md_text, pdf_path):
    """Convert Markdown report to styled HTML and export as PDF via headless browser."""
    print_progress(1, 3, prefix="[8/8] PDF", suffix="converting Markdown")
    try:
        import markdown
    except ImportError:
        print_progress(3, 3, prefix="[8/8] PDF", suffix="skipped (install markdown)")
        return False

    browser = find_headless_browser()
    if not browser:
        print_progress(3, 3, prefix="[8/8] PDF", suffix="skipped (Edge/Chrome not found)")
        return False

    html_body = markdown.markdown(format_math_html(md_text), extensions=["tables", "fenced_code"])
    html_full = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  @page {{ margin: 14mm 14mm; }}
  body {{ font-family: "Segoe UI", Arial, sans-serif; font-size: 10pt; line-height: 1.45; color: #1a202c; }}
  h1 {{ font-size: 17pt; border-bottom: 2px solid #2b6cb0; padding-bottom: 4px; margin-bottom: 10px; }}
  h2 {{ font-size: 13pt; color: #2b6cb0; margin-top: 18px; page-break-after: avoid; }}
  h3 {{ font-size: 11pt; color: #2d3748; margin-top: 12px; page-break-after: avoid; }}
  a {{ color: #2b6cb0; text-decoration: none; }}
  img {{ max-width: 90%; height: auto; display: block; margin: 10px auto; page-break-inside: avoid; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 8.8pt; margin-top: 8px; }}
  th, td {{ border: 1px solid #cbd5e0; padding: 4px 6px; text-align: left; vertical-align: top; }}
  th {{ background: #edf2f7; }}
  tr {{ page-break-inside: avoid; }}
  code {{ background: #edf2f7; padding: 1px 4px; border-radius: 3px; font-size: 9pt; }}
  hr {{ border: none; border-top: 1px solid #cbd5e0; margin: 14px 0 8px; }}
</style>
</head>
<body>{html_body}</body>
</html>"""

    tmp_html = pdf_path.with_suffix(".tmp.html")
    tmp_html.write_text(html_full, encoding="utf-8")

    print_progress(2, 3, prefix="[8/8] PDF", suffix="rendering PDF")
    try:
        subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                tmp_html.as_uri(),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        print_progress(3, 3, prefix="[8/8] PDF", suffix="export failed")
        return False
    finally:
        tmp_html.unlink(missing_ok=True)

    print_progress(3, 3, prefix="[8/8] PDF", suffix="done")
    return True


def build_parser():
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="gh-contrib-report",
        description="Generate Markdown and PDF contribution reports from a GitHub repository.",
    )
    parser.add_argument("--repo", required=True, help="Target repository in 'owner/repo' format.")
    parser.add_argument("--user", required=True, help="GitHub username to filter contributions.")
    parser.add_argument("--author", default="", help="Display name for the report header.")
    parser.add_argument("--title", default="", help="Custom report title.")
    parser.add_argument("--output", default="", help="Output Markdown filename.")
    parser.add_argument("--summary", default="", help="Optional Markdown file for Executive Summary.")
    parser.add_argument("--notes", default="", help="Optional Markdown file for Technical Notes.")
    parser.add_argument(
        "--ignore",
        nargs="*",
        type=int,
        default=[],
        help="Issue/PR numbers to exclude from the report.",
    )
    parser.add_argument("--token", default="", help="GitHub Personal Access Token (or use GITHUB_TOKEN).")
    parser.add_argument("--pdf", action="store_true", help="Also export the report as a PDF.")
    parser.add_argument("--no-charts", action="store_true", help="Skip generating matplotlib charts.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if "/" not in args.repo:
        parser.error("--repo must be in 'owner/repo' format.")

    owner, repo = args.repo.split("/", 1)
    username = args.user
    user_l = username.lower()
    ignore_numbers = set(args.ignore)
    work_dir = Path.cwd()
    output_file = args.output or f"report_{repo}_{username}.md"
    output_path = work_dir / output_file
    pdf_path = output_path.with_suffix(".pdf")
    charts_dir = work_dir / "charts"
    base_url = f"https://api.github.com/repos/{owner}/{repo}"
    token = load_github_token(args.token, work_dir)

    auth_status = f"Token ({token[:6]}...)" if token else "Unauthenticated (60 req/h)"
    print(f"gh-contrib-report v{__version__} | {owner}/{repo} | @{username} | {auth_status}\n")

    # [1/8] Issues
    all_issues = api_get_all(base_url, "/issues", token, {"state": "all"}, "[1/8] Issues")
    my_issues = [
        i for i in all_issues
        if "pull_request" not in i
        and i["user"]["login"].lower() == user_l
        and i["number"] not in ignore_numbers
        and i.get("state_reason") != "not_planned"
    ]

    # [2/8] Pull Requests
    all_prs = api_get_all(base_url, "/pulls", token, {"state": "all"}, "[2/8] Pull Requests")
    my_prs = [
        pr for pr in all_prs
        if pr["user"]["login"].lower() == user_l
        and pr["number"] not in ignore_numbers
        and (pr["state"] == "open" or pr.get("merged_at"))
    ]

    # [3/8] Discussion & Inline Comments
    issue_comments = api_get_all(
        base_url, "/issues/comments", token, progress_prefix="[3/8] Discussions"
    )
    review_comments = api_get_all(
        base_url, "/pulls/comments", token, progress_prefix="[3/8] Inline Diffs"
    )
    my_issue_comments = [
        c for c in issue_comments
        if c.get("user")
        and c["user"]["login"].lower() == user_l
        and extract_issue_number(c.get("issue_url")) not in ignore_numbers
    ]
    my_inline_comments = [
        c for c in review_comments
        if c.get("user")
        and c["user"]["login"].lower() == user_l
        and extract_issue_number(c.get("pull_request_url")) not in ignore_numbers
    ]

    # [4/8] Commits & Maintenance Classification
    commits = api_get_all(base_url, "/commits", token, {"author": username}, "[4/8] Commits")
    maint_keywords = ("fix", "bug", "merge", "conflict", "hotfix", "refactor", "chore")
    maintenance_commits = []
    for c in commits:
        msg = c["commit"]["message"].splitlines()[0]
        is_merge = len(c.get("parents", [])) > 1
        if is_merge or any(k in msg.lower() for k in maint_keywords):
            maintenance_commits.append({
                "sha": c["sha"][:7],
                "msg": msg,
                "date": c["commit"]["author"]["date"],
                "url": c["html_url"],
                "type": "Merge" if is_merge else "Maintenance/Fix",
            })

    # [5/8] Formal PR Reviews
    prs_to_check = [pr for pr in all_prs if pr["number"] not in ignore_numbers]
    my_reviews = []
    total_prs = len(prs_to_check)
    for idx, pr in enumerate(prs_to_check, start=1):
        print_progress(
            idx, total_prs, prefix="[5/8] Reviews", suffix=f"PR #{pr['number']} ({idx}/{total_prs})"
        )
        reviews = api_get_all(base_url, f"/pulls/{pr['number']}/reviews", token)
        for r in reviews:
            if r.get("user") and r["user"]["login"].lower() == user_l:
                my_reviews.append({
                    "pr_number": pr["number"],
                    "pr_title": pr["title"],
                    "pr_author": pr["user"]["login"],
                    "state": r["state"],
                    "body": clean_inline(r.get("body")),
                    "date": r.get("submitted_at"),
                    "url": r.get("html_url") or pr["html_url"],
                })
    if total_prs == 0:
        print_progress(1, 1, prefix="[5/8] Reviews", suffix="0 PRs")

    # Consolidated Activity Timeline
    timeline = []
    for pr in my_prs:
        timeline.append(
            (pr["created_at"], "PR Opened", f"#{pr['number']} {pr['title']}", pr["html_url"])
        )
    for r in my_reviews:
        timeline.append(
            (r["date"], f"Review ({r['state']})", f"PR #{r['pr_number']} {r['pr_title']}", r["url"])
        )
    for i in my_issues:
        timeline.append(
            (i["created_at"], "Issue Opened", f"#{i['number']} {i['title']}", i["html_url"])
        )
    for c in my_issue_comments:
        timeline.append((c["created_at"], "Comment", clean_inline(c["body"], 80), c["html_url"]))
    for c in my_inline_comments:
        timeline.append(
            (c["created_at"], "Inline Comment", clean_inline(c["body"], 80), c["html_url"])
        )
    for c in commits:
        timeline.append(
            (
                c["commit"]["author"]["date"],
                "Commit",
                c["commit"]["message"].splitlines()[0],
                c["html_url"],
            )
        )

    timeline.sort(key=lambda x: x[0] or "")
    activity_by_day = defaultdict(int)
    for dt, _, _, _ in timeline:
        activity_by_day[fmt_day(dt)] += 1

    # [6/8] Charts
    charts = []
    if not args.no_charts:
        charts = generate_charts(
            charts_dir,
            my_prs,
            my_reviews,
            my_inline_comments,
            my_issues,
            my_issue_comments,
            commits,
            timeline,
        )
    else:
        print_progress(1, 1, prefix="[6/8] Charts", suffix="skipped")

    # [7/8] Markdown Report Assembly
    print_progress(1, 2, prefix="[7/8] Report", suffix="building sections")
    report_title = args.title or f"Contribution Report â€” {owner}/{repo}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        f"# {report_title}",
        f"**Author:** {args.author}  " if args.author else "",
        f"**GitHub User:** @{username}  ",
        f"**Generated at:** {now_str}\n",
    ]

    exec_summary = load_optional_md(args.summary)
    if exec_summary:
        lines.extend(["## Executive Summary", exec_summary + "\n"])

    lines.extend([
        "## Quantitative Summary",
        f"- **Pull Requests submitted:** {len(my_prs)}",
        f"- **Formal PR Reviews:** {len(my_reviews)}",
        f"- **Inline Code Review Comments:** {len(my_inline_comments)}",
        f"- **Issues opened:** {len(my_issues)}",
        f"- **Discussion Comments (Issues/PRs):** {len(my_issue_comments)}",
        f"- **Total Commits:** {len(commits)} ({len(maintenance_commits)} maintenance/merge)",
        f"- **Active Days:** {len(activity_by_day)}\n",
    ])
    lines = [line for line in lines if line != ""]

    if charts:
        lines.append("## Visual Overview")
        for title, rel_path in charts:
            lines.append(f"![{title}]({rel_path})\n")

    lines.append("## 1. Feature Implementation (Pull Requests)")
    if my_prs:
        for pr in my_prs:
            status = "Merged" if pr.get("merged_at") else pr["state"].capitalize()
            lines.append(
                f"- [{fmt_date(pr['created_at'])}] **#{pr['number']} â€” {pr['title']}** "
                f"({status}) â€” [Link]({pr['html_url']})"
            )
    else:
        lines.append("- *No Pull Requests recorded.*")

    lines.append("\n## 2. Code Review & Collaboration")
    if my_reviews:
        for r in my_reviews:
            snippet = f' â€” *"{clean_inline(r["body"], 120)}"*' if r["body"] else ""
            lines.append(
                f"- [{fmt_date(r['date'])}] **{r['state']}** on PR #{r['pr_number']} "
                f"({r['pr_title']}, by @{r['pr_author']}){snippet} â€” [Link]({r['url']})"
            )
    else:
        lines.append("- *No formal reviews recorded.*")

    if my_inline_comments:
        lines.append(f"\n### Inline Diff Comments ({len(my_inline_comments)})")
        for c in my_inline_comments:
            snippet = clean_inline(c["body"], 100)
            lines.append(
                f'- [{fmt_date(c["created_at"])}] `{c.get("path", "")}`: '
                f'"{snippet}" â€” [Link]({c["html_url"]})'
            )

    lines.append("\n## 3. Issue Tracking & Discussions")
    if my_issues:
        for i in my_issues:
            lines.append(
                f"- [{fmt_date(i['created_at'])}] **#{i['number']} â€” {i['title']}** "
                f"({i['state']}) â€” [Link]({i['html_url']})"
            )
    else:
        lines.append("- *No issues opened.*")

    if my_issue_comments:
        lines.append(f"\n### Discussion Feedback ({len(my_issue_comments)})")
        for c in my_issue_comments:
            snippet = clean_inline(c["body"], 100)
            lines.append(f'- [{fmt_date(c["created_at"])}] "{snippet}" â€” [Link]({c["html_url"]})')

    lines.append("\n## 4. Maintenance, Bug Fixes & Merges")
    if maintenance_commits:
        for c in maintenance_commits:
            lines.append(
                f"- [{fmt_date(c['date'])}] `{c['sha']}` ({c['type']}): "
                f"{c['msg']} â€” [Link]({c['url']})"
            )
    else:
        lines.append("- *No maintenance or merge commits detected.*")

    notes_content = load_optional_md(args.notes)
    if notes_content:
        lines.append("\n## 5. Technical & Theoretical Notes")
        lines.append(notes_content)

    lines.append("\n## Activity Timeline")
    lines.append("| Date | Type | Description | Link |")
    lines.append("| :--- | :--- | :--- | :--- |")
    for dt, kind, desc, url in timeline:
        desc_clean = clean_inline(desc).replace("|", "-")
        lines.append(f"| {fmt_date(dt)} | {kind} | {desc_clean} | [View]({url}) |")

    lines.append("\n---")
    lines.append(
        f"*Report generated automatically with `gh-contrib-report` v{__version__} on {now_str}.*"
    )

    md_content = "\n".join(lines) + "\n"
    output_path.write_text(md_content, encoding="utf-8")
    print_progress(2, 2, prefix="[7/8] Report", suffix="done")

    # [8/8] PDF Export
    pdf_ok = False
    if args.pdf:
        pdf_ok = generate_pdf(md_content, pdf_path)
    else:
        print_progress(1, 1, prefix="[8/8] PDF", suffix="skipped (pass --pdf to enable)")

    print(
        f"\nSummary: {len(my_prs)} PR(s) | {len(my_reviews)} Review(s) | "
        f"{len(my_inline_comments)} Inline | {len(my_issues)} Issue(s) | "
        f"{len(my_issue_comments)} Comment(s) | {len(commits)} Commit(s)"
    )
    print(f"Markdown saved to: {output_path}")
    if pdf_ok:
        print(f"PDF saved to:      {pdf_path}")


if __name__ == "__main__":
    main()
