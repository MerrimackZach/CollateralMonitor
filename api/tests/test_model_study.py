"""The model study PDF (app/model_study_content.py, app/model_study_pdf.py): built from the saved study."""
from io import BytesIO

from pypdf import PdfReader

from app import model_study_content as content
from app.model_study_pdf import _of, render_model_study_pdf

STUDY = content.load_study()


def run(breach, low=None, high=None):
    return content.RunFigures(1e6, 5e5, 2e6, 0.01, breach, low or breach * 0.9, high or breach * 1.1)


DEMO = [content.DemoRanges("Demo Firm Test", 1_000_000.0, run(0.20), run(0.22), run(0.17), run(0.23), run(0.21),
                           run(0.21))]


def text(pdf: bytes) -> str:
    return " ".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)


def test_reads_the_saved_study():
    assert len(STUDY.firms) == 300 and len(STUDY.effects) == 36  # 9 features x 4 results
    r = STUDY.ranges
    assert (r.raised, r.above_half, r.lowered_above_half, r.watch_ranges_crossing) == (239, 7, 7, 16)
    assert STUDY.effect("breach", "largest_case_share").verdict == "raises"
    assert STUDY.for_result("breach")[0].feature == "value_weighted_years"  # largest effect first


def test_groups_match_the_write_up():
    split = dict(content.groups(STUDY))
    for rows in split.values():
        assert sum(g.firms for g in rows) == 300
    size = split["Size"]
    assert [g.firms for g in size] == [84, 108, 108]
    assert round(size[0].watch_share, 2) == 0.82 and round(size[2].watch_share, 2) == 0.07
    assert round(split["Largest case"][2].watch_share, 2) == 0.84 and split["Largest case"][0].watch_share == 0


def test_cards_and_findings_carry_the_numbers():
    cards = content.summary_cards(STUDY, DEMO)
    assert len(cards) == 4
    assert "121 (40%)" in cards[0].answer and "84%" in cards[0].answer
    assert "explained by other features" in cards[1].answer
    assert "has no clear effect" in cards[2].answer and "lowers it" in cards[2].answer
    assert "239 firms" in cards[3].answer and "all 7 firms" in cards[3].answer and "16 firms" in cards[3].answer
    lines = content.findings(STUDY, DEMO)
    assert "190 firms never end worth less" in lines[0]
    assert "20.0% with table values, 22.0% with assumption ranges" in lines[1]


def test_the_plans_expectations():
    got = [(verdict, held) for _, verdict, held in content.expectations(STUDY)]
    assert got == [("explained by other features", False), ("raises", True), ("no clear effect", False),
                   ("raises", True), ("lowers", True)]


def test_the_pdf():
    pdf = render_model_study_pdf(STUDY, DEMO, version=2)
    words = text(pdf)
    assert len(PdfReader(BytesIO(pdf)).pages) >= 4
    for expected in ("What drives a litigation portfolio's risk?", "The answer in four questions",
                     "1. What if the assumptions are wrong?", "assumption version 2", "Demo Firm Test",
                     "2. What drives a portfolio's risk?", "The plan's expectations, checked",
                     "3. Assumption ranges across 300 firms", "Glossary", "Breach chance by demo firm",
                     "Expected years to resolution"):
        assert expected in words, expected


def test_wording_helper():
    assert _of(7, 7) == "all 7" and _of(5, 7) == "5 of the 7"


def test_missing_files(tmp_path):
    assert content.missing(tmp_path) == ["firms.csv", "analysis.csv"]
    assert content.missing() == []
