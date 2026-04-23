#!/usr/bin/env bash
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "📦 Creating venv..."
  python3 -m venv .venv
fi

source .venv/bin/activate

echo "📦 Installing requirements..."
pip install -q -r requirements.txt

export PORT="${PORT:-3200}"
export HOST="${HOST:-127.0.0.1}"

echo ""
echo "=============================================================="
echo "🧠 Paper · Idea · Memory starting"
echo "=============================================================="
echo "   Local:  http://127.0.0.1:${PORT}"
echo "   Config: config.example.yaml  (copy to config.yaml to override)"
echo "=============================================================="
echo ""

python3 server.py
