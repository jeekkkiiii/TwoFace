#!/usr/bin/env bash
# Start TwoFace on macOS or Linux:  ./start.sh   (or ./start.sh --demo)
set -e
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "First run: setting things up. This takes a few minutes..."
  python3 -m venv .venv
fi

# Install what TwoFace needs: the first time, and again whenever an update needs something new.
if ! cmp -s requirements.txt .venv/requirements.txt; then
  echo "Installing what TwoFace needs. This takes a few minutes..."
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
  cp requirements.txt .venv/requirements.txt
fi

exec .venv/bin/python -m twoface "$@"
