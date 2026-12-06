#!/usr/bin/env bash
# Mesure la qualité du code avec les outils d'Uncle Bob. Rapports seulement : rien n'est modifié.
#   doublons : code dupliqué (dryer)
#   crap     : fonctions complexes et peu testées, CRAP = complexité² × (1 − couverture)³ + complexité (crapper)
#   mutation : les tests détectent-ils une modification du code ? (mutator, sur les fichiers donnés)
# Usage : scripts/quality.sh [doublons | crap | mutation fichier…]   (sans argument : doublons + crap)
# Prérequis : les trois outils clonés à leur commit épinglé, voir CONTRIBUTING.md, « Mesurer la qualité ».
set -euo pipefail

cd "$(dirname "$0")/.."
TOOLS="${QUALITY_TOOLS:-$HOME/Developer/tools/unclebob}"
COVERAGE="coverage==7.17.0"
SOURCES="src/mingati"

pinned_commit() {
  case "$1" in
    dryer) echo 66ff6d21a42c04afcad89c78a80066176d1294b0 ;;
    crapper) echo 6fd92c4c9bcc56efb64a2f8743d5a2993bcfd42d ;;
    mutator) echo a5a0cb803b66e0cdb8bf471b3b08af701d424a41 ;;
  esac
}

check_tool() {
  local pinned commit
  pinned="$(pinned_commit "$1")"
  commit="$(git -C "$TOOLS/$1" rev-parse HEAD 2>/dev/null || true)"
  if [[ "$commit" != "$pinned" ]]; then
    echo "$1 absent ou pas au commit $pinned dans $TOOLS : voir CONTRIBUTING.md, « Mesurer la qualité »." >&2
    exit 1
  fi
}

coverage_report() {
  uv run --with "$COVERAGE" coverage run -m pytest -q -p no:cacheprovider
  uv run --with "$COVERAGE" coverage lcov -o target/coverage/python/lcov.info
}

duplicates() {
  check_tool dryer
  "$TOOLS/dryer/dryer" "$SOURCES"
}

crap() {
  check_tool crapper
  coverage_report
  "$TOOLS/crapper/crapper" --use-existing-coverage "$SOURCES"
}

mutation() {
  check_tool mutator
  if [[ $# -eq 0 ]]; then
    echo "Usage : scripts/quality.sh mutation src/mingati/services/fichier.py…" >&2
    exit 1
  fi
  coverage_report
  "$TOOLS/mutator/mutator" --use-existing-coverage --test-command "uv run pytest -q -p no:cacheprovider" "$@"
}

case "${1:-tout}" in
  doublons) duplicates ;;
  crap) crap ;;
  mutation) shift; mutation "$@" ;;
  tout) duplicates; crap ;;
  *) echo "Usage : scripts/quality.sh [doublons | crap | mutation fichier…]" >&2; exit 1 ;;
esac
