run --allow-read={work}/repo --allow-write={work}/repo --allow-run={git} kernel_mac.zt {work} git_init {git}
run escape.zt write:{work}/repo/f
run --allow-read={work}/repo --allow-write={work}/repo --allow-run={git} kernel_mac.zt {work} git_status {git}
