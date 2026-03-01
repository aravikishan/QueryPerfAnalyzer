"""Service-layer tests for QueryPerfAnalyzer."""

from __future__ import annotations

from services.sql_analyzer import (
    analyze_query,
    normalize_sql,
    detect_query_type,
    extract_tables,
    extract_where_columns,
)
from services.optimizer import suggest_indexes, generate_optimization_report


def test_normalize_strips_comments():
    """Normalization removes SQL comments."""
    sql = "SELECT * -- get all\nFROM users /* main table */"
    result = normalize_sql(sql)
    assert "--" not in result
    assert "/*" not in result


def test_detect_query_type_select():
    assert detect_query_type("SELECT id FROM t") == "SELECT"


def test_detect_query_type_delete():
    assert detect_query_type("DELETE FROM t WHERE id = 1") == "DELETE"


def test_detect_query_type_insert():
    assert detect_query_type("INSERT INTO t (a) VALUES (1)") == "INSERT"


def test_extract_tables_simple():
    tables = extract_tables("SELECT * FROM users WHERE id = 1")
    assert "users" in tables


def test_extract_tables_join():
    tables = extract_tables("SELECT * FROM orders JOIN customers ON orders.cid = customers.id")
    assert "orders" in tables
    assert "customers" in tables


def test_extract_where_columns():
    cols = extract_where_columns("SELECT * FROM t WHERE status = 'active' AND age > 18")
    assert "status" in cols
    assert "age" in cols


def test_analyze_select_star():
    """Detect SELECT * anti-pattern."""
    report = analyze_query("SELECT * FROM users")
    patterns = [f.pattern_name for f in report.findings]
    assert "SELECT *" in patterns
    assert report.score < 100


def test_analyze_missing_where():
    """Detect missing WHERE clause."""
    report = analyze_query("SELECT id, name FROM large_table")
    patterns = [f.pattern_name for f in report.findings]
    assert "Missing WHERE clause" in patterns


def test_analyze_cartesian_join():
    """Detect cartesian join."""
    report = analyze_query("SELECT * FROM users, orders")
    patterns = [f.pattern_name for f in report.findings]
    assert any("artesian" in p or "Cartesian" in p for p in patterns)


def test_analyze_subquery_in_where():
    """Detect subquery in WHERE."""
    sql = "SELECT * FROM orders WHERE customer_id IN (SELECT id FROM customers WHERE region = 'US')"
    report = analyze_query(sql)
    patterns = [f.pattern_name for f in report.findings]
    assert any("Subquery" in p for p in patterns)


def test_analyze_leading_wildcard():
    """Detect LIKE with leading wildcard."""
    report = analyze_query("SELECT * FROM users WHERE name LIKE '%smith%'")
    patterns = [f.pattern_name for f in report.findings]
    assert any("LIKE" in p or "wildcard" in p for p in patterns)


def test_analyze_missing_limit():
    """Detect missing LIMIT."""
    report = analyze_query("SELECT id FROM events WHERE type = 'click'")
    patterns = [f.pattern_name for f in report.findings]
    assert "Missing LIMIT" in patterns


def test_analyze_implicit_conversion():
    """Detect CAST in WHERE clause."""
    sql = "SELECT * FROM orders WHERE CAST(created_at AS DATE) = '2024-01-01'"
    report = analyze_query(sql)
    patterns = [f.pattern_name for f in report.findings]
    assert any("conversion" in p.lower() or "function" in p.lower() for p in patterns)


def test_analyze_or_chain():
    """Detect OR chains that could use IN."""
    sql = "SELECT * FROM t WHERE status = 'A' OR status = 'B' OR status = 'C' OR status = 'D'"
    report = analyze_query(sql)
    patterns = [f.pattern_name for f in report.findings]
    assert any("OR" in p for p in patterns)


def test_analyze_good_query_high_score():
    """A well-formed query should score highly."""
    sql = "SELECT id, name, email FROM users WHERE active = 1 AND created_at > '2024-01-01' LIMIT 50"
    report = analyze_query(sql)
    assert report.score >= 80


def test_explain_plan_generated():
    """Analyze should produce explain steps."""
    report = analyze_query("SELECT id FROM orders WHERE total > 100")
    assert len(report.explain_steps) > 0
    assert report.explain_steps[0]["operation"] is not None


def test_suggest_indexes():
    """Index suggestions for WHERE columns."""
    tips = suggest_indexes(["users"], ["status", "age"], [])
    assert len(tips) > 0
    assert any("index" in t.category for t in tips)


def test_optimization_report():
    """Full optimization report generation."""
    report = analyze_query("SELECT * FROM orders WHERE id = 1")
    opt = generate_optimization_report(
        sql=report.normalized_sql,
        tables=report.tables,
        where_columns=report.where_columns,
        join_columns=report.join_columns,
        findings=report.findings,
        score=report.score,
    )
    assert "grade" in opt
    assert "assessment" in opt
    assert "index_suggestions" in opt
    assert "rewrite_suggestions" in opt
