#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
git config core.hooksPath hooks
echo "hooksPath -> $(git config core.hooksPath). El pre-commit ahora escanea secretos antes de cada commit."
