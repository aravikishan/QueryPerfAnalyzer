"""API routes for QueryPerfAnalyzer.

Endpoints:
  POST /api/analyze        Analyze a SQL query
  GET  /api/history        List analysis history
  GET  /api/history/{id}   Get single analysis by query_id
  GET  /api/tips           List all optimization tips
  GET  /api/stats          Dashboard statistics
  GET  /api/health         Health check
  DELETE /api/history/{id} Delete a history entry
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import func, desc

from models.database import get_db
from models.schemas import QueryHistory, AnalysisResult, OptimizationTip, ExplainStep
from services.sql_analyzer import analyze_query
from services.optimizer import generate_optimization_report
import config

router = APIRouter(prefix="/api", tags=["api"])


# ---- Request / Response models -------------------------------------------

class AnalyzeRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=config.MAX_QUERY_LENGTH)


class AnalyzeResponse(BaseModel):
    query_id: str
    query_type: str
    tables: list[str]
    score: int
    grade: str
    assessment: str
    findings: list[dict]
    explain_steps: list[dict]
    optimization: dict
    submitted_at: str


class HistoryItem(BaseModel):
    query_id: str
    raw_sql: str
    query_type: str | None
    score: int | None
    table_count: int
    submitted_at: str | None


class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    timestamp: str


# ---- Endpoints -----------------------------------------------------------

@router.post("/analyze", response_model=AnalyzeResponse)
def analyze_sql(req: AnalyzeRequest, db: Session = Depends(get_db)):
    """Analyze a SQL query for performance issues."""
    sql = req.sql.strip()
    if not sql:
        raise HTTPException(status_code=400, detail="SQL query cannot be empty.")

    # Run static analysis
    report = analyze_query(sql)

    # Generate optimization suggestions
    optimization = generate_optimization_report(
        sql=report.normalized_sql,
        tables=report.tables,
        where_columns=report.where_columns,
        join_columns=report.join_columns,
        findings=report.findings,
        score=report.score,
    )

    # Persist query history
    query_record = QueryHistory(
        raw_sql=sql,
        normalized_sql=report.normalized_sql,
        query_type=report.query_type,
        table_count=len(report.tables),
    )
    db.add(query_record)
    db.flush()

    # Persist findings
    for finding in report.findings:
        result_record = AnalysisResult(
            query_id=query_record.query_id,
            pattern_name=finding.pattern_name,
            severity=finding.severity,
            penalty=finding.penalty,
            description=finding.description,
            location=finding.location,
        )
        db.add(result_record)

    # Persist optimization tips
    all_tips = optimization.get("index_suggestions", []) + optimization.get("rewrite_suggestions", [])
    for tip in all_tips:
        tip_record = OptimizationTip(
            query_id=query_record.query_id,
            category=tip["category"],
            title=tip["title"],
            explanation=tip["explanation"],
            suggested_rewrite=tip.get("suggested_rewrite"),
            suggested_index=tip.get("suggested_index"),
            impact=tip.get("impact", "medium"),
        )
        db.add(tip_record)

    # Persist explain steps
    for step in report.explain_steps:
        step_record = ExplainStep(
            query_id=query_record.query_id,
            step_order=step["step_order"],
            operation=step["operation"],
            detail=step.get("detail", ""),
            estimated_rows=step.get("estimated_rows", 0),
            estimated_cost=step.get("estimated_cost", 0.0),
        )
        db.add(step_record)

    db.commit()
    db.refresh(query_record)

    return AnalyzeResponse(
        query_id=query_record.query_id,
        query_type=report.query_type,
        tables=report.tables,
        score=report.score,
        grade=optimization["grade"],
        assessment=optimization["assessment"],
        findings=[f for f in report.to_dict()["findings"]],
        explain_steps=report.explain_steps,
        optimization=optimization,
        submitted_at=query_record.submitted_at.isoformat(),
    )


@router.get("/history")
def list_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(config.HISTORY_PAGE_SIZE, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """List analysis history with pagination."""
    offset = (page - 1) * page_size
    total = db.query(func.count(QueryHistory.id)).scalar() or 0

    queries = (
        db.query(QueryHistory)
        .order_by(desc(QueryHistory.submitted_at))
        .offset(offset)
        .limit(page_size)
        .all()
    )

    items = []
    for q in queries:
        # Get score from findings
        findings = db.query(AnalysisResult).filter_by(query_id=q.query_id).all()
        total_penalty = sum(f.penalty for f in findings)
        score = max(0, 100 - total_penalty)
        items.append({
            **q.to_dict(),
            "score": score,
            "finding_count": len(findings),
        })

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.get("/history/{query_id}")
def get_history_detail(query_id: str, db: Session = Depends(get_db)):
    """Get detailed analysis for a specific query."""
    query_record = (
        db.query(QueryHistory).filter_by(query_id=query_id).first()
    )
    if not query_record:
        raise HTTPException(status_code=404, detail="Query not found.")

    findings = db.query(AnalysisResult).filter_by(query_id=query_id).all()
    tips = db.query(OptimizationTip).filter_by(query_id=query_id).all()
    explain_steps = (
        db.query(ExplainStep)
        .filter_by(query_id=query_id)
        .order_by(ExplainStep.step_order)
        .all()
    )

    total_penalty = sum(f.penalty for f in findings)
    score = max(0, 100 - total_penalty)

    return {
        "query": query_record.to_dict(),
        "score": score,
        "findings": [f.to_dict() for f in findings],
        "tips": [t.to_dict() for t in tips],
        "explain_steps": [s.to_dict() for s in explain_steps],
    }


@router.delete("/history/{query_id}")
def delete_history(query_id: str, db: Session = Depends(get_db)):
    """Delete a history entry and associated data."""
    query_record = (
        db.query(QueryHistory).filter_by(query_id=query_id).first()
    )
    if not query_record:
        raise HTTPException(status_code=404, detail="Query not found.")
    db.delete(query_record)
    db.commit()
    return {"status": "deleted", "query_id": query_id}


@router.get("/tips")
def list_tips(
    category: str | None = None,
    impact: str | None = None,
    db: Session = Depends(get_db),
):
    """List all optimization tips, optionally filtered."""
    query = db.query(OptimizationTip)
    if category:
        query = query.filter_by(category=category)
    if impact:
        query = query.filter_by(impact=impact)
    tips = query.order_by(desc(OptimizationTip.created_at)).limit(100).all()
    return {"tips": [t.to_dict() for t in tips]}


@router.get("/stats")
def dashboard_stats(db: Session = Depends(get_db)):
    """Dashboard statistics for the frontend."""
    total_queries = db.query(func.count(QueryHistory.id)).scalar() or 0
    total_findings = db.query(func.count(AnalysisResult.id)).scalar() or 0
    total_tips = db.query(func.count(OptimizationTip.id)).scalar() or 0

    # Average score across all queries
    all_queries = db.query(QueryHistory).all()
    scores: list[int] = []
    for q in all_queries:
        findings = db.query(AnalysisResult).filter_by(query_id=q.query_id).all()
        total_penalty = sum(f.penalty for f in findings)
        scores.append(max(0, 100 - total_penalty))

    avg_score = round(sum(scores) / len(scores), 1) if scores else 0

    # Most common issues
    pattern_counts = (
        db.query(AnalysisResult.pattern_name, func.count(AnalysisResult.id).label("cnt"))
        .group_by(AnalysisResult.pattern_name)
        .order_by(desc("cnt"))
        .limit(10)
        .all()
    )

    # Recent analyses (last 5)
    recent = (
        db.query(QueryHistory)
        .order_by(desc(QueryHistory.submitted_at))
        .limit(5)
        .all()
    )
    recent_items = []
    for q in recent:
        findings = db.query(AnalysisResult).filter_by(query_id=q.query_id).all()
        total_penalty = sum(f.penalty for f in findings)
        score = max(0, 100 - total_penalty)
        recent_items.append({
            "query_id": q.query_id,
            "query_type": q.query_type,
            "table_count": q.table_count,
            "score": score,
            "finding_count": len(findings),
            "submitted_at": q.submitted_at.isoformat() if q.submitted_at else None,
        })

    # Score distribution
    distribution = {"A (90-100)": 0, "B (75-89)": 0, "C (60-74)": 0, "D (40-59)": 0, "F (0-39)": 0}
    for s in scores:
        if s >= 90:
            distribution["A (90-100)"] += 1
        elif s >= 75:
            distribution["B (75-89)"] += 1
        elif s >= 60:
            distribution["C (60-74)"] += 1
        elif s >= 40:
            distribution["D (40-59)"] += 1
        else:
            distribution["F (0-39)"] += 1

    return {
        "total_queries": total_queries,
        "total_findings": total_findings,
        "total_tips": total_tips,
        "average_score": avg_score,
        "common_issues": [
            {"pattern": name, "count": cnt} for name, cnt in pattern_counts
        ],
        "recent_analyses": recent_items,
        "score_distribution": distribution,
    }


@router.get("/health", response_model=HealthResponse)
def health_check():
    """Application health check."""
    return HealthResponse(
        status="healthy",
        app=config.APP_NAME,
        version=config.APP_VERSION,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
