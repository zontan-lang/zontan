import sys, time, random
sizes = [int(x) for x in sys.argv[1].split(",")]
data = bytes((i*37+11) % 256 for i in range(sum(sizes)))
at = 0
for s in sizes:
    sys.stdout.buffer.write(data[at:at+s]); sys.stdout.buffer.flush()
    at += s
    time.sleep(0.03)
