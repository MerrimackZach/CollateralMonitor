"""Tests for the public-data PDF (app/public_data_content.py and app/public_data_pdf.py)."""
from datetime import date
from decimal import Decimal
from io import BytesIO
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest
from pypdf import PdfReader

import app.public_data_pdf as pdf_module
from app import public_data_charts as charts
from app.public_data_content import (
    FirmRevaluation,
    findings,
    load_public_data,
    map_label,
    section_notes,
    short_name,
    summary_cards,
    typical_mdl,
    worked_example,
)
from app.public_data_pdf import render_public_pdf
from app.synthetic import generate_cases
from engine.inputs import CaseInput
from engine.public_scenarios import build_scenarios, load_public_inputs, revalue
from engine.transition import LookupTransitionModel

TYPES = ["pi", "class_action", "mass_tort"]


def open_share(months, median, spread):
    return [1.0 if m <= 0 else 1 - NormalDist().cdf((np.log(m) - np.log(median)) / spread) for m in months]


def write_outputs(folder):
    """A small version of validation/output with the real figures for the headline numbers."""
    pd.DataFrame({"case_type": TYPES, "model_median_months": [21.2, 42.4, 52.9],
                  "public_median_months": [12.3, 6.6, 25.0], "median_pass": [False] * 3,
                  "model_open_3y": [0.144, 0.6, 0.78], "public_open_3y": [0.135, 0.1, 0.347],
                  "open_3y_pass": [True, False, False], "model_recovery": [0.65, 0.45, 0.55],
                  "recovery_pass": [True] * 3}).to_csv(folder / "validation_results.csv", index=False)
    pd.DataFrame({"case_type": TYPES, "model_curve_gap": [0.363, 0.714, 0.458], "curve_pass": [False] * 3,
                  "mean_pass": [True, False, False], "model_sigma": [0.5] * 3,
                  "fitted_sigma": [1.536, 1.463, 3.096], "sigma_pass": [False] * 3,
                  "shape_ok": [False, True, False]}).to_csv(folder / "part2_fits.csv", index=False)
    grid = np.arange(0, 60.5, 0.5)
    curves = [pd.DataFrame({"case_type": t, "months": grid, "public": open_share(grid, pub, 1.5),
                            "public_low": open_share(grid, pub * 0.95, 1.5),
                            "public_high": open_share(grid, pub * 1.05, 1.5),
                            "model": open_share(grid, mod, 0.5)})
              for t, pub, mod in zip(TYPES, [12.3, 6.6, 25.0], [21.2, 42.4, 52.9])]
    pd.concat(curves).to_csv(folder / "part2_curves.csv", index=False)
    pd.DataFrame([("pi", "discovery", 12.7, 9.2, True), ("pi", "settlement_talks", 5.3, 17.7, False),
                  ("class_action", "discovery", 26.5, 12.8, False), ("class_action", "settlement_talks", 10.6, 13.9, True),
                  ("mass_tort", "discovery", 37.1, 20.6, False), ("mass_tort", "settlement_talks", 15.9, 27.2, True)],
                 columns=["case_type", "stage", "model_median_months", "public_median_months", "stage_pass"]
                 ).to_csv(folder / "part2_stages.csv", index=False)
    pd.DataFrame({"case_type": TYPES, "narrow_estimate": [0.608, 0.421, 0.602], "model_recovery": [0.65, 0.45, 0.55],
                  "recovery_pass": [True] * 3, "plaintiff_win_rate": [0.219, 0.465, 0.008]}
                 ).to_csv(folder / "part2_recovery.csv", index=False)
    pd.DataFrame({"version": ["registered"] * 3 + ["closings censored"] * 3, "case_type": TYPES * 2,
                  "cases": [103156, 48198, 266324] * 2, "narrow_recovery": [0.608, 0.421, 0.602, 0.623, 0.454, 0.692]}
                 ).to_csv(folder / "sensitivity.csv", index=False)
    pd.DataFrame([("pi", "district", "3C S.D. Florida", 1.0, None, None, True),
                  ("pi", "district", "17 E.D. North Carolina", 0.028, 0.025, 0.031, False),
                  ("class_action", "nos", "190 other contract", 1.0, None, None, True),
                  ("class_action", "nos", "791 ERISA", 0.163, 0.145, 0.183, False),
                  ("mass_tort", "district", "29 N.D. Florida", 1.0, None, None, True),
                  ("mass_tort", "district", "48 S.D. Ohio", 0.011, 0.011, 0.012, False),
                  ("mass_tort", "district", "other", 0.001, 0.001, 0.002, False)],
                 columns=["case_type", "factor", "level", "hazard_ratio", "ratio_low", "ratio_high", "reference"]
                 ).to_csv(folder / "drivers_cox.csv", index=False)
    pd.DataFrame({"mdl": ["2885", "2738", "2973"],
                  "litigation": ["3M Combat Arms Earplug Products Liability Litigation",
                                 "Johnson & Johnson Talcum Powder Products Marketing, Sales Practices and Products "
                                 "Liability Litigation", "Elmiron (Pentosan Polysulfate Sodium) Products Liability "
                                 "Litigation"],
                  "cases": [105688, 34633, 1357], "median_months": [15.4, None, 33.1],
                  "open_at_36_months": [0.039, 0.98, 0.449], "narrow_recovery": [0.725, 0.046, 0.967],
                  "paper_closures": [0.0, 0.002, 0.0], "jpml_resolved_share": [1.0, 0.038, 0.856]}
                 ).to_csv(folder / "mdl_profiles.csv", index=False)
    pd.concat([pd.DataFrame({"mdl": m, "months": range(61), "share_open": np.exp(-np.arange(61) / k)})
               for m, k in [("2885", 12), ("2738", 400), ("2973", 50)]]).to_csv(folder / "mdl_curves.csv", index=False)


def firms(folder) -> list[FirmRevaluation]:
    """Alpha and Bravo's synthetic portfolios re-valued without the database."""
    scenarios = build_scenarios(load_public_inputs(folder), LookupTransitionModel())
    out = []
    for name, counts, seed, outstanding in [("Demo Firm Alpha", {"mass_tort": 40, "class_action": 3, "pi": 30}, 101,
                                             "1500000"),
                                            ("Demo Firm Bravo", {"mass_tort": 250, "class_action": 2, "pi": 40}, 202,
                                             "3000000")]:
        cases = [CaseInput(r.case_type, r.stage, r.filed_date, r.projected_fee, r.jurisdiction)
                 for r in generate_cases(counts, seed)]
        results = revalue(
            cases, scenarios,
            advance_rates={"mass_tort": Decimal("0.30"), "class_action": Decimal("0.35"), "pi": Decimal("0.45")},
            concentration_limits={"mass_tort": Decimal("0.60"), "class_action": Decimal("0.60"),
                                  "pi": Decimal("0.60"), "single_case": Decimal("0.10"),
                                  "per_jurisdiction": Decimal("0.25")},
            commitment=Decimal("5000000"), outstanding=Decimal(outstanding), min_coverage_ratio=Decimal("1.50"))
        out.append(FirmRevaluation(name, Decimal("1.50"), results))
    return out


def test_missing_outputs_are_named(tmp_path):
    with pytest.raises(FileNotFoundError, match="part2_fits.csv"):
        load_public_data(tmp_path)


def test_short_names_and_the_typical_mdl(tmp_path):
    assert short_name("Hair Relaxer Marketing, Sales Practices, and Products Liability Litigation") == "Hair Relaxer"
    assert short_name("Acetaminophen - ASD/ADHD Products Liability Litigation") == "Acetaminophen - ASD/ADHD"
    assert short_name("A" * 60, limit=10) == "AAAAAAA..."
    write_outputs(tmp_path)
    typ = typical_mdl(load_public_data(tmp_path).mdls)
    assert typ["median_months"] == 33.1  # middle of 15.4, 33.1 and "not reached" (counted as slowest)
    assert (typ["open_at_36_months"], typ["narrow_recovery"]) == (0.449, 0.725)


def test_findings_are_built_from_the_numbers(tmp_path):
    write_outputs(tmp_path)
    text = findings(load_public_data(tmp_path), firms(tmp_path))
    assert text[0].startswith("Against all federal cases, the model expects every case type to take longer")
    assert "PI 21.2 vs 12.3" in text[0]
    assert "None of the 3 public curves" in text[1]
    assert "PI cases still open at 12 months had a median of 9.2 months to go" in text[2]
    assert "3 of 3 are within 10 points" in text[3] and "is not robust" in text[3] and "69.2%" in text[3]
    assert "3M Combat Arms Earplug (105,688 of 266,324 cases)" in text[4]
    assert "court 17 E.D. North Carolina (0.03)" in text[5] and "other" not in text[5].split(";")[2]
    assert text[6].startswith("No public-data scenario breaks the coverage covenant")
    assert "The largest hit is Demo Firm" in text[6] and "borrowing base -" in text[6]


def test_pdf_has_every_section(tmp_path):
    write_outputs(tmp_path)
    pdf = render_public_pdf(load_public_data(tmp_path), firms(tmp_path), as_of=date(2026, 12, 13))
    assert pdf.startswith(b"%PDF")
    text = " ".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
    for heading in ["The answer in four questions", "The findings in numbers", "1. How long do cases take?",
                    "2. How much do cases recover?", "3. Where is the risk?", "4. What does it do to the loan?",
                    "What this means for a lender", "Appendix", "A1. Every test", "A6. Glossary"]:
        assert heading in text
    assert "Generated 2026-12-13" in text and "Johnson & Johnson Talcum Powder" in text
    assert "Demo Firm Alpha" in text and "Typical-MDL recovery for mass torts" in text


def test_summary_cards_and_notes(tmp_path):
    write_outputs(tmp_path)
    data = load_public_data(tmp_path)
    cards = summary_cards(data, firms(tmp_path))
    assert [c.question for c in cards] == ["How long do cases take?", "How much do cases recover?",
                                           "Where is the risk?", "What does it do to the loan?"]
    assert "3 to 6 times more spread out" in cards[0].answer and cards[0].confidence == "Strong"
    assert cards[1].confidence == "Moderate" and "69.2%" in cards[1].why_confident  # mass tort flips
    assert "0.0% to 96.7%" not in cards[2].answer and "4.6% to 96.7%" in cards[2].answer
    assert cards[3].confidence == "Illustrative" and cards[3].answer.startswith("No public-data scenario")
    notes = section_notes(data, firms(tmp_path))
    assert set(notes) == {"timing", "recovery", "risk", "loan"}
    assert "17.7 months left, not the model's 5.3" in notes["timing"] and "69.2%" in notes["recovery"]


def test_worked_example(tmp_path):
    write_outputs(tmp_path)
    rows = worked_example(load_public_data(tmp_path).inputs)
    assert [(r["case_type"], r["scenario"]) for r in rows] == [
        ("pi", "Current model"), ("pi", "Public recovery and timing"), ("mass_tort", "Current model"),
        ("mass_tort", "Public recovery and timing"), ("mass_tort", "Typical-MDL recovery for mass torts")]
    assert rows[0]["present_value"] == Decimal("51817.60")  # 100,000 x 65% / 1.12^2
    assert rows[4]["probability"] == pytest.approx(Decimal("0.725"), abs=Decimal("0.0001"))  # typical of 3 MDLs


def test_chart_labels_and_drawings():
    assert map_label("Depo-Provera (Depot Medroxyprogesterone Acetate) Products Liability Litigation") == "Depo-Provera"
    assert map_label("Davol, Inc./C.R. Bard, Inc., Polypropylene Hernia Mesh Products Liability Litigation") == \
        "Polypropylene Hernia Mesh"
    width = 500
    drawings = [
        charts.dumbbell([("PI", 21.2, 12.3, "model 8.9 months slower")], 0, 60, str, [0, 30, 60], width, "t"),
        charts.time_left([("PI", 12.7, 5.3, 9.2, 17.7), ("Class action", 26.5, 10.6, None, None)], width),
        charts.forest([("PI", "17 E.D. North Carolina", 0.028, 0.025, 0.031, "3C S.D. Florida")], width),
        charts.mdl_map([("3M", 0.04, 0.72, 105688, False), ("Zantac", 0.0, 0.0, 13481, True)], (0.78, 0.55), width),
        charts.coverage_bars([("Demo Firm Bravo", 1.5, [("Current model", 2.67, False),
                                                         ("Typical-MDL recovery for mass torts", 1.2, True)])], width),
    ]
    for d in drawings:
        assert d.width == width and d.height > 0 and d.contents


def test_main_writes_the_pdf(tmp_path, monkeypatch, capsys):
    """Uses the seeded database for the demo firms."""
    write_outputs(tmp_path)
    monkeypatch.setattr(pdf_module, "OUTPUT", tmp_path)
    path = tmp_path / "report.pdf"
    pdf_module.main(["--write", str(path)])
    assert path.read_bytes().startswith(b"%PDF")
    assert f"wrote {path}" in capsys.readouterr().out
