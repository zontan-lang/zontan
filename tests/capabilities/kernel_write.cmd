build escape.zt -o {work}/escape
run escape.zt mkdir:{work}/out
run --allow-write={work}/out --allow-run={work}/escape kernel_layer.zt {work} write
