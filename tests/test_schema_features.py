import pandas as pd

from insurance_mlops.features import add_domain_features, build_preprocessor
from insurance_mlops.schema import validate

ROW = {"age": 40, "sex": "male", "bmi": 32.0, "children": 1, "smoker": "yes", "region": "southeast", "charges": 30000}


def test_valid_data_passes():
    assert validate(pd.DataFrame([ROW])).ok


def test_unknown_category_and_out_of_range_are_caught():
    bad = pd.DataFrame([{**ROW, "region": "mars", "age": 5}])
    report = validate(bad)
    assert not report.ok
    assert any("region" in e for e in report.errors)
    assert any("age" in e for e in report.errors)


def test_missing_column_is_caught():
    assert not validate(pd.DataFrame([ROW]).drop(columns="bmi")).ok


def test_domain_features():
    out = add_domain_features(pd.DataFrame([ROW]))
    assert out.loc[0, "is_smoker"] == 1
    assert out.loc[0, "is_obese"] == 1
    assert out.loc[0, "smoker_x_bmi"] == 32.0


def test_preprocessor_output_shape_is_stable():
    df = pd.DataFrame([ROW, {**ROW, "sex": "female", "smoker": "no", "region": "northwest"}])
    X = build_preprocessor().fit_transform(df)
    # 4 scaled numeric + sex + smoker + 4 regions + 2 flags
    assert X.shape == (2, 12)
