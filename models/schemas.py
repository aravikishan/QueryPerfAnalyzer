"""SQLAlchemy ORM models for QueryPerfAnalyzer.

Models: AnalysisResult, QueryHistory, OptimizationTip
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime, ForeignKey,
)
from sqlalchemy.orm import relationship

from models.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex[:12]


class QueryHistory(Base):
    """Stores submitted SQL queries and their metadata."""

    __tablename__ = "query_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    query_id = Column(String(12), unique=True, nullable=False, default=_uuid)
    raw_sql = Column(Text, nullable=False)
    normalized_sql = Column(Text, nullable=True)
    query_type = Column(String(20), nullable=True)  # SELECT, INSERT, UPDATE, DELETE
    table_count = Column(Integer, default=0)
    submitted_at = Column(DateTime, default=_utcnow)

    # Relationships
    analysis_results = relationship(
        "AnalysisResult", back_populates="query", cascade="all, delete-orphan"
    )
    optimization_tips = relationship(
        "OptimizationTip", back_populates="query", cascade="all, delete-orphan"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "query_id": self.query_id,
            "raw_sql": self.raw_sql,
            "normalized_sql": self.normalized_sql,
            "query_type": self.query_type,
            "table_count": self.table_count,
            "submitted_at": self.submitted_at.isoformat() if self.submitted_at else None,
        }


class AnalysisResult(Base):
    """Stores individual analysis findings for a query."""

    __tablename__ = "analysis_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    result_id = Column(String(12), unique=True, nullable=False, default=_uuid)
    query_id = Column(String(12), ForeignKey("query_history.query_id"), nullable=False)
    pattern_name = Column(String(80), nullable=False)
    severity = Column(String(20), nullable=False, default="warning")
    penalty = Column(Integer, default=0)
    description = Column(Text, nullable=False)
    location = Column(String(200), nullable=True)
    detected_at = Column(DateTime, default=_utcnow)

    # Relationships
    query = relationship("QueryHistory", back_populates="analysis_results")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "result_id": self.result_id,
            "query_id": self.query_id,
            "pattern_name": self.pattern_name,
            "severity": self.severity,
            "penalty": self.penalty,
            "description": self.description,
            "location": self.location,
            "detected_at": self.detected_at.isoformat() if self.detected_at else None,
        }


class OptimizationTip(Base):
    """Stores optimization suggestions for a query."""

    __tablename__ = "optimization_tips"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tip_id = Column(String(12), unique=True, nullable=False, default=_uuid)
    query_id = Column(String(12), ForeignKey("query_history.query_id"), nullable=False)
    category = Column(String(50), nullable=False)
    title = Column(String(200), nullable=False)
    explanation = Column(Text, nullable=False)
    suggested_rewrite = Column(Text, nullable=True)
    suggested_index = Column(Text, nullable=True)
    impact = Column(String(20), default="medium")  # low, medium, high
    created_at = Column(DateTime, default=_utcnow)

    # Relationships
    query = relationship("QueryHistory", back_populates="optimization_tips")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "tip_id": self.tip_id,
            "query_id": self.query_id,
            "category": self.category,
            "title": self.title,
            "explanation": self.explanation,
            "suggested_rewrite": self.suggested_rewrite,
            "suggested_index": self.suggested_index,
            "impact": self.impact,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ExplainStep(Base):
    """Stores simulated EXPLAIN plan steps."""

    __tablename__ = "explain_steps"

    id = Column(Integer, primary_key=True, autoincrement=True)
    query_id = Column(String(12), ForeignKey("query_history.query_id"), nullable=False)
    step_order = Column(Integer, nullable=False)
    operation = Column(String(80), nullable=False)
    detail = Column(Text, nullable=True)
    estimated_rows = Column(Integer, default=0)
    estimated_cost = Column(Float, default=0.0)
    created_at = Column(DateTime, default=_utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "query_id": self.query_id,
            "step_order": self.step_order,
            "operation": self.operation,
            "detail": self.detail,
            "estimated_rows": self.estimated_rows,
            "estimated_cost": self.estimated_cost,
        }
