import os
import socket
import ssl
import sys

port_file, cert, key, version, ciphers, sizes_text = sys.argv[1:7]
sizes = [int(part) for part in sizes_text.split(",")]
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(cert, key)
if version == "12":
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    context.set_ciphers(ciphers)
else:
    context.minimum_version = ssl.TLSVersion.TLSv1_3
listener = socket.socket()
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", 0))
listener.listen(8)
with open(port_file, "w") as handle:
    handle.write(str(listener.getsockname()[1]))
index = 0
while True:
    raw, _ = listener.accept()
    raw.settimeout(10)
    size = sizes[index % len(sizes)]
    index += 1
    try:
        secured = context.wrap_socket(raw, server_side=True)
        record = bytes([23, 3, 3]) + size.to_bytes(2, "big") + os.urandom(size)
        socket.socket.sendall(secured, record)
        try:
            secured.recv(64)
        except Exception:
            pass
        secured.close()
    except Exception as error:
        print("server", size, repr(error), flush=True)
        raw.close()
