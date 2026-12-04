run --max-cpu-time=30 --max-memory=1G ok.zt
build --max-memory=256m --allow-env --max-cpu-time=10s ok.zt -o {work}/limited
effects {work}/limited
effects --json {work}/limited
build --test --max-cpu-time=7 effects_mixed.zt -o {work}/tests
effects {work}/tests
