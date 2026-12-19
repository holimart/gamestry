#!/bin/bash
# usage: sim/queue.sh name:variant[:model] ...  keeps <=3 simulate.py runs alive at once
cd /mnt/work4t/Projects/gamestry/canonlab
for spec in "$@"; do
  while [ $(pgrep -fc "sim/simulate.py run") -ge 3 ]; do sleep 30; done
  IFS=: read name variant model <<< "$spec"
  nohup python3 sim/simulate.py run "$variant" "runs/$name" --max-turns 16 --gm-model "${model:-sonnet}" > "runs/$name.out" 2>&1 &
  sleep 5
done
wait
while [ $(pgrep -fc "sim/simulate.py run") -ge 1 ]; do sleep 30; done
echo ALLDONE
