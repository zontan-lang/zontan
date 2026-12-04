FROM debian:bookworm-slim AS tools
FROM scratch
COPY --from=tools /usr/lib/aarch64-linux-gnu/libc.so.6 /usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1 /lib/aarch64-linux-gnu/
COPY --from=tools /usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1 /lib/
COPY --from=tools /usr/bin/dash /bin/sh
COPY --from=tools /usr/bin/cat /usr/bin/echo /usr/bin/false /usr/bin/sleep /usr/bin/true /bin/
WORKDIR /work
