import socket
import sys
import threading
import time

PASS, FLIP, CUT, TRICKLE, TRICKLE_FLIP = range(5)
MODES = 5
WATCHDOG_SECONDS = 1.5


def pump(source, sink, mutate):
    sent = 0
    try:
        while True:
            data = source.recv(4096)
            if not data:
                break
            for chunk in mutate(data, sent):
                if chunk is None:
                    raise OSError
                sink.sendall(chunk)
            sent += len(data)
    except OSError:
        pass
    finally:
        close_both(source)
        close_both(sink)


def close_both(end):
    try:
        end.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    end.close()


def flipper(offset):
    def mutate(data, sent):
        if sent <= offset < sent + len(data):
            data = bytearray(data)
            data[offset - sent] ^= 1 << (offset % 8)
            return [bytes(data)]
        return [data]
    return mutate


def cutter(offset):
    def mutate(data, sent):
        if sent + len(data) > offset:
            return [data[: offset - sent], None]
        return [data]
    return mutate


def trickler(step, flip_at):
    def mutate(data, sent):
        data = bytearray(data)
        if flip_at is not None and sent <= flip_at < sent + len(data):
            data[flip_at - sent] ^= 1 << (flip_at % 8)
        time.sleep(0.001)
        return [bytes(data[i : i + step]) for i in range(0, len(data), step)]
    return mutate


def untouched(data, sent):
    return [data]


def serve(client, fixture_port, index, stride):
    mode = index % MODES
    offset = (index // MODES) * stride
    server = socket.create_connection(("127.0.0.1", fixture_port))
    for end in (client, server):
        end.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    mutate = {PASS: untouched, FLIP: flipper(offset), CUT: cutter(offset), TRICKLE: trickler(1 + offset % 5, None), TRICKLE_FLIP: trickler(1 + offset % 5, offset)}[mode]
    threading.Thread(target=pump, args=(client, server, untouched), daemon=True).start()
    threading.Timer(WATCHDOG_SECONDS, lambda: [close_both(end) for end in (client, server)]).start()
    pump(server, client, mutate)


def main():
    fixture_port = int(sys.argv[1])
    stride = int(sys.argv[2])
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(64)
    print(listener.getsockname()[1], flush=True)
    index = 0
    while True:
        client, _ = listener.accept()
        threading.Thread(target=serve, args=(client, fixture_port, index, stride), daemon=True).start()
        index += 1


main()
