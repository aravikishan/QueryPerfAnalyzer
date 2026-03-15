# QueryPerfAnalyzer

**SQL Query Performance Analysis Tool**

QueryPerfAnalyzer is a web-based tool that analyzes SQL queries for common
performance anti-patterns and provides actionable optimization suggestions.
All analysis is performed locally using regex and pattern matching -- no
external API calls required.

---

## Features

### SQL Static Analysis
- **SELECT * Detection**: Identifies queries that select all columns and
  recommends specifying only needed columns for reduced I/O.
- **Missing WHERE Clause**: Flags SELECT, UPDATE, and DELETE statements
  that operate on entire tables without filtering.
- **Cartesian Join Detection**: Detects cross joins caused by missing
  JOIN conditions between comma-separated tables.
- **Subquery in WHERE**: Identifies IN/EXISTS subqueries that could be
  rewritten as JOINs or CTEs for better optimization.
- **OR Chain Detection**: Finds chains of OR conditions on the same column
  that can be simplified to IN clauses.
- **Leading Wildcard LIKE**: Detects LIKE patterns starting with '%' that
  prevent B-tree index usage.
- **Missing LIMIT**: Flags unbounded SELECT queries that could return
  excessive result sets.
- **Implicit Type Conversion**: Detects CAST/CONVERT and functions applied
  to columns in WHERE clauses that prevent index usage.
- **Nested Subquery Detection**: Identifies deeply nested subqueries that
  should be refactored into CTEs.
- **UNION without ALL**: Flags unnecessary DISTINCT operations.
- **ORDER BY Ordinal**: Detects fragile ordinal position sorting.

### Cost Scoring
Each detected pattern carries a penalty score. The total score ranges from
0 (critical issues) to 100 (perfect query). Grades are assigned:
- **A (90-100)**: Excellent
- **B (75-89)**: Good
- **C (60-74)**: Fair
- **D (40-59)**: Poor
- **F (0-39)**: Critical

### Simulated EXPLAIN Plan
Generates a plausible execution plan based on query structure, showing:
- Table access methods (full scan vs. index scan)
- Join operations (hash join, nested loop, cartesian product)
- Sort and aggregation operations
- Estimated row counts and costs

### Index Suggestions
Automatically suggests indexes based on columns used in WHERE and JOIN
conditions, including composite indexes for multi-column predicates.

### Optimization Tips
Provides specific rewrite suggestions with before/after SQL examples for
every detected anti-pattern.

### Analysis History
All analyzed queries are stored with timestamps, scores, and findings
for later review and comparison.

### Dashboard
Visual overview showing:
- Total queries analyzed
- Average score
- Common issues bar chart
- Score distribution
- Recent analyses

---

## Tech Stack

| Component   | Technology       |
|-------------|------------------|
| Backend     | FastAPI (Python) |
| Frontend    | React-style SPA  |
| Database    | SQLite           |
| ORM         | SQLAlchemy       |
| Testing     | pytest           |

---

## Quick Start

### Prerequisites
- Python 3.11+
- pip

### Option 1: Using start.sh
```bash
chmod +x start.sh
./start.sh
```

### Option 2: Manual Setup
```bash
python -m venv venv
source venv/bin/activate      # Linux/Mac
# venv\Scripts\activate      # Windows

pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8024 --reload
```

### Option 3: Docker
```bash
docker-compose up --build
```

Open http://localhost:8024 in your browser.

---

## API Endpoints

### POST /api/analyze
Submit a SQL query for analysis.

**Request:**
```json
{
  "sql": "SELECT * FROM users WHERE name LIKE '%john%'"
}
```

**Response:**
```json
{
  "query_id": "abc123def456",
  "query_type": "SELECT",
  "tables": ["users"],
  "score": 63,
  "grade": "C",
  "assessment": "Fair - Several optimization opportunities identified.",
  "findings": [...],
  "explain_steps": [...],
  "optimization": {...}
}
```

### GET /api/history
List analysis history with pagination.

Query params: `page` (default 1), `page_size` (default 20)

### GET /api/history/{query_id}
Get detailed analysis results for a specific query.

### DELETE /api/history/{query_id}
Delete a history entry and all associated data.

### GET /api/tips
List optimization tips. Optional filters: `category`, `impact`.

### GET /api/stats
Dashboard statistics including totals, averages, common issues,
score distribution, and recent analyses.

### GET /api/health
Health check endpoint.

---

## Project Structure

```
query-perf-analyzer/
├── app.py                  # FastAPI application entry point
├── config.py               # Configuration settings
├── requirements.txt        # Python dependencies
├── Dockerfile              # Container image definition
├── docker-compose.yml      # Container orchestration
├── start.sh                # Quick start script
├── models/
│   ├── __init__.py
│   ├── database.py         # SQLAlchemy engine and session
│   └── schemas.py          # ORM models (QueryHistory, AnalysisResult, etc.)
├── routes/
│   ├── __init__.py
│   ├── api.py              # REST API endpoints
│   └── views.py            # Frontend page serving
├── services/
│   ├── __init__.py
│   ├── sql_analyzer.py     # SQL pattern detection engine
│   └── optimizer.py        # Optimization suggestion generator
├── frontend/
│   ├── index.html          # SPA entry page
│   └── static/
│       ├── css/app.css     # Application styles
│       └── js/app.js       # Frontend application logic
├── tests/
│   ├── conftest.py         # Test fixtures
│   ├── test_api.py         # API endpoint tests
│   ├── test_models.py      # ORM model tests
│   └── test_services.py    # Service layer tests
└── seed_data/
    └── data.json           # Sample queries for seeding
```

---

## Pattern Detection Details

### SELECT * (Penalty: 10)
Selecting all columns increases I/O, network transfer, and prevents
the database from using covering indexes. Always specify the columns
your application actually needs.

### Missing WHERE (Penalty: 15)
Queries without WHERE clauses perform full table scans. On tables with
millions of rows, this can take minutes and consume excessive memory.

### Cartesian Join (Penalty: 25)
When multiple tables are listed in FROM without a JOIN condition, every
row from one table is paired with every row from the others. Two tables
with 1000 rows each produce 1,000,000 result rows.

### Subquery in WHERE (Penalty: 12)
Subqueries with IN or scalar comparisons in WHERE may execute once per
outer row (correlated subqueries). Converting to JOINs allows the
optimizer to choose the most efficient strategy.

### OR Chain (Penalty: 8)
Multiple OR conditions on the same column can be simplified to IN(),
which is both more readable and often better optimized.

### Leading Wildcard LIKE (Penalty: 10)
LIKE patterns starting with '%' cannot use B-tree indexes. Consider
full-text search or trigram indexes instead.

### Missing LIMIT (Penalty: 7)
Unbounded queries can return millions of rows. Always add LIMIT for
queries that display data to users.

### Implicit Type Conversion (Penalty: 9)
Functions like CAST(), YEAR(), UPPER() applied to columns in WHERE
prevent index usage. Move the transformation to the comparison value.

---

## Testing

```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=. --cov-report=html

# Run specific test file
pytest tests/test_services.py -v
```

---

## Configuration

Environment variables:

| Variable       | Default | Description           |
|----------------|---------|-----------------------|
| QPA_PORT       | 8024  | Server port           |
| QPA_DEBUG      | false   | Debug mode            |
| DATABASE_URL   | sqlite  | Database connection   |

---

## License

MIT License. See [LICENSE](LICENSE) for details.

---

## Contributing

1. Fork the repository
2. Create a feature branch
3. Write tests for new functionality
4. Submit a pull request

---

## Acknowledgments

Built with FastAPI, SQLAlchemy, and vanilla JavaScript. All SQL analysis
is performed locally using pattern matching -- no external APIs required.
