"""Tests for the role periods file (REQ-8.1)."""

from datetime import date

import pytest

from contribution_tool.periods import RolePeriod, load_periods, periods_file

TWO_PERIODS = """
[[period]]
name = "D2"
start = 2026-11-03
end = 2026-11-30
role_column = "rol_d2"

[[period]]
name = "D1"
start = 2026-09-29
end = 2026-11-02
role_column = "ROL_D1"
"""


def write(tmp_path, text):
    path = tmp_path / "periods.toml"
    path.write_text(text, encoding="utf-8")
    return path


def block(name="D1", start="2026-09-29", end="2026-11-02", role_column='"rol_d1"'):
    return (
        f'[[period]]\nname = "{name}"\nstart = {start}\nend = {end}\nrole_column = {role_column}\n'
    )


# REQ-8.1 — Periods are read from the config folder, in date order


def test_periods_are_read_in_date_order(tmp_path):
    periods = load_periods(write(tmp_path, TWO_PERIODS))
    assert periods == [
        RolePeriod("D1", date(2026, 9, 29), date(2026, 11, 2), "rol_d1"),
        RolePeriod("D2", date(2026, 11, 3), date(2026, 11, 30), "rol_d2"),
    ]


def test_one_period_is_enough_and_more_can_be_added(tmp_path):
    assert len(load_periods(write(tmp_path, block()))) == 1
    three = (
        block() + block("D2", "2026-11-03", "2026-11-30") + block("D3", "2026-12-01", "2027-01-08")
    )
    assert [p.name for p in load_periods(write(tmp_path, three))] == ["D1", "D2", "D3"]


def test_dates_in_quotes_are_accepted(tmp_path):
    (period,) = load_periods(write(tmp_path, block(start='"2026-09-29"', end='"2026-11-02"')))
    assert period.start == date(2026, 9, 29)


def test_file_lives_next_to_the_token(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert periods_file() == tmp_path / "contribution-tool" / "periods.toml"


def test_missing_file_shows_an_example(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"\[\[period\]\]"):
        load_periods(tmp_path / "periods.toml")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "no \\[\\[period\\]\\] block"),
        ("period = 3", "no \\[\\[period\\]\\] block"),
        ("[[period]\n", "periods.toml"),  # not valid TOML
        ('[[period]]\nname = "D1"\n', "missing: start, end, role_column"),
        (block(start="2026-11-03"), "ends before it starts"),
        (block(start="2026-09-29T10:00:00"), "start must be a date"),
        (block(end='"1 Kasım"'), "end must be a date"),
        (block(name=""), "1 to 20 characters"),
        (block(name="D1/2"), "1 to 20 characters"),
        (block(name="Birinci rol dönemi uzun"), "1 to 20 characters"),
        (block(role_column='" "'), "role_column is empty"),
        (block() + block("d1", "2026-11-03", "2026-11-30"), "must be different: d1"),
        (block() + block("D2", "2026-11-02", "2026-11-30"), "D1 and D2 overlap"),
    ],
)
def test_wrong_periods_are_refused(tmp_path, text, message):
    with pytest.raises(ValueError, match=message):
        load_periods(write(tmp_path, text))


def test_period_that_is_not_a_block_is_refused(tmp_path):
    with pytest.raises(ValueError, match="must be a \\[\\[period\\]\\] block"):
        load_periods(write(tmp_path, "period = [1, 2]"))
