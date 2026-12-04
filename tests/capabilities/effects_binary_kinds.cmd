build effects_mixed.zt -o {work}/plain
effects {work}/plain
build --sandbox ok.zt -o {work}/sandboxed
effects {work}/sandboxed
build --test --allow-read effects_mixed.zt -o {work}/tests
effects {work}/tests
effects --json {work}/tests
