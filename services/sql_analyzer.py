"""SQL static analysis engine for QueryPerfAnalyzer.

Parses SQL queries using regex and pattern-matching to detect common
performance anti-patterns. No external APIs -- all analysis is local.

Detected patterns:
  - SELECT * (recommend specific columns)
  - Missing WHERE clause on data-reading queries
  - Cartesian joins (missing JOIN condition)
  - Subqueries in WHERE clause (suggest JOIN/CTE)
  - OR chains (suggest IN clause)
  - LIKE with leading wildcard (no index use)
  - Missing LIMIT on unbounded SELECT queries
  - Implicit type conversions (CAST/CONVERT in WHERE)
  - SELECT DISTINCT * anti-pattern
  - Nested subqueries (depth > 1)
  - UNION without ALL (unnecessary sort)
  - ORDER BY ordinal position
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Finding:
    """A single analysis finding."""

    pattern_name: str
    severity: str  # critical, warning, info, suggestion
    penalty: int
    description: str
    location: Optional[str] = None
    suggested_fix: Optional[str] = None


@dataclass
class AnalysisReport:
    """Complete analysis report for a SQL query."""

    raw_sql: str
    normalized_sql: str
    query_type: str
    tables: list[str] = field(default_factory=list)
    columns_referenced: list[str] = field(default_factory=list)
    where_columns: list[str] = field(default_factory=list)
    join_columns: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    score: int = 100
    explain_steps: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "raw_sql": self.raw_sql,
            "normalized_sql": self.normalized_sql,
            "query_type": self.query_type,
            "tables": self.tables,
            "columns_referenced": self.columns_referenced,
            "where_columns": self.where_columns,
            "join_columns": self.join_columns,
            "findings": [
                {
                    "pattern_name": f.pattern_name,
                    "severity": f.severity,
                    "penalty": f.penalty,
                    "description": f.description,
                    "location": f.location,
                    "suggested_fix": f.suggested_fix,
                }
                for f in self.findings
            ],
            "score": self.score,
            "total_findings": len(self.findings),
            "explain_steps": self.explain_steps,
        }


# ---- Normalization helpers ------------------------------------------------

def normalize_sql(sql: str) -> str:
    """Normalize SQL for analysis: collapse whitespace, strip comments."""
    # Remove single-line comments
    sql = re.sub(r"--[^\n]*", "", sql)
    # Remove multi-line comments
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
    # Collapse whitespace
    sql = re.sub(r"\s+", " ", sql).strip()
    return sql


def detect_query_type(sql: str) -> str:
    """Detect the primary statement type."""
    upper = sql.strip().upper()
    for keyword in ("SELECT", "INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "MERGE"):
        if upper.startswith(keyword):
            return keyword
    return "UNKNOWN"


def extract_tables(sql: str) -> list[str]:
    """Extract table names from FROM and JOIN clauses."""
    tables: list[str] = []
    normalized = sql.upper()

    # FROM clause tables
    from_pattern = re.compile(
        r"\bFROM\s+([a-zA-Z_][a-zA-Z0-9_.]*(?:\s+(?:AS\s+)?[a-zA-Z_][a-zA-Z0-9_]*)?)",
        re.IGNORECASE,
    )
    for match in from_pattern.finditer(sql):
        raw = match.group(1).strip().split()[0]
        tables.append(raw.lower())

    # JOIN clause tables
    join_pattern = re.compile(
        r"\bJOIN\s+([a-zA-Z_][a-zA-Z0-9_.]*)",
        re.IGNORECASE,
    )
    for match in join_pattern.finditer(sql):
        tables.append(match.group(1).strip().lower())

    # Comma-separated tables in FROM
    from_block = re.search(
        r"\bFROM\s+(.*?)(?:\bWHERE\b|\bGROUP\b|\bORDER\b|\bLIMIT\b|\bHAVING\b|$)",
        sql,
        re.IGNORECASE | re.DOTALL,
    )
    if from_block:
        block_text = from_block.group(1)
        if "," in block_text and "JOIN" not in block_text.upper():
            parts = block_text.split(",")
            for part in parts:
                tname = part.strip().split()[0] if part.strip() else ""
                if tname and re.match(r"^[a-zA-Z_]", tname):
                    tname_lower = tname.lower()
                    if tname_lower not in tables:
                        tables.append(tname_lower)

    # Deduplicate preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for t in tables:
        if t not in seen:
            seen.add(t)
            unique.append(t)
    return unique


def extract_where_columns(sql: str) -> list[str]:
    """Extract column names used in WHERE clause conditions."""
    columns: list[str] = []
    where_match = re.search(
        r"\bWHERE\s+(.*?)(?:\bGROUP\b|\bORDER\b|\bLIMIT\b|\bHAVING\b|$)",
        sql,
        re.IGNORECASE | re.DOTALL,
    )
    if where_match:
        where_clause = where_match.group(1)
        # Match column names before comparison operators
        col_pattern = re.compile(
            r"([a-zA-Z_][a-zA-Z0-9_.]*?)\s*(?:=|!=|<>|>=|<=|>|<|\bLIKE\b|\bIN\b|\bBETWEEN\b|\bIS\b)",
            re.IGNORECASE,
        )
        for m in col_pattern.finditer(where_clause):
            col = m.group(1).strip().lower()
            keywords = {"and", "or", "not", "exists", "select", "from", "where", "case", "when", "then", "else", "end"}
            if col not in keywords and col not in columns:
                columns.append(col)
    return columns


def extract_join_columns(sql: str) -> list[str]:
    """Extract column names used in JOIN ON conditions."""
    columns: list[str] = []
    on_pattern = re.compile(
        r"\bON\s+(.*?)(?:\bWHERE\b|\bJOIN\b|\bGROUP\b|\bORDER\b|\bLIMIT\b|$)",
        re.IGNORECASE | re.DOTALL,
    )
    for match in on_pattern.finditer(sql):
        on_clause = match.group(1)
        col_pattern = re.compile(r"([a-zA-Z_][a-zA-Z0-9_.]*?)\s*=", re.IGNORECASE)
        for m in col_pattern.finditer(on_clause):
            col = m.group(1).strip().lower()
            if col not in columns:
                columns.append(col)
        eq_pattern = re.compile(r"=\s*([a-zA-Z_][a-zA-Z0-9_.]*)", re.IGNORECASE)
        for m in eq_pattern.finditer(on_clause):
            col = m.group(1).strip().lower()
            if col not in columns:
                columns.append(col)
    return columns


# ---- Pattern detectors ----------------------------------------------------

def _detect_select_star(sql: str, findings: list[Finding]) -> None:
    """Detect SELECT * usage."""
    pattern = re.compile(r"\bSELECT\s+(\bDISTINCT\s+)?\*", re.IGNORECASE)
    match = pattern.search(sql)
    if match:
        is_distinct = bool(match.group(1))
        if is_distinct:
            findings.append(Finding(
                pattern_name="SELECT DISTINCT *",
                severity="critical",
                penalty=12,
                description=(
                    "SELECT DISTINCT * retrieves all columns and then removes "
                    "duplicates. This is almost always a sign of a missing JOIN "
                    "condition or incorrect query logic. It causes a full table "
                    "scan plus an expensive sort/hash operation."
                ),
                location=match.group(0),
                suggested_fix="Specify only the columns you need and review JOIN conditions.",
            ))
        else:
            findings.append(Finding(
                pattern_name="SELECT *",
                severity="warning",
                penalty=10,
                description=(
                    "SELECT * retrieves all columns from the table, including "
                    "those not needed by the application. This increases I/O, "
                    "network transfer, and prevents covering index optimization."
                ),
                location=match.group(0),
                suggested_fix="Replace SELECT * with specific column names.",
            ))


def _detect_missing_where(sql: str, query_type: str, findings: list[Finding]) -> None:
    """Detect missing WHERE clause on SELECT/UPDATE/DELETE."""
    if query_type not in ("SELECT", "UPDATE", "DELETE"):
        return
    has_where = re.search(r"\bWHERE\b", sql, re.IGNORECASE)
    if not has_where:
        if query_type == "SELECT":
            findings.append(Finding(
                pattern_name="Missing WHERE clause",
                severity="warning",
                penalty=15,
                description=(
                    "This SELECT query has no WHERE clause and will perform a "
                    "full table scan. On large tables this can be extremely slow "
                    "and consume excessive memory."
                ),
                location="Full query",
                suggested_fix="Add a WHERE clause to filter rows, or add LIMIT to restrict result size.",
            ))
        else:
            findings.append(Finding(
                pattern_name=f"Missing WHERE on {query_type}",
                severity="critical",
                penalty=15,
                description=(
                    f"This {query_type} statement has no WHERE clause and will "
                    f"affect every row in the table. This is usually unintentional "
                    f"and can cause catastrophic data loss or corruption."
                ),
                location="Full query",
                suggested_fix=f"Add a WHERE clause to target specific rows for {query_type}.",
            ))


def _detect_cartesian_join(sql: str, tables: list[str], findings: list[Finding]) -> None:
    """Detect cartesian joins (multiple tables in FROM without JOIN condition)."""
    upper = sql.upper()
    has_explicit_join = bool(re.search(r"\bJOIN\b", upper))

    if has_explicit_join:
        return

    if len(tables) >= 2:
        # Multiple tables in FROM without JOIN => cross join
        from_match = re.search(
            r"\bFROM\s+(.*?)(?:\bWHERE\b|\bGROUP\b|\bORDER\b|\bLIMIT\b|$)",
            sql, re.IGNORECASE | re.DOTALL,
        )
        if from_match and "," in from_match.group(1):
            # Check if WHERE has a join condition
            where_match = re.search(r"\bWHERE\b", sql, re.IGNORECASE)
            if not where_match:
                findings.append(Finding(
                    pattern_name="Cartesian join",
                    severity="critical",
                    penalty=25,
                    description=(
                        f"Tables {', '.join(tables)} are listed in FROM without a "
                        f"JOIN condition. This produces a cartesian product where "
                        f"every row of one table is paired with every row of the "
                        f"other, potentially generating billions of rows."
                    ),
                    location=from_match.group(0),
                    suggested_fix=(
                        "Use explicit JOIN syntax with an ON clause, e.g.: "
                        f"FROM {tables[0]} JOIN {tables[1]} ON {tables[0]}.id = {tables[1]}.{tables[0]}_id"
                    ),
                ))
            else:
                # Has WHERE but using old-style join syntax
                findings.append(Finding(
                    pattern_name="Implicit join syntax",
                    severity="info",
                    penalty=4,
                    description=(
                        "Using comma-separated tables with WHERE for join conditions "
                        "(SQL-89 style) is harder to read and maintain. "
                        "Modern ANSI JOIN syntax is preferred."
                    ),
                    location=from_match.group(0),
                    suggested_fix="Convert to explicit JOIN ... ON syntax for clarity.",
                ))


def _detect_subquery_in_where(sql: str, findings: list[Finding]) -> None:
    """Detect subqueries in WHERE clause."""
    where_match = re.search(
        r"\bWHERE\s+(.*)",
        sql,
        re.IGNORECASE | re.DOTALL,
    )
    if not where_match:
        return
    where_clause = where_match.group(1)
    subquery_pattern = re.compile(r"\bIN\s*\(\s*SELECT\b", re.IGNORECASE)
    exists_pattern = re.compile(r"\bEXISTS\s*\(\s*SELECT\b", re.IGNORECASE)
    scalar_pattern = re.compile(r"(?:=|!=|<>|>|<|>=|<=)\s*\(\s*SELECT\b", re.IGNORECASE)

    found_in = subquery_pattern.search(where_clause)
    found_exists = exists_pattern.search(where_clause)
    found_scalar = scalar_pattern.search(where_clause)

    if found_in:
        findings.append(Finding(
            pattern_name="Subquery in WHERE (IN)",
            severity="warning",
            penalty=12,
            description=(
                "Using a subquery with IN in the WHERE clause can force the "
                "database to execute the subquery for each row in the outer query. "
                "This often results in O(n*m) complexity."
            ),
            location=found_in.group(0),
            suggested_fix=(
                "Rewrite using a JOIN or CTE: \n"
                "  WITH sub AS (SELECT ...) \n"
                "  SELECT ... FROM main JOIN sub ON main.col = sub.col"
            ),
        ))

    if found_exists:
        findings.append(Finding(
            pattern_name="Subquery in WHERE (EXISTS)",
            severity="info",
            penalty=5,
            description=(
                "EXISTS subquery detected. While EXISTS is often efficient with "
                "proper indexing, consider whether a JOIN would be clearer and "
                "allow better optimization."
            ),
            location=found_exists.group(0),
            suggested_fix="Consider rewriting as a JOIN if the subquery is complex.",
        ))

    if found_scalar:
        findings.append(Finding(
            pattern_name="Scalar subquery in WHERE",
            severity="warning",
            penalty=12,
            description=(
                "A scalar subquery in the WHERE clause is evaluated for comparison. "
                "If this subquery is correlated (references outer table), it will "
                "execute once per outer row."
            ),
            location=found_scalar.group(0),
            suggested_fix="Move the subquery to a JOIN or CTE for better performance.",
        ))


def _detect_or_chain(sql: str, findings: list[Finding]) -> None:
    """Detect chains of OR conditions that could use IN."""
    where_match = re.search(
        r"\bWHERE\s+(.*?)(?:\bGROUP\b|\bORDER\b|\bLIMIT\b|$)",
        sql,
        re.IGNORECASE | re.DOTALL,
    )
    if not where_match:
        return
    where_clause = where_match.group(1)

    # Find patterns like: col = 'a' OR col = 'b' OR col = 'c'
    or_count = len(re.findall(r"\bOR\b", where_clause, re.IGNORECASE))
    if or_count >= 2:
        # Check if ORs reference the same column
        eq_pattern = re.compile(
            r"([a-zA-Z_][a-zA-Z0-9_.]*?)\s*=\s*(?:\'[^\']*\'|\d+)",
            re.IGNORECASE,
        )
        cols = [m.group(1).strip().lower() for m in eq_pattern.finditer(where_clause)]
        from collections import Counter
        col_counts = Counter(cols)
        for col, count in col_counts.items():
            if count >= 3:
                findings.append(Finding(
                    pattern_name="OR chain (replaceable with IN)",
                    severity="warning",
                    penalty=8,
                    description=(
                        f"Column '{col}' is compared with = across {count} OR conditions. "
                        f"The optimizer may not efficiently use indexes with OR chains. "
                        f"Using IN() is cleaner and often optimized better."
                    ),
                    location=f"WHERE clause: {count} OR conditions on {col}",
                    suggested_fix=f"Replace with: {col} IN (value1, value2, ...)",
                ))
                break
        else:
            if or_count >= 3:
                findings.append(Finding(
                    pattern_name="Complex OR chain",
                    severity="info",
                    penalty=8,
                    description=(
                        f"WHERE clause contains {or_count} OR conditions across "
                        f"different columns. This can prevent index usage as the "
                        f"optimizer may fall back to a full scan."
                    ),
                    location=f"WHERE clause: {or_count} OR conditions",
                    suggested_fix="Consider breaking into UNION ALL of simpler queries with individual indexes.",
                ))


def _detect_leading_wildcard(sql: str, findings: list[Finding]) -> None:
    """Detect LIKE with leading wildcard (prevents index usage)."""
    pattern = re.compile(
        r"\bLIKE\s+\'%[^\']+\'",
        re.IGNORECASE,
    )
    matches = pattern.findall(sql)
    if matches:
        findings.append(Finding(
            pattern_name="LIKE with leading wildcard",
            severity="warning",
            penalty=10,
            description=(
                "LIKE patterns starting with '%' cannot use B-tree indexes. "
                "The database must scan every row to check for matches. "
                f"Found: {matches[0]}"
            ),
            location=matches[0],
            suggested_fix=(
                "Options: (1) Use a full-text search index, "
                "(2) If possible, use LIKE 'pattern%' instead, "
                "(3) Consider a trigram index (pg_trgm in PostgreSQL)."
            ),
        ))


def _detect_missing_limit(sql: str, query_type: str, findings: list[Finding]) -> None:
    """Detect SELECT queries without LIMIT."""
    if query_type != "SELECT":
        return
    has_limit = re.search(r"\bLIMIT\b", sql, re.IGNORECASE)
    has_top = re.search(r"\bTOP\s+\d+", sql, re.IGNORECASE)
    has_fetch = re.search(r"\bFETCH\s+(FIRST|NEXT)", sql, re.IGNORECASE)
    has_aggregation = re.search(r"\b(COUNT|SUM|AVG|MIN|MAX)\s*\(", sql, re.IGNORECASE)
    has_group_by = re.search(r"\bGROUP\s+BY\b", sql, re.IGNORECASE)

    if not has_limit and not has_top and not has_fetch:
        if not has_aggregation or has_group_by:
            findings.append(Finding(
                pattern_name="Missing LIMIT",
                severity="info",
                penalty=7,
                description=(
                    "This query has no row limit (LIMIT/TOP/FETCH). On large "
                    "tables, this could return millions of rows, consuming memory "
                    "and network bandwidth."
                ),
                location="Full query",
                suggested_fix="Add LIMIT to restrict result set size: SELECT ... LIMIT 100",
            ))


def _detect_implicit_conversion(sql: str, findings: list[Finding]) -> None:
    """Detect potential implicit type conversions in WHERE."""
    where_match = re.search(
        r"\bWHERE\s+(.*)",
        sql,
        re.IGNORECASE | re.DOTALL,
    )
    if not where_match:
        return
    where_clause = where_match.group(1)

    cast_pattern = re.compile(
        r"\b(?:CAST|CONVERT)\s*\(\s*([a-zA-Z_][a-zA-Z0-9_.]*)\b",
        re.IGNORECASE,
    )
    matches = cast_pattern.findall(where_clause)
    if matches:
        findings.append(Finding(
            pattern_name="Implicit type conversion",
            severity="warning",
            penalty=9,
            description=(
                f"CAST/CONVERT on column '{matches[0]}' in WHERE clause prevents "
                f"index usage. The database must apply the function to every row "
                f"before comparing."
            ),
            location=f"CAST/CONVERT on {matches[0]}",
            suggested_fix=(
                "Convert the comparison value instead of the column: \n"
                f"  Instead of: WHERE CAST({matches[0]} AS ...) = value \n"
                f"  Use: WHERE {matches[0]} = CAST(value AS ...)"
            ),
        ))

    # Function on column in WHERE
    func_pattern = re.compile(
        r"\b(UPPER|LOWER|TRIM|LTRIM|RTRIM|YEAR|MONTH|DAY|DATE|SUBSTRING|LEFT|RIGHT)"
        r"\s*\(\s*([a-zA-Z_][a-zA-Z0-9_.]*)\b",
        re.IGNORECASE,
    )
    func_matches = func_pattern.findall(where_clause)
    if func_matches:
        func_name, col_name = func_matches[0]
        findings.append(Finding(
            pattern_name="Function on column in WHERE",
            severity="warning",
            penalty=9,
            description=(
                f"Function {func_name.upper()}() applied to column '{col_name}' in "
                f"WHERE clause. This prevents index usage as the database must "
                f"evaluate the function for every row."
            ),
            location=f"{func_name.upper()}({col_name})",
            suggested_fix=(
                f"Apply the function to the comparison value instead, or "
                f"create a functional/computed index on {func_name.upper()}({col_name})."
            ),
        ))


def _detect_nested_subquery(sql: str, findings: list[Finding]) -> None:
    """Detect deeply nested subqueries (depth > 1)."""
    depth = 0
    max_depth = 0
    in_select = False
    upper = sql.upper()
    i = 0
    while i < len(upper):
        if upper[i:i + 6] == "SELECT":
            if depth > 0:
                in_select = True
            depth += 1
            max_depth = max(max_depth, depth)
            i += 6
        elif upper[i] == "(" and i + 1 < len(upper):
            # Check if this paren starts a subquery
            rest = upper[i + 1:].lstrip()
            if rest.startswith("SELECT"):
                depth += 1
                max_depth = max(max_depth, depth)
            i += 1
        elif upper[i] == ")":
            if depth > 1:
                depth -= 1
            i += 1
        else:
            i += 1

    if max_depth >= 3:
        findings.append(Finding(
            pattern_name="Deeply nested subquery",
            severity="warning",
            penalty=14,
            description=(
                f"Query contains subqueries nested {max_depth} levels deep. "
                f"Deep nesting is hard to optimize and usually indicates the "
                f"query should be restructured."
            ),
            location="Multiple nested SELECT statements",
            suggested_fix="Refactor using CTEs (WITH clause) or temporary tables to flatten logic.",
        ))


def _detect_union_without_all(sql: str, findings: list[Finding]) -> None:
    """Detect UNION without ALL (causes unnecessary DISTINCT sort)."""
    pattern = re.compile(r"\bUNION\b(?!\s+ALL\b)", re.IGNORECASE)
    if pattern.search(sql):
        findings.append(Finding(
            pattern_name="UNION without ALL",
            severity="info",
            penalty=5,
            description=(
                "UNION (without ALL) performs an implicit DISTINCT, requiring "
                "a sort or hash operation to remove duplicates. If duplicates "
                "are acceptable or impossible, use UNION ALL."
            ),
            location="UNION keyword",
            suggested_fix="Use UNION ALL if duplicate removal is not needed.",
        ))


def _detect_order_by_ordinal(sql: str, findings: list[Finding]) -> None:
    """Detect ORDER BY using ordinal position numbers."""
    pattern = re.compile(
        r"\bORDER\s+BY\s+\d+(?:\s*,\s*\d+)*",
        re.IGNORECASE,
    )
    match = pattern.search(sql)
    if match:
        findings.append(Finding(
            pattern_name="ORDER BY ordinal position",
            severity="info",
            penalty=4,
            description=(
                "ORDER BY using column position numbers (e.g., ORDER BY 1, 2) "
                "is fragile -- changing the SELECT list silently changes the "
                "sort order. Use column names for clarity."
            ),
            location=match.group(0),
            suggested_fix="Replace ordinal positions with explicit column names.",
        ))


# ---- Simulated EXPLAIN plan -----------------------------------------------

def generate_explain_plan(sql: str, tables: list[str], query_type: str,
                          has_where: bool, has_index_hint: bool) -> list[dict]:
    """Generate a plausible simulated EXPLAIN plan based on query structure."""
    steps: list[dict] = []
    step_order = 1

    if query_type != "SELECT":
        steps.append({
            "step_order": step_order,
            "operation": f"{query_type} OPERATION",
            "detail": f"Modify rows in {tables[0] if tables else 'table'}",
            "estimated_rows": 1 if has_where else 10000,
            "estimated_cost": 1.0 if has_where else 500.0,
        })
        return steps

    # Table access for each table
    for table in tables:
        if has_where:
            if has_index_hint:
                steps.append({
                    "step_order": step_order,
                    "operation": "INDEX RANGE SCAN",
                    "detail": f"Using index on {table} (estimated)",
                    "estimated_rows": 50,
                    "estimated_cost": round(2.5 + step_order * 0.5, 1),
                })
            else:
                steps.append({
                    "step_order": step_order,
                    "operation": "TABLE ACCESS BY INDEX ROWID" if len(tables) == 1 else "FULL TABLE SCAN",
                    "detail": f"Scanning {table}" + (" with filter" if len(tables) == 1 else " (no suitable index)"),
                    "estimated_rows": 200 if len(tables) == 1 else 5000,
                    "estimated_cost": round(15.0 + step_order * 10.0, 1),
                })
        else:
            steps.append({
                "step_order": step_order,
                "operation": "FULL TABLE SCAN",
                "detail": f"Sequential scan on {table} (no WHERE clause)",
                "estimated_rows": 100000,
                "estimated_cost": round(250.0 * step_order, 1),
            })
        step_order += 1

    # Join operations
    if len(tables) >= 2:
        has_join = bool(re.search(r"\bJOIN\b", sql, re.IGNORECASE))
        if has_join:
            steps.append({
                "step_order": step_order,
                "operation": "HASH JOIN" if len(tables) == 2 else "NESTED LOOP JOIN",
                "detail": f"Joining {' with '.join(tables[:2])}",
                "estimated_rows": 500,
                "estimated_cost": round(50.0 + len(tables) * 20.0, 1),
            })
        else:
            steps.append({
                "step_order": step_order,
                "operation": "CARTESIAN PRODUCT",
                "detail": f"Cross join of {', '.join(tables)} (VERY EXPENSIVE)",
                "estimated_rows": 100000 ** len(tables),
                "estimated_cost": 99999.9,
            })
        step_order += 1

    # Sort operation
    has_order = bool(re.search(r"\bORDER\s+BY\b", sql, re.IGNORECASE))
    if has_order:
        steps.append({
            "step_order": step_order,
            "operation": "SORT ORDER BY",
            "detail": "Sorting result set",
            "estimated_rows": steps[-1]["estimated_rows"] if steps else 100,
            "estimated_cost": round(steps[-1]["estimated_cost"] * 0.2, 1) if steps else 10.0,
        })
        step_order += 1

    # Aggregation
    has_group = bool(re.search(r"\bGROUP\s+BY\b", sql, re.IGNORECASE))
    if has_group:
        steps.append({
            "step_order": step_order,
            "operation": "HASH AGGREGATE",
            "detail": "Grouping and aggregating rows",
            "estimated_rows": max(1, (steps[-1]["estimated_rows"] if steps else 100) // 10),
            "estimated_cost": round(steps[-1]["estimated_cost"] * 0.3, 1) if steps else 5.0,
        })
        step_order += 1

    # Limit
    has_limit = bool(re.search(r"\bLIMIT\b", sql, re.IGNORECASE))
    if has_limit:
        limit_match = re.search(r"\bLIMIT\s+(\d+)", sql, re.IGNORECASE)
        limit_val = int(limit_match.group(1)) if limit_match else 100
        steps.append({
            "step_order": step_order,
            "operation": "LIMIT",
            "detail": f"Return at most {limit_val} rows",
            "estimated_rows": limit_val,
            "estimated_cost": 0.1,
        })

    return steps


# ---- Main analysis entry point --------------------------------------------

def analyze_query(sql: str) -> AnalysisReport:
    """Run all pattern detectors against the given SQL query.

    Returns a complete AnalysisReport with findings, score, and explain plan.
    """
    normalized = normalize_sql(sql)
    query_type = detect_query_type(normalized)
    tables = extract_tables(normalized)
    where_columns = extract_where_columns(normalized)
    join_columns = extract_join_columns(normalized)

    findings: list[Finding] = []

    # Run all detectors
    _detect_select_star(normalized, findings)
    _detect_missing_where(normalized, query_type, findings)
    _detect_cartesian_join(normalized, tables, findings)
    _detect_subquery_in_where(normalized, findings)
    _detect_or_chain(normalized, findings)
    _detect_leading_wildcard(normalized, findings)
    _detect_missing_limit(normalized, query_type, findings)
    _detect_implicit_conversion(normalized, findings)
    _detect_nested_subquery(normalized, findings)
    _detect_union_without_all(normalized, findings)
    _detect_order_by_ordinal(normalized, findings)

    # Compute score
    total_penalty = sum(f.penalty for f in findings)
    score = max(0, 100 - total_penalty)

    # Generate explain plan
    has_where = bool(re.search(r"\bWHERE\b", normalized, re.IGNORECASE))
    has_index = bool(where_columns) and len(tables) <= 2
    explain_steps = generate_explain_plan(
        normalized, tables, query_type, has_where, has_index
    )

    return AnalysisReport(
        raw_sql=sql,
        normalized_sql=normalized,
        query_type=query_type,
        tables=tables,
        columns_referenced=where_columns + join_columns,
        where_columns=where_columns,
        join_columns=join_columns,
        findings=findings,
        score=score,
        explain_steps=explain_steps,
    )
