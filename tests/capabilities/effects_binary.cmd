build --allow-read=./tree/data,/srv --allow-net=127.0.0.1:8080 --allow-env effects_mixed.zt -o {work}/mixed
effects {work}/mixed
effects {work}/mixed --json
