"""M5-V14 and M5-V15: traceability, limitations, handoff and final-report contracts."""

from hashlib import sha256
import json
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
RUNTIME = "6dd9144"
DIGEST = "7c1d6a9a445151d2e3ceb253a469961b8b55e5d983545e594e62779bde84bf1c"
GATE_STATUSES = {"PASS", "CONDITIONAL", "FAIL", "NOT VERIFIED"}
TRACE_STATUSES = {"PASS", "CONDITIONAL", "FAIL", "PENDING M6"}
CLOSING = ("requirements-traceability.md", "remaining-limitations.md", "m5-handoff.md")
OVERCLAIM = re.compile(r"100\s*% complete|fully complete|all requirements (are )?(met|complete)", re.I)


def _read(name):
    return (DOCS / name).read_text(encoding="utf-8")


def _table_rows(text, header):
    block = text[text.index(header):]
    rows = []
    for line in block.splitlines()[2:]:
        if not line.startswith("|"):
            break
        rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows


def test_historical_reports_match_the_release_baseline():
    baseline = _read("m5-release-baseline.md")
    for name, digest in re.findall(r"\| `((?:data|docs)/m[234]-validation-results\.(?:json|md))` \| `([0-9a-f]{64})` \|", baseline):
        assert sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    assert len(re.findall(r"m[234]-validation-results", baseline)) >= 6


def test_traceability_maps_all_18_requirements_honestly():
    text = _read("requirements-traceability.md")
    rows = _table_rows(text, "| # | Requirement |")
    assert [int(r[0]) for r in rows] == list(range(1, 19))
    statuses = [r[-1].strip("*") for r in rows]
    assert set(statuses) <= TRACE_STATUSES
    assert statuses.count("PASS") == 16 and statuses.count("CONDITIONAL") == 1
    assert statuses.count("FAIL") == 0 and statuses.count("PENDING M6") == 1
    assert statuses[7] == "CONDITIONAL" and statuses[17] == "PENDING M6"
    assert "16 PASS, 1 CONDITIONAL" in text.splitlines()[2] and RUNTIME in text and "7c1d6a9a" in text
    assert "Documented design" in rows[1][2] and "Documented design" in rows[10][2]
    for row in rows:
        for path in re.findall(r"`((?:app|data|docs|tests)/[^`\s]+|README\.md|Dockerfile|docker-compose\.yml)`", row[3]):
            assert (ROOT / path).exists(), (row[0], path)
    assert not OVERCLAIM.search(text)


def test_branch_b_and_manual_follow_ups_are_recorded():
    follow = _read("m5-elevation-followup.md")
    assert "**M5-V02: CONDITIONAL.**" in follow and "Branch B" in follow
    assert follow.count("NOT VERIFIED") >= 3 and "HAER NY-18" in follow and "gisdata.ny.gov/elevation/LIDAR/" in follow
    for name in ("remaining-limitations.md", "m5-handoff.md"):
        text = _read(name)
        assert "NOT VERIFIED" in text and "HAER NY-18" in text and "gisdata.ny.gov/elevation/LIDAR/" in text, name
        assert "Branch A" in text and "45-assertion baseline" in text, name
        assert not re.search(r"(HAER|LIDAR)[^.\n]{0,80}\b(checked and|was checked|found empty|confirmed empty)", text, re.I), name
    assert "CONDITIONAL" in _read("remaining-limitations.md")


def test_limitations_are_consolidated():
    text = _read("remaining-limitations.md")
    for needle in ("375157261", "72.8%", "78.7%", "West 26th", "2026-12-18", "738.57 m", "2823300832", "85.6%",
                   "West 34th", "BBBR 2", "Measured timings", "Open manual follow-ups for M6", RUNTIME, "7c1d6a9a"):
        assert needle in text, needle


def test_handoff_package_is_complete():
    text = _read("m5-handoff.md")
    for section in range(1, 7):
        assert re.search(rf"^## {section}\. ", text, re.M), section
    assert "6dd9144fc0805ceb5ed93cee9942918570778709" in text and DIGEST in text and "0352abc" in text
    assert "**CONDITIONAL PASS**" in text and "14 of 15 PASS" in text
    viva = _table_rows(text, "| # | Question | Key points |")
    assert [int(r[0]) for r in viva] == list(range(1, 11))
    ledger = _table_rows(text, "| Viva | Status |")
    assert len(ledger) == 5 and all(r[1] == "Pending personal practice" for r in ledger)
    for png in sorted((DOCS / "screenshots" / "m5").glob("*.png")):
        assert f"docs/screenshots/m5/{png.name}" in text, png.name
    assert not OVERCLAIM.search(text)


def test_closing_documents_never_cite_their_own_commit():
    for name in CLOSING:
        text = _read(name)
        assert RUNTIME in text, name
        assert not re.search(r"(this|the report|the handoff) commit `[0-9a-f]{7,40}`", text, re.I), name


def test_committed_m5_validation_report(pytestconfig):
    if pytestconfig.getoption("--write-m5-validation"):
        pytest.skip("this run regenerates docs/m5-validation-results.md at session end")
    data = json.loads((ROOT / "data" / "m5-validation-results.json").read_text(encoding="utf-8"))
    assert data["verdict"] == "CONDITIONAL PASS" and data["failed_gates"] == []
    gates = {g["id"]: g["rating"] for g in data["exit_gates"]}
    assert list(gates) == [f"M5-V{i:02}" for i in range(1, 16)] and set(gates.values()) <= GATE_STATUSES
    assert gates["M5-V02"] == "CONDITIONAL" and sum(v == "PASS" for v in gates.values()) == 14
    rc = data["release_candidate"]
    assert rc["runtime_commit"].startswith(RUNTIME) and rc["docker_tree_digest_recorded"] == DIGEST and rc["digest_matches"]
    assert data["pytest_outcomes"].get("failed", 0) == 0
    assert data["regression"]["staged_total"] == 45 and data["regression"]["invariants_passed"] == 140
    assert len(data["scenario_arms"]) == 14 and len(data["negative"]) == 4 and len(data["non_preset"]) == 4
    assert all(v for v in data["regression"]["protected_reports_untouched"].values())
    assert len(data["open_manual_follow_ups"]) == 3
    markdown = _read("m5-validation-results.md")
    assert "Milestone 5 verdict **CONDITIONAL PASS**" in markdown and "NOT VERIFIED" in markdown
    assert not OVERCLAIM.search(markdown)
