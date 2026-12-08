#!/bin/bash
# two waves of 3 to stay under rate limits
cd /mnt/work4t/Projects/gamestry/playtest/eval/sim
python3 simulate.py cli_hooks b3_hooks_1 --max-turns 26 > b3_hooks_1/sim.out 2>&1 &
python3 simulate.py cli_enforce b3_enforce_1 --max-turns 26 > b3_enforce_1/sim.out 2>&1 &
python3 simulate.py mcp b3_mcp_1 --max-turns 26 > b3_mcp_1/sim.out 2>&1 &
wait
python3 simulate.py cli_hooks b3_hooks_2 --max-turns 26 > b3_hooks_2/sim.out 2>&1 &
python3 simulate.py cli_enforce b3_enforce_2 --max-turns 26 > b3_enforce_2/sim.out 2>&1 &
python3 simulate.py mcp b3_mcp_2 --max-turns 26 > b3_mcp_2/sim.out 2>&1 &
wait
for r in b3_*; do echo "$r $(cat $r/sim.out | head -c 200)"; done
