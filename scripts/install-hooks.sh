#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
git config core.hooksPath hooks
echo "hooksPath -> $(git config core.hooksPath). The pre-commit hook now scans for secrets before every commit."
