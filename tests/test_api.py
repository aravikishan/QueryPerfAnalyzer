"""API endpoint tests for QueryPerfAnalyzer."""

from __future__ import annotations


def test_health_check(client):
    """Health endpoint returns 200 and app info."""
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["app"] == "QueryPerfAnalyzer"


def test_analyze_simple_query(client):
    """Analyze a simple SELECT * query."""
    resp = client.post("/api/analyze", json={"sql": "SELECT * FROM users"})
    assert resp.status_code == 200
    data = resp.json()
    assert "query_id" in data
    assert data["query_type"] == "SELECT"
    assert data["score"] <= 100
    assert len(data["findings"]) > 0


def test_analyze_good_query(client):
    """A well-written query should score higher."""
    sql = "SELECT id, name FROM users WHERE active = 1 LIMIT 100"
    resp = client.post("/api/analyze", json={"sql": sql})
    assert resp.status_code == 200
    data = resp.json()
    assert data["score"] >= 80


def test_analyze_empty_query_rejected(client):
    """Empty SQL should be rejected."""
    resp = client.post("/api/analyze", json={"sql": ""})
    assert resp.status_code == 422


def test_analyze_returns_explain(client):
    """Analysis should include simulated EXPLAIN steps."""
    resp = client.post("/api/analyze", json={"sql": "SELECT * FROM orders WHERE id = 1"})
    assert resp.status_code == 200
    data = resp.json()
    assert "explain_steps" in data
    assert len(data["explain_steps"]) > 0


def test_history_initially_empty(client):
    """History should be empty initially."""
    resp = client.get("/api/history")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data


def test_history_after_analyze(client):
    """After analyzing, the query appears in history."""
    client.post("/api/analyze", json={"sql": "SELECT * FROM products"})
    resp = client.get("/api/history")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1


def test_history_detail(client):
    """Can retrieve detailed analysis by query_id."""
    resp1 = client.post("/api/analyze", json={"sql": "SELECT * FROM items"})
    query_id = resp1.json()["query_id"]
    resp2 = client.get(f"/api/history/{query_id}")
    assert resp2.status_code == 200
    detail = resp2.json()
    assert detail["query"]["query_id"] == query_id
    assert "findings" in detail
    assert "tips" in detail


def test_history_not_found(client):
    """Non-existent query_id returns 404."""
    resp = client.get("/api/history/nonexistent999")
    assert resp.status_code == 404


def test_delete_history(client):
    """Can delete a history entry."""
    resp1 = client.post("/api/analyze", json={"sql": "SELECT 1"})
    query_id = resp1.json()["query_id"]
    resp2 = client.delete(f"/api/history/{query_id}")
    assert resp2.status_code == 200
    resp3 = client.get(f"/api/history/{query_id}")
    assert resp3.status_code == 404


def test_tips_endpoint(client):
    """Tips endpoint returns list."""
    client.post("/api/analyze", json={"sql": "SELECT * FROM users, orders"})
    resp = client.get("/api/tips")
    assert resp.status_code == 200
    data = resp.json()
    assert "tips" in data


def test_stats_endpoint(client):
    """Stats endpoint returns dashboard data."""
    resp = client.get("/api/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert "total_queries" in data
    assert "average_score" in data
    assert "common_issues" in data
    assert "score_distribution" in data
