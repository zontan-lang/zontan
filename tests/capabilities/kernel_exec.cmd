build escape.zt -o {work}/escape
build escape.zt -o {work}/other
run --allow-read=./tree/data --allow-run={work}/escape,sh kernel_layer.zt {work} exec
