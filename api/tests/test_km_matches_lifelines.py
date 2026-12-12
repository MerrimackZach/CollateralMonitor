"""Part 1's own Kaplan-Meier function must agree with lifelines, the standard library
part 2 builds on. Also checks the new PROSE field is read by the IDB cleaning step."""

import compare_assumptions as ca
import idb_analysis as ia
import numpy as np
import pandas as pd
import pytest


def test_our_kaplan_meier_matches_lifelines():
    lifelines = pytest.importorskip("lifelines")
    rng = np.random.default_rng(7)
    months = pd.Series(np.round(rng.lognormal(2.5, 0.9, 2_000), 1))  # rounding makes ties
    ended = pd.Series(rng.random(2_000) < 0.7)  # about 30% still open

    ours = ca.kaplan_meier(months, ended)
    theirs = lifelines.KaplanMeierFitter().fit(months, event_observed=ended)

    expected = theirs.predict(ours["months"].tolist())
    assert ours["share_open"].to_numpy() == pytest.approx(np.asarray(expected), abs=1e-12)
    assert ca.km_median(ours) == pytest.approx(theirs.median_survival_time_)


def test_pro_se_field_is_read():
    row = {"DISTRICT": "71", "NOS": "350.0", "ORIGIN": "1.0", "CLASSACT": "-8.0", "DISP": "13.0",
           "JUDGMENT": "-8.0", "PROSE": "1.0", "MDLDOCK": "-8", "STATUSCD": "L", "FILEDATE": "2022-01-03",
           "TERMDATE": "2023-01-03", "TDATEUSE": "2023-01-01"}
    df = ia.clean(pd.DataFrame([row, {**row, "PROSE": "-8.0"}]))
    assert df["prose"].tolist()[0] == 1 and df["prose"].tolist()[1] == -8
