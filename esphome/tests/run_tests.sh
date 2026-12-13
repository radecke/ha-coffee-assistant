#!/bin/sh
# Native tests of components/psm_pump/pump_logic.h (host g++, no ESPHome needed).
#   esphome/tests/run_tests.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${TMPDIR:-/tmp}/psm_pump_tests.$$
mkdir -p "$out"
trap 'rm -rf "$out"' EXIT

# The reference code is the component as imported from the host (7c33317).
# When that commit is reachable, check the committed copies against it.
if git -C "$here" cat-file -e 7c33317:esphome/components/psm_pump/psm_pump.cpp 2>/dev/null; then
  git -C "$here" show 7c33317:esphome/components/psm_pump/psm_pump.h \
    | sed -n '/^struct PSMStore {/,/^};/p' | diff - "$here/reference/old_psm_store.inc"
  git -C "$here" show 7c33317:esphome/components/psm_pump/psm_pump.cpp \
    | sed -n '/^void IRAM_ATTR PSMStore::gpio_intr/,/^void PSMPump::set_level/p' | sed '$d' \
    | diff - "$here/reference/old_psm_isr.inc"
  git -C "$here" show 7c33317:esphome/components/psm_pump/psm_pump.cpp \
    | sed -n '/^void PSMPump::set_level/,/^}/p' | diff - "$here/reference/old_set_level.inc"
  echo "reference code identical to commit 7c33317"
fi

g++ -std=c++17 -O2 -ffp-contract=off -Wall -Wextra -Wno-unused-parameter -o "$out/test_pump_logic" "$here/test_pump_logic.cpp"
cd "$here"
"$out/test_pump_logic"
