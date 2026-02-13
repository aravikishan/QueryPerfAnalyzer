"""Optimization engine for QueryPerfAnalyzer.

Generates actionable optimization tips, index suggestions, and
query rewrite patterns based on analysis findings. All logic is local
-- no external API calls.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class OptimizationSuggestion:
    """A single optimization suggestion."""

    category: str
    title: str
    explanation: str
    suggested_rewrite: str | None = None
    suggested_index: str | None = None
    impact: str = "medium"  # low, medium, high

    def to_dict(self) -> dict:
        return {
            "category": self.category,
            "title": self.title,
            "explanation": self.explanation,
            "suggested_rewrite": self.suggested_rewrite,
            "suggested_index": self.suggested_index,
            "impact": self.impact,
        }


def suggest_indexes(tables: list[str], where_columns: list[str],
                    join_columns: list[str]) -> list[OptimizationSuggestion]:
    """Suggest indexes based on WHERE and JOIN columns."""
    suggestions: list[OptimizationSuggestion] = []

    # Group columns by table prefix
    table_columns: dict[str, list[str]] = {}
    all_cols = where_columns + join_columns
    for col in all_cols:
        if "." in col:
            parts = col.split(".", 1)
            tbl = parts[0]
            column = parts[1]
        else:
            tbl = tables[0] if tables else "table"
            column = col
        if tbl not in table_columns:
            table_columns[tbl] = []
        if column not in table_columns[tbl]:
            table_columns[tbl].append(column)

    for tbl, cols in table_columns.items():
        if len(cols) == 1:
            suggestions.append(OptimizationSuggestion(
                category="index",
                title=f"Create index on {tbl}.{cols[0]}",
                explanation=(
                    f"Column '{cols[0]}' is used in a WHERE or JOIN condition. "
                    f"An index would allow the database to locate matching rows "
                    f"without scanning the entire table."
                ),
                suggested_index=f"CREATE INDEX idx_{tbl}_{cols[0]} ON {tbl}({cols[0]});",
                impact="high",
            ))
        elif len(cols) > 1:
            col_list = ", ".join(cols)
            col_name = "_".join(cols[:3])
            suggestions.append(OptimizationSuggestion(
                category="index",
                title=f"Create composite index on {tbl}({col_list})",
                explanation=(
                    f"Columns {col_list} are used together in conditions. "
                    f"A composite index can satisfy multiple predicates in one "
                    f"lookup. Place the most selective column first."
                ),
                suggested_index=f"CREATE INDEX idx_{tbl}_{col_name} ON {tbl}({col_list});",
                impact="high",
            ))

    return suggestions


def suggest_rewrites(sql: str, findings: list) -> list[OptimizationSuggestion]:
    """Generate rewrite suggestions based on detected patterns."""
    suggestions: list[OptimizationSuggestion] = []

    for finding in findings:
        name = finding.pattern_name

        if name == "SELECT *":
            suggestions.append(OptimizationSuggestion(
                category="rewrite",
                title="Replace SELECT * with specific columns",
                explanation=(
                    "Selecting only needed columns reduces I/O and allows the "
                    "database to use covering indexes. Identify which columns "
                    "your application actually uses and list them explicitly."
                ),
                suggested_rewrite=(
                    "-- Before:\n"
                    "SELECT * FROM orders WHERE status = 'active'\n\n"
                    "-- After:\n"
                    "SELECT id, customer_id, total, status FROM orders WHERE status = 'active'"
                ),
                impact="medium",
            ))

        elif name == "Missing WHERE clause":
            suggestions.append(OptimizationSuggestion(
                category="rewrite",
                title="Add filtering conditions",
                explanation=(
                    "Full table scans are the most expensive operation. Add "
                    "WHERE conditions to filter data at the database level "
                    "rather than in application code."
                ),
                suggested_rewrite=(
                    "-- Before:\n"
                    "SELECT id, name FROM users\n\n"
                    "-- After:\n"
                    "SELECT id, name FROM users WHERE active = 1 LIMIT 100"
                ),
                impact="high",
            ))

        elif name == "Cartesian join":
            tables_in_sql = re.findall(
                r"\bFROM\s+([a-zA-Z_]\w*)", sql, re.IGNORECASE
            )
            t1 = tables_in_sql[0] if len(tables_in_sql) > 0 else "table1"
            t2 = tables_in_sql[1] if len(tables_in_sql) > 1 else "table2"
            suggestions.append(OptimizationSuggestion(
                category="rewrite",
                title="Add explicit JOIN condition",
                explanation=(
                    "A cartesian join produces M x N rows. Even small tables "
                    "can produce massive intermediate result sets. Always "
                    "specify how tables relate to each other."
                ),
                suggested_rewrite=(
                    f"-- Before:\n"
                    f"SELECT * FROM {t1}, {t2}\n\n"
                    f"-- After:\n"
                    f"SELECT t1.col1, t2.col2\n"
                    f"FROM {t1} t1\n"
                    f"JOIN {t2} t2 ON t1.id = t2.{t1}_id"
                ),
                impact="high",
            ))

        elif "Subquery in WHERE" in name:
            suggestions.append(OptimizationSuggestion(
                category="rewrite",
                title="Convert subquery to JOIN or CTE",
                explanation=(
                    "Subqueries in WHERE are often executed repeatedly. "
                    "Converting to a JOIN or CTE allows the optimizer to "
                    "choose the most efficient execution strategy."
                ),
                suggested_rewrite=(
                    "-- Before:\n"
                    "SELECT * FROM orders\n"
                    "WHERE customer_id IN (SELECT id FROM customers WHERE region = 'US')\n\n"
                    "-- After (JOIN):\n"
                    "SELECT o.* FROM orders o\n"
                    "JOIN customers c ON o.customer_id = c.id\n"
                    "WHERE c.region = 'US'\n\n"
                    "-- After (CTE):\n"
                    "WITH us_customers AS (\n"
                    "  SELECT id FROM customers WHERE region = 'US'\n"
                    ")\n"
                    "SELECT o.* FROM orders o\n"
                    "JOIN us_customers uc ON o.customer_id = uc.id"
                ),
                impact="high",
            ))

        elif "OR chain" in name:
            suggestions.append(OptimizationSuggestion(
                category="rewrite",
                title="Replace OR chain with IN clause",
                explanation=(
                    "Multiple OR conditions on the same column can be simplified "
                    "to an IN clause, which is easier to read and often optimized "
                    "better by the query planner."
                ),
                suggested_rewrite=(
                    "-- Before:\n"
                    "WHERE status = 'A' OR status = 'B' OR status = 'C'\n\n"
                    "-- After:\n"
                    "WHERE status IN ('A', 'B', 'C')"
                ),
                impact="medium",
            ))

        elif name == "LIKE with leading wildcard":
            suggestions.append(OptimizationSuggestion(
                category="rewrite",
                title="Use full-text search instead of leading wildcard",
                explanation=(
                    "Leading wildcards in LIKE prevent B-tree index usage. "
                    "Full-text search indexes are designed for substring matching "
                    "and are orders of magnitude faster on large datasets."
                ),
                suggested_rewrite=(
                    "-- Before:\n"
                    "WHERE name LIKE '%smith%'\n\n"
                    "-- After (PostgreSQL):\n"
                    "WHERE name ILIKE '%smith%'  -- with pg_trgm index\n"
                    "-- CREATE INDEX idx_name_trgm ON users USING gin(name gin_trgm_ops);\n\n"
                    "-- After (MySQL):\n"
                    "WHERE MATCH(name) AGAINST('smith' IN BOOLEAN MODE)\n"
                    "-- ALTER TABLE users ADD FULLTEXT INDEX ft_name (name);"
                ),
                impact="medium",
            ))

        elif name == "Missing LIMIT":
            suggestions.append(OptimizationSuggestion(
                category="rewrite",
                title="Add LIMIT to bound result set",
                explanation=(
                    "Unbounded queries can return millions of rows. Even if "
                    "your application only processes the first N rows, the "
                    "database still fetches and transfers all of them."
                ),
                suggested_rewrite=(
                    "-- Before:\n"
                    "SELECT id, name FROM products ORDER BY created_at DESC\n\n"
                    "-- After:\n"
                    "SELECT id, name FROM products ORDER BY created_at DESC LIMIT 100"
                ),
                impact="medium",
            ))

        elif name == "Implicit type conversion" or name == "Function on column in WHERE":
            suggestions.append(OptimizationSuggestion(
                category="rewrite",
                title="Move function from column to value side",
                explanation=(
                    "Applying functions to columns in WHERE prevents index usage. "
                    "The database must evaluate the function for every row. "
                    "Moving the transformation to the value side preserves index access."
                ),
                suggested_rewrite=(
                    "-- Before:\n"
                    "WHERE YEAR(created_at) = 2024\n\n"
                    "-- After:\n"
                    "WHERE created_at >= '2024-01-01' AND created_at < '2025-01-01'"
                ),
                impact="high",
            ))

    return suggestions


def generate_optimization_report(
    sql: str,
    tables: list[str],
    where_columns: list[str],
    join_columns: list[str],
    findings: list,
    score: int,
) -> dict:
    """Generate a complete optimization report.

    Returns a dict with index suggestions, rewrite suggestions,
    overall assessment, and priority actions.
    """
    index_tips = suggest_indexes(tables, where_columns, join_columns)
    rewrite_tips = suggest_rewrites(sql, findings)

    # Deduplicate tips by title
    seen_titles: set[str] = set()
    all_tips: list[OptimizationSuggestion] = []
    for tip in index_tips + rewrite_tips:
        if tip.title not in seen_titles:
            seen_titles.add(tip.title)
            all_tips.append(tip)

    # Overall assessment
    if score >= 90:
        assessment = "Excellent - This query follows best practices."
        grade = "A"
    elif score >= 75:
        assessment = "Good - Minor improvements possible."
        grade = "B"
    elif score >= 60:
        assessment = "Fair - Several optimization opportunities identified."
        grade = "C"
    elif score >= 40:
        assessment = "Poor - Significant performance issues detected."
        grade = "D"
    else:
        assessment = "Critical - Major redesign recommended."
        grade = "F"

    # Priority actions (high impact tips first)
    priority_actions = sorted(all_tips, key=lambda t: {"high": 0, "medium": 1, "low": 2}.get(t.impact, 1))

    return {
        "score": score,
        "grade": grade,
        "assessment": assessment,
        "total_tips": len(all_tips),
        "index_suggestions": [t.to_dict() for t in index_tips],
        "rewrite_suggestions": [t.to_dict() for t in rewrite_tips],
        "priority_actions": [t.to_dict() for t in priority_actions[:5]],
    }
