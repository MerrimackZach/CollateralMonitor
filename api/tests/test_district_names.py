"""Tests for validation/district_names.py (court names from the FJC codebook)."""

import district_names as dn

# Shaped like the codebook's text: two codes per line, the field after it starts with "(OFFICE)".
SAMPLE = """CIRCUIT
(CIRCUIT)
10 - Tenth Circuit
DISTRICT
(DISTRICT)
The code for the district where the case was filed.
CODES:
24 - West Virginia  - Northern 70 - Arizona
25 - West Virginia  - Southern 71 - California - Northern
3C - Florida - Southern 73 - California - Central
90 - District of Columbia 91 - Virgin Islands
-8 = Missing
OFFICE
(OFFICE)
ORIGIN
(ORIGIN)
12 - sixth reopen
"""


def test_short_names():
    assert dn.short_name("California - Northern ") == "N.D. California"
    assert dn.short_name("West Virginia  - Southern") == "S.D. West Virginia"
    assert dn.short_name("Arizona") == "D. Arizona"
    assert dn.short_name("District of Columbia") == "D. District of Columbia"


def test_parse_reads_both_columns_and_nothing_after_the_table():
    names = dn.parse(SAMPLE)
    assert names == {
        "24": "N.D. West Virginia", "70": "D. Arizona", "25": "S.D. West Virginia", "71": "N.D. California",
        "3C": "S.D. Florida", "73": "C.D. California", "90": "D. District of Columbia", "91": "D. Virgin Islands",
    }  # "10 - Tenth Circuit" (before) and "12 - sixth reopen" (after) are not districts


def test_main(tmp_path, monkeypatch, capsys):
    pdf, out = tmp_path / "codebook.pdf", tmp_path / "names.csv"
    assert dn.main(pdf, out) == 1  # no codebook yet
    pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(dn, "codebook_text", lambda path: SAMPLE)
    assert dn.main(pdf, out) == 1  # 8 codes is too few for the real table
    assert dn.main(pdf, out, min_codes=8) == 0
    assert out.read_text().splitlines()[:2] == ["code,name", "24,N.D. West Virginia"]
    assert "3C = S.D. Florida" in capsys.readouterr().out
