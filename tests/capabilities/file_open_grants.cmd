run --allow-read={work} --allow-write={work} file_open_grants.zt {work} setup
run --allow-read={work}/data file_open_grants.zt {work} probe
run --allow-write={work}/data file_open_grants.zt {work} probe
run --allow-read={work} --allow-write={work}/data file_open_grants.zt {work} probe
run --allow-read={work} --allow-write={work} file_open_grants.zt {work} probe
