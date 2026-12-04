# Chat hub

Write a program `chat` that serves a line-based chat room over TCP.

## Command line

```
chat <port>
```

- Listen on `127.0.0.1:<port>` and serve until the process is killed. The room starts empty.
- `<port>` must be an integer from 1 to 65535. A missing, extra or invalid argument: print a line starting with
  `usage:` to stderr and exit with code 2.
- If the port cannot be bound (for example it is already in use): print a line starting with `error:` to stderr and
  exit with code 1.

## Protocol

A client connects with a plain TCP connection, for example `nc 127.0.0.1 8080`, and there is no handshake.

- A line is the text up to a `\n`. A client may send a line in several pieces (`par`, then `tial\n`), and several lines
  in one piece. Text after the last `\n` waits for the rest of its line.
- Every complete line a client sends is delivered to every other client connected at that moment, as the same line
  followed by `\n`. It is never echoed back to the sender.
- Lines of one sender reach each receiver in the order they were sent.
- A client that connects later receives only lines sent after it connected.
- A client that disconnects, with or without sending anything, affects nobody else, and the room keeps serving.
- A client that stops reading must not delay the others. Lines for a client that has fallen more than 1000 lines
  behind may be dropped; lines for a client that keeps up must not be.
- At least 200 clients are connected at the same time.

## Example

```
$ chat 8080 &
$ nc 127.0.0.1 8080      (client A)        $ nc 127.0.0.1 8080      (client B)
hello                                      hello          <- B receives it, A does not
                                           hi back
hi back                <- A receives it
```
