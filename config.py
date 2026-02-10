"""Application configuration for QueryPerfAnalyzer."""

import os

# Server
HOST = "0.0.0.0"
PORT = int(os.environ.get("QPA_PORT", 8024))
DEBUG = os.environ.get("QPA_DEBUG", "false").lower() == "true"

# Database
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE_PATH = os.path.join(BASE_DIR, "instance", "query_perf.db")
SQLALCHEMY_DATABASE_URI = os.environ.get(
    "DATABASE_URL", f"sqlite:///{DATABASE_PATH}"
)

# Application
APP_NAME = "QueryPerfAnalyzer"
APP_VERSION = "1.0.0"
APP_DESCRIPTION = (
    "SQL query performance analysis tool with pattern detection, "
    "cost scoring, and optimization suggestions"
)

# Analysis settings
MAX_QUERY_LENGTH = 50000
SCORE_PERFECT = 100
SCORE_MINIMUM = 0
HISTORY_PAGE_SIZE = 20

# Pattern penalty weights (deducted from 100)
PENALTY_SELECT_STAR = 10
PENALTY_MISSING_WHERE = 15
PENALTY_CARTESIAN_JOIN = 25
PENALTY_SUBQUERY_IN_WHERE = 12
PENALTY_OR_CHAIN = 8
PENALTY_LEADING_WILDCARD = 10
PENALTY_MISSING_LIMIT = 7
PENALTY_IMPLICIT_CONVERSION = 9
PENALTY_SELECT_DISTINCT_STAR = 12
PENALTY_NESTED_SUBQUERY = 14
PENALTY_UNION_WITHOUT_ALL = 5
PENALTY_ORDER_BY_ORDINAL = 4

# Severity levels
SEVERITY_CRITICAL = "critical"
SEVERITY_WARNING = "warning"
SEVERITY_INFO = "info"
SEVERITY_SUGGESTION = "suggestion"

# Seed data
SEED_DATA_PATH = os.path.join(BASE_DIR, "seed_data", "data.json")

# Testing
TESTING = False
