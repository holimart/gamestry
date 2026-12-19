#!/bin/bash
# usage: sim/wave.sh name:variant[:model] ...   (runs in parallel; <=3 per wave)
cd /mnt/work4t/Projects/gamestry/canonlab
for spec in "$@"; do
  IFS=: read name variant model <<< "$spec"
  python3 sim/simulate.py run "$variant" "runs/$name" --max-turns 16 --gm-model "${model:-sonnet}" > "runs/$name.out" 2>&1 &
done
wait
