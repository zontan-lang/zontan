build escape.zt -o {work}/escape
run --allow-net=127.0.0.1:47123 --allow-run={work}/escape kernel_layer_net.zt {work}
