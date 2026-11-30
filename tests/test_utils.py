from gh_contrib_report.cli import (
    clean_inline,
    extract_issue_number,
    fmt_date,
    fmt_day,
    format_math_html,
    parse_last_page,
)


def test_clean_inline():
    assert clean_inline("hello\n  world\r\n!") == "hello world !"
    assert clean_inline("abcdef", limit=4) == "abcd..."


def test_extract_issue_number():
    assert extract_issue_number("https://api.github.com/repos/a/b/issues/42") == 42
    assert extract_issue_number("https://api.github.com/repos/a/b/pulls/105/") == 105
    assert extract_issue_number("") is None


def test_parse_last_page():
    header = (
        '<https://api.github.com/repos/a/b/issues?page=2>; rel="next", '
        '<https://api.github.com/repos/a/b/issues?page=5>; rel="last"'
    )
    assert parse_last_page(header, 1) == 5
    assert parse_last_page(None, 2) == 2


def test_date_formatting():
    assert fmt_date("2026-11-30T08:24:00Z") == "2026-11-30 08:24"
    assert fmt_day("2026-11-30T08:24:00Z") == "2026-11-30"
    assert fmt_date(None) == "N/A"


def test_format_math_html():
    assert format_math_html(r"Runs in $O(\log n)$ time") == "Runs in <em>O(log n)</em> time"
    assert format_math_html(r"Axis $d \bmod k$") == "Axis <em>d mod k</em>"
