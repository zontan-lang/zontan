FROM debian:bookworm-slim AS tools
FROM zteval-py
COPY --from=tools /usr/bin/dash /bin/sh
COPY --from=tools /usr/bin/cat /usr/bin/echo /usr/bin/false /usr/bin/sleep /usr/bin/true /bin/
ENV PATH=/bin:/usr/local/bin
