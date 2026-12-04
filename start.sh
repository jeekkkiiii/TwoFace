#!/usr/bin/env bash
# Start Fake Chat on macOS or Linux:  ./start.sh   (or ./start.sh --demo)
set -e
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "First run: setting things up. This takes a few minutes..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi

exec .venv/bin/python -m fakechat "$@"
