"""Unit tests for the shared date parser — no database needed."""
from datetime import date

from framework.common import parse_date


def test_parses_iso_format():
    assert parse_date("2026-01-10") == date(2026, 1, 10)


def test_parses_dd_mm_yyyy():
    assert parse_date("10/02/2026") == date(2026, 2, 10)


def test_parses_mm_dd_yyyy():
    assert parse_date("03-15-2026") == date(2026, 3, 15)


def test_rejects_garbage_date():
    assert parse_date("2026-13-45") is None


def test_rejects_none():
    assert parse_date(None) is None
