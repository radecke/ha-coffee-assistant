#!/bin/sh
# Regenerates the BASE_WET / BASE_CAP tables of test_pump_logic.cpp: the wet sweep of the 1.3.0
# controller (commit 134167f) under the same portable noise, seeds 1..20.
#   esphome/tests/gen_baseline_130.sh      (run from the repository)
# Prints the initialiser lines "BASE_WET[p][t][d] = {...};" (t: 0 = 6 bar, 1 = 9 bar) and
# "BASE_CAP[p][d] = {...};". Paste them as the initialisers of the two tables in the test.
# The 1.3.0 header has no ControlParams::handover_band; those two lines of unused tests are dropped.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(git -C "$here" rev-parse --show-toplevel)
tmp=${TMPDIR:-/tmp}/psm_base130.$$
mkdir -p "$tmp"
trap 'rm -rf "$tmp"' EXIT
cp -R "$repo/esphome" "$tmp/esphome"
rm -rf "$tmp/esphome/components/psm_pump"
mkdir "$tmp/esphome/components/psm_pump"
for f in $(git -C "$repo" ls-tree --name-only 134167f esphome/components/psm_pump/); do
  git -C "$repo" show "134167f:$f" > "$tmp/$f"
done
grep -v handover_band "$here/test_pump_logic.cpp" > "$tmp/esphome/tests/test_pump_logic.cpp"
g++ -std=c++17 -O2 -ffp-contract=off -Wno-unused-parameter -o "$tmp/t" "$tmp/esphome/tests/test_pump_logic.cpp"
cd "$tmp/esphome/tests"
PSM_DUMP_BASELINE=1 "$tmp/t" | grep '^BASE_'
