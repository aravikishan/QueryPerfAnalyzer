"""Model tests for QueryPerfAnalyzer."""

from __future__ import annotations

from models.schemas import QueryHistory, AnalysisResult, OptimizationTip, ExplainStep


def test_query_history_creation(db_session):
    """Can create and retrieve a QueryHistory record."""
    q = QueryHistory(
        raw_sql="SELECT * FROM test",
        normalized_sql="SELECT * FROM test",
        query_type="SELECT",
        table_count=1,
    )
    db_session.add(q)
    db_session.flush()
    assert q.id is not None
    assert q.query_id is not None
    assert q.submitted_at is not None


def test_query_history_to_dict(db_session):
    """to_dict returns expected keys."""
    q = QueryHistory(raw_sql="SELECT 1", query_type="SELECT", table_count=0)
    db_session.add(q)
    db_session.flush()
    d = q.to_dict()
    assert "query_id" in d
    assert "raw_sql" in d
    assert d["query_type"] == "SELECT"


def test_analysis_result_creation(db_session):
    """Can create an AnalysisResult linked to QueryHistory."""
    q = QueryHistory(raw_sql="SELECT * FROM t", query_type="SELECT", table_count=1)
    db_session.add(q)
    db_session.flush()

    ar = AnalysisResult(
        query_id=q.query_id,
        pattern_name="SELECT *",
        severity="warning",
        penalty=10,
        description="Select star detected",
    )
    db_session.add(ar)
    db_session.flush()
    assert ar.id is not None
    assert ar.result_id is not None


def test_optimization_tip_creation(db_session):
    """Can create an OptimizationTip."""
    q = QueryHistory(raw_sql="SELECT * FROM t", query_type="SELECT", table_count=1)
    db_session.add(q)
    db_session.flush()

    tip = OptimizationTip(
        query_id=q.query_id,
        category="rewrite",
        title="Use specific columns",
        explanation="Replace SELECT * with column names.",
        impact="medium",
    )
    db_session.add(tip)
    db_session.flush()
    assert tip.id is not None
    d = tip.to_dict()
    assert d["category"] == "rewrite"


def test_explain_step_creation(db_session):
    """Can create ExplainStep records."""
    q = QueryHistory(raw_sql="SELECT 1", query_type="SELECT", table_count=0)
    db_session.add(q)
    db_session.flush()

    step = ExplainStep(
        query_id=q.query_id,
        step_order=1,
        operation="FULL TABLE SCAN",
        detail="Scanning table",
        estimated_rows=1000,
        estimated_cost=50.0,
    )
    db_session.add(step)
    db_session.flush()
    d = step.to_dict()
    assert d["operation"] == "FULL TABLE SCAN"
    assert d["estimated_rows"] == 1000


def test_cascade_delete(db_session):
    """Deleting QueryHistory cascades to related records."""
    q = QueryHistory(raw_sql="SELECT * FROM x", query_type="SELECT", table_count=1)
    db_session.add(q)
    db_session.flush()

    db_session.add(AnalysisResult(
        query_id=q.query_id, pattern_name="test", severity="info",
        penalty=0, description="test",
    ))
    db_session.add(OptimizationTip(
        query_id=q.query_id, category="index", title="test",
        explanation="test",
    ))
    db_session.flush()

    db_session.delete(q)
    db_session.flush()

    remaining = db_session.query(AnalysisResult).filter_by(query_id=q.query_id).count()
    assert remaining == 0
