#!/usr/bin/env bash
# Start script for QueryPerfAnalyzer
set -euo pipefail

PORT="${QPA_PORT:-8024}"

echo "==================================="
echo "  QueryPerfAnalyzer"
echo "  SQL Performance Analysis Tool"
echo "==================================="
echo ""

# Create virtual environment if needed
if [ ! -d "venv" ]; then
    echo "[1/3] Creating virtual environment..."
    python3 -m venv venv
else
    echo "[1/3] Virtual environment exists."
fi

echo "[2/3] Installing dependencies..."
source venv/bin/activate
pip install -q -r requirements.txt

echo "[3/3] Starting server on port $PORT..."
echo ""
echo "  Open http://localhost:$PORT in your browser"
echo ""
uvicorn app:app --host 0.0.0.0 --port "$PORT" --reload
