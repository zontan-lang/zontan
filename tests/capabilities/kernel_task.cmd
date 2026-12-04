build escape.zt -o {work}/escape
run --allow-read=./tree/data --allow-run={work}/escape kernel_layer.zt {work} task
