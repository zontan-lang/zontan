FROM python:3-slim AS py
FROM scratch
COPY --from=py /usr/lib/aarch64-linux-gnu /lib/aarch64-linux-gnu/
COPY --from=py /usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1 /lib/
COPY --from=py /usr/local /usr/local/
ENV PATH=/usr/local/bin LD_LIBRARY_PATH=/usr/local/lib
WORKDIR /work
