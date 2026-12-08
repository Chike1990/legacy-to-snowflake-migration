"""
Tests for each business rule in docs/reconciliation_contract.md, run
against the real generated SQL applied to the fixture — not a
reimplementation of the rules in Python.
"""
from sqlalchemy import text


def test_duplicate_client_merged_to_lowest_id(conn):
    row = conn.execute(
        text("select disposition, reason from audit.row_dispositions "
             "where source_table = 'clients' and row_id = 2")
    ).fetchone()
    assert row.disposition == "duplicate"
    assert "client_id 1" in row.reason


def test_missing_client_id_rejected(conn):
    rejected = conn.execute(
        text("select count(*) from audit.row_dispositions "
             "where source_table = 'clients' and disposition = 'rejected'")
    ).scalar()
    assert rejected == 1


def test_region_normalized_despite_whitespace_variants(conn):
    regions = dict(conn.execute(text("select client_id, region from target.clients")).fetchall())
    assert regions == {1: "Wellington", 3: "Auckland", 4: "Auckland"}


def test_orphan_case_rejected(conn):
    row = conn.execute(
        text("select disposition, reason from audit.row_dispositions "
             "where source_table = 'cases' and row_id = 4")
    ).fetchone()
    assert row.disposition == "rejected"
    assert row.reason == "orphan client reference"


def test_cases_remap_to_canonical_client_id(conn):
    # No fixture case references the duplicate client (id 2) directly,
    # but every accepted case's client_id must exist in target.clients.
    orphans = conn.execute(
        text("select count(*) from target.cases c "
             "left join target.clients cl on cl.client_id = c.client_id "
             "where cl.client_id is null")
    ).scalar()
    assert orphans == 0


def test_exact_duplicate_payment_not_double_counted(conn):
    disposition = conn.execute(
        text("select disposition from audit.row_dispositions "
             "where source_table = 'payments' and batch_id = 'B2' "
             "and row_id = (select row_id from landing.payments "
             "where batch_id = 'B2' and payment_id = 5001)")
    ).scalar()
    assert disposition == "duplicate"


def test_late_out_of_order_correction_is_stale(conn):
    disposition = conn.execute(
        text("select disposition from audit.row_dispositions "
             "where source_table = 'payments' and batch_id = 'B3' "
             "and row_id = (select row_id from landing.payments "
             "where batch_id = 'B3' and payment_id = 5003)")
    ).scalar()
    assert disposition == "stale"
    current_revision = conn.execute(
        text("select revision_number, amount_cents from target.payments where payment_id = 5003")
    ).fetchone()
    assert current_revision.revision_number == 2
    assert current_revision.amount_cents == 30000


def test_in_order_correction_supersedes(conn):
    current = conn.execute(
        text("select revision_number, amount_cents from target.payments where payment_id = 5002")
    ).fetchone()
    assert current.revision_number == 2
    assert current.amount_cents == 25000


def test_unpaid_rejections_have_reasons(conn):
    rows = conn.execute(
        text("select reason from audit.row_dispositions "
             "where source_table = 'payments' and disposition = 'rejected'")
    ).fetchall()
    assert len(rows) == 4
    assert all(r.reason for r in rows)


def test_target_total_matches_hand_calc(conn):
    total = conn.execute(text("select sum(amount_cents) from target.payments")).scalar()
    assert total == 74000
