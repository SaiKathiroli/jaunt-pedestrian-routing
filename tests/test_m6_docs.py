"""M6-T02 guards: the reviewer README and the one- to two-page engineering write-up."""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/SaiKathiroli/jaunt-pedestrian-routing"
OVERCLAIM = re.compile(r"100\s*% (complete|accurate)|production[- ]ready|real[- ]time (closure|access|navigation)|"
                       r"all (2D|two-dimensional) (routers|engines) fail|all (validation )?gates pass", re.I)


def _readme():
    return (ROOT / "README.md").read_text(encoding="utf-8")


def test_readme_has_the_ten_reviewer_sections_and_real_links():
    text = _readme()
    titles = re.findall(r"^## (\d+)\. ", text, re.M)
    assert titles == [str(i) for i in range(1, 11)]
    assert f"git clone {REPO_URL}.git" in text and "cd jaunt-pedestrian-routing" in text
    assert not re.search(r"<(your|actual|repo|placeholder)[^>]*>|TODO|TBD", text, re.I)
    for link in re.findall(r"\]\(((?:docs|app)/[^)#]+)", text):
        assert (ROOT / link).exists(), link
    assert "[docs/engineering-writeup.pdf](docs/engineering-writeup.pdf)" in text
    assert "**Demo recording:** <https://youtu.be/pmOz7Z-sAFY>" in text and "pending" not in text.lower()
    assert "402 passed and 0 skipped" in text and "401 passed and 1 skipped" in text
    assert "NOT VERIFIED" in text and "375157261" in text and "not a live closure or elevator-status service" in text
    assert not OVERCLAIM.search(text)


def test_readme_windows_and_download_notes_are_accurate():
    """Review fixes: PowerShell 5.1 mangles JSON quotes for curl.exe, and a cold build does fetch images and packages."""
    text = _readme()
    block = re.search(r"```powershell\n(.*?)```", text, re.S).group(1)
    assert "Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/route" in block
    assert "Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/compare" in block
    assert "tested in PowerShell 5.1 and 7" in text and "PowerShell 7.3 and later" in text
    assert "No downloads" not in text and "no separate data download" in text
    assert "python:3.11.9-slim-bookworm" in text and "pinned Python packages" in text


def test_writeup_pdf_is_one_or_two_pages_with_public_links():
    pdf = (ROOT / "docs" / "engineering-writeup.pdf").read_bytes()
    assert pdf[:5] == b"%PDF-"
    pages = len(re.findall(rb"/Type\s*/Page[^s]", pdf))
    assert 1 <= pages <= 2, pages
    assert int(re.search(rb"/Type\s*/Pages[^>]*?/Count\s+(\d+)", pdf).group(1)) == pages
    assert pdf.count(REPO_URL.encode()) >= 5


def test_writeup_source_states_the_five_findings_with_release_numbers():
    html = (ROOT / "docs" / "engineering-writeup.html").read_text(encoding="utf-8")
    for heading in ("1. Problem and assumptions", "2. Research findings", "3. Architecture and trade-offs",
                    "4. Implementation findings", "5. Failure analysis", "6. Limitations and next steps", "7. Sources"):
        assert f"<h2>{heading}</h2>" in html, heading
    for label in ("Finding 1. 2D topology is not inherently wrong", "<b>2. Identical geometry isolates the elevation model",
                  "<b>3. Elevated and street paths serve different intentions",
                  "Finding 4. Conservative structural inference restores legal connectivity",
                  "Finding 5. Unknown walking heights are not fabricated"):
        assert label in html, label
    for number in ("1,021.66 m", "11.309 m", "1.715 m", "9.594 m", "1,021.34 m", "738.57 m", "282.77 m", "1,857.95 m",
                   "2,372.93 m", "72.8%", "78.7%", "375157261", "ny1234", "not live ORS output",
                   "enable_continuity_recovery=False", "402 passed and 0 skipped", "401 passed and 1 skipped",
                   "within 0.03 m", "BBBR 2", "0.26 m",
                   "6dd9144", "7c1d6a9a", "2017 USACE NCMP topobathy lidar, New York City (NOAA Digital Coast dataset 9306)"):
        assert number in html, number
    assert not OVERCLAIM.search(html)


def test_hashed_reports_keep_lf_on_windows_checkouts():
    """M6-T04: a default Git for Windows clone (core.autocrlf=true) turned these reports into CRLF and broke their hashes."""
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "docs/m*-validation-results.md text eol=lf" in attributes
    assert "data/*.json text eol=lf" in attributes


def test_release_audit_records_gates_without_overclaiming_access():
    audit = (ROOT / "docs" / "m6-release-audit.md").read_text(encoding="utf-8")
    assert "f366b3220e7f17c0b114f33eef51794ede2b3eea" in audit and "7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c" in audit
    assert "| M6-V04 Repository complete and accessible | PASS |" in audit
    assert "### First probe: failed" in audit and "### Recheck after the owner made the repository public: passed" in audit
    assert "| M6-V08 README independently usable | PASS |" in audit
    assert "**407 passed, 0 skipped**" in audit and "406 passed and 1 failed" in audit
    assert not OVERCLAIM.search(audit)


def _report():
    return (ROOT / "docs" / "m6-validation-results.md").read_text(encoding="utf-8")


def test_m6_report_has_twelve_sections_and_keeps_the_viva_separate():
    report = _report()
    assert re.findall(r"^## (\d+)\. ", report, re.M) == [str(i) for i in range(1, 13)]
    assert "**M6-P01: NOT VERIFIED.**" in report
    for sha in ("6dd9144fc0805ceb5ed93cee9942918570778709", "0352abc", "9cfae3d", "f366b32", "c5c20c3",
                "7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c"):
        assert sha in report, sha
    assert "401 passed, 1 skipped" in report and "**407 passed, 0 skipped**" in report
    quoted = re.search(r"checked against these ten claims, none of which may be made:\n(.*?)\n\nNo surface makes", report, re.S)
    assert quoted and len(re.findall(r"^\d+\. ", quoted.group(1), re.M)) == 10
    assert not OVERCLAIM.search(report.replace(quoted.group(1), ""))


def test_m6_verdict_follows_the_demo_state():
    """The verdict is never pre-decided: while the README demo slot is pending, M6 cannot be ready."""
    report, readme = _report(), _readme()
    gates = dict(re.findall(r"^\| (M6-V\d\d) [^|]+\| \*\*([A-Z ]+)\*\* \|", report, re.M))
    assert sorted(gates) == [f"M6-V{i:02d}" for i in range(1, 13)]
    assert gates["M6-V02"] == "CONDITIONAL" and "FAIL" not in gates.values()
    if re.search(r"\*\*Demo recording:\*\* pending", readme):
        assert "**Verdict: NOT READY.**" in report
        assert gates["M6-V10"] == "NOT VERIFIED" and gates["M6-V08"] == "NOT VERIFIED"
    else:
        assert "**Verdict: NOT READY.**" not in report and gates["M6-V10"] == "PASS"
        assert "**Verdict: READY WITH DOCUMENTED LIMITATIONS.**" in report
        assert [g for g, s in gates.items() if s != "PASS"] == ["M6-V02"]
        assert "https://youtu.be/pmOz7Z-sAFY" in report and "https://youtu.be/pmOz7Z-sAFY" in readme
