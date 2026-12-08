#!/bin/bash
cd /mnt/work4t/Projects/gamestry/playtest/eval/sim
export SCENARIO=/mnt/work4t/Projects/gamestry/playtest/eval/sim/scenario2.md
python3 simulate.py cli_hooks b4_hooks_1 --max-turns 26 > b4_hooks_1/sim.out 2>&1 &
python3 simulate.py mcp b4_mcp_1 --max-turns 26 > b4_mcp_1/sim.out 2>&1 &
python3 simulate.py cli_lore b4_lore_1 --max-turns 26 > b4_lore_1/sim.out 2>&1 &
wait
python3 simulate.py cli_hooks b4_hooks_2 --max-turns 26 > b4_hooks_2/sim.out 2>&1 &
python3 simulate.py mcp b4_mcp_2 --max-turns 26 > b4_mcp_2/sim.out 2>&1 &
wait
for r in b4_*; do echo "$r $(head -c 200 $r/sim.out)"; done
