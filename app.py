"""FastAPI application entry point for QueryPerfAnalyzer.

Initializes the database, registers routes, mounts static files,
and optionally seeds sample data. Does NOT call app.run().
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

import config
from models.database import init_db, SessionLocal
from models.schemas import QueryHistory
from routes.api import router as api_router
from routes.views import router as views_router


def _seed_data() -> None:
    """Load seed data if the database is empty."""
    db = SessionLocal()
    try:
        count = db.query(QueryHistory).count()
        if count > 0:
            return

        seed_path = config.SEED_DATA_PATH
        if not os.path.exists(seed_path):
            return

        with open(seed_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)

        from services.sql_analyzer import analyze_query
        from services.optimizer import generate_optimization_report
        from models.schemas import AnalysisResult, OptimizationTip, ExplainStep

        for entry in data.get("queries", []):
            sql = entry.get("sql", "")
            if not sql:
                continue

            report = analyze_query(sql)
            optimization = generate_optimization_report(
                sql=report.normalized_sql,
                tables=report.tables,
                where_columns=report.where_columns,
                join_columns=report.join_columns,
                findings=report.findings,
                score=report.score,
            )

            query_record = QueryHistory(
                raw_sql=sql,
                normalized_sql=report.normalized_sql,
                query_type=report.query_type,
                table_count=len(report.tables),
            )
            db.add(query_record)
            db.flush()

            for finding in report.findings:
                db.add(AnalysisResult(
                    query_id=query_record.query_id,
                    pattern_name=finding.pattern_name,
                    severity=finding.severity,
                    penalty=finding.penalty,
                    description=finding.description,
                    location=finding.location,
                ))

            all_tips = (
                optimization.get("index_suggestions", [])
                + optimization.get("rewrite_suggestions", [])
            )
            for tip in all_tips:
                db.add(OptimizationTip(
                    query_id=query_record.query_id,
                    category=tip["category"],
                    title=tip["title"],
                    explanation=tip["explanation"],
                    suggested_rewrite=tip.get("suggested_rewrite"),
                    suggested_index=tip.get("suggested_index"),
                    impact=tip.get("impact", "medium"),
                ))

            for step in report.explain_steps:
                db.add(ExplainStep(
                    query_id=query_record.query_id,
                    step_order=step["step_order"],
                    operation=step["operation"],
                    detail=step.get("detail", ""),
                    estimated_rows=step.get("estimated_rows", 0),
                    estimated_cost=step.get("estimated_cost", 0.0),
                ))

        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Startup / shutdown lifecycle."""
    init_db()
    _seed_data()
    yield


app = FastAPI(
    title=config.APP_NAME,
    description=config.APP_DESCRIPTION,
    version=config.APP_VERSION,
    lifespan=lifespan,
)

# Mount static files
app.mount(
    "/static",
    StaticFiles(directory="frontend/static"),
    name="static",
)

# Register routers
app.include_router(api_router)
app.include_router(views_router)
