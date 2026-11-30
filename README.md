# gh-contrib-report

[![PyPI](https://img.shields.io/pypi/v/gh-contrib-report.svg)](https://pypi.org/project/gh-contrib-report/)
[![CI](https://github.com/limacca1978/gh-contrib-report/actions/workflows/ci.yml/badge.svg)](https://github.com/limacca1978/gh-contrib-report/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)

A lightweight CLI tool that queries the GitHub REST API to generate structured **Markdown** and **PDF** contribution reports with visual charts for any repository.

Ideal for academic course evaluations, engineering performance reviews, and open-source contribution portfolios.

## Features

- **Full Activity Breakdown:** Pull Requests, formal Code Reviews, inline diff comments, Issues, discussion comments, commits, and maintenance/merge classification.
- **Visual Charts:** Automatically generates contribution distribution, weekly cadence, and code review outcome charts using `matplotlib`.
- **Clean PDF Export:** Exports a print-ready PDF directly via headless Microsoft Edge or Google Chrome (`--pdf`).
- **Noise Filtering:** Automatically excludes unmerged/cancelled PRs, `not_planned` issues, and custom `--ignore` issue/PR numbers.
- **Modular Narrative Sections:** Plug in optional `--summary` (Executive Summary) and `--notes` (Technical Notes) Markdown files.

## Installation

```bash
pip install gh-contrib-report
```

Or install directly from source:

```bash
git clone https://github.com/limacca1978/gh-contrib-report.git
cd gh-contrib-report
pip install -e .
```

## Usage

Set a GitHub Personal Access Token to increase the API rate limit from 60 to 5,000 requests/hour:

```bash
# PowerShell
$env:GITHUB_TOKEN = "ghp_your_token_here"

# Bash / Zsh
export GITHUB_TOKEN="ghp_your_token_here"
```

Run the report generator:

```bash
# Basic Markdown report + charts
gh-contrib-report --repo owner/repo --user username

# Full report with PDF export, custom metadata, and excluded PRs/Issues
gh-contrib-report \
  --repo owner/repo \
  --user username \
  --author "Your Name" \
  --summary executive_summary.md \
  --notes technical_notes.md \
  --ignore 102 103 \
  --pdf
```

## CLI Options

| Flag | Description |
| :--- | :--- |
| `--repo OWNER/REPO` | *(Required)* Target GitHub repository. |
| `--user USERNAME` | *(Required)* GitHub username to filter contributions. |
| `--author NAME` | Display name shown in the report header. |
| `--title TEXT` | Custom report title. |
| `--output FILE` | Custom Markdown output filename. |
| `--summary FILE` | Optional Markdown file for an Executive Summary section. |
| `--notes FILE` | Optional Markdown file for Technical/Theoretical Notes. |
| `--ignore N [N ...]` | Space-separated Issue/PR numbers to exclude. |
| `--token TOKEN` | GitHub token (alternative to `GITHUB_TOKEN` env var). |
| `--pdf` | Export a styled PDF alongside the Markdown file. |
| `--no-charts` | Skip generating PNG charts. |

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest -v
```

## License

MIT License â€” see [LICENSE](LICENSE) for details.
