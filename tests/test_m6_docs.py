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
    assert re.search(r"\*\*Demo recording:\*\* pending", text)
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
