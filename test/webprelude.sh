#!/bin/sh
# The prelude's logic, tested with node and small stand-ins for the host
# functions: node is on this computer, for tests only, as TASK11 allows. The
# engine is not here yet, so the host side stands in for itself.
cd "$(dirname "$0")/.." || { echo "SKIPPED: webprelude: cannot cd to the tree"; exit 77; }
if command -v node >/dev/null 2>&1; then
  node test/web/prelude_test.js
else
  echo "SKIPPED: webprelude: no node in the box"; exit 77
fi
