build --allow-smc=bfD0,bfE0,bfF0 smc_keys.zt -o {work}/smc_keys
effects {work}/smc_keys
effects {work}/smc_keys --json
build --allow-smc smc_keys.zt -o {work}/smc_keys_all
effects {work}/smc_keys_all
