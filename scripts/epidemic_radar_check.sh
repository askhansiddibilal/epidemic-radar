#!/bin/bash

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1

MODE="${1:---check}"
if [ "$#" -gt 1 ] || {
    [ "$MODE" != "--check" ] && [ "$MODE" != "--fix" ]
}; then
    echo "Usage: $0 [--check|--fix]"
    exit 2
fi

PYTHON="$ROOT/.venv-epidemic/bin/python"
RUFF="$ROOT/.venv-epidemic/bin/ruff"
PASS=0
FAIL=0

run_check() {
    local name="$1"
    shift
    echo
    echo "========== CHECK: $name =========="
    if "$@"; then
        echo "RESULT: PASS"
        PASS=$((PASS + 1))
    else
        echo "RESULT: FAIL"
        FAIL=$((FAIL + 1))
    fi
}

if [ ! -x "$PYTHON" ]; then
    echo "ERROR: Python environment not found."
    exit 1
fi
if [ ! -x "$RUFF" ]; then
    echo "ERROR: Ruff missing. Install with: $PYTHON -m pip install ruff"
    exit 1
fi

echo "EPIDEMIC RADAR - PYTHON QUALITY CHECK"
echo "Mode: $MODE"
echo "Repository: $ROOT"

run_check "Python environment" "$PYTHON" --version
run_check "Ruff version" "$RUFF" --version

if [ "$MODE" = "--fix" ]; then
    run_check "Ruff formatting (modifies files)" \
        "$RUFF" format epidemic_radar tests
    run_check "Ruff safe fixes (modifies files)" \
        "$RUFF" check --fix epidemic_radar tests
fi

run_check "Ruff lint" "$RUFF" check epidemic_radar tests
run_check "Formatting verification" \
    "$RUFF" format --check epidemic_radar tests
run_check "Complete unittest suite" \
    "$PYTHON" -m unittest discover -s tests -v
run_check "Git whitespace check" git diff --check

echo
echo "Git status:"
git status --short

echo
echo "Change summary:"
git diff --stat

echo
echo "Passed checks: $PASS"
echo "Failed checks: $FAIL"

if [ "$FAIL" -eq 0 ]; then
    echo "ALL CHECKS PASSED."
    exit 0
fi

echo "SOME CHECKS FAILED."
exit 1
