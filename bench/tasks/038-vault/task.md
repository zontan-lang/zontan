# Lock a file with a password

Write a command-line program `vault` that encrypts a file with a password and decrypts it again.

```
vault lock IN OUT PASSWORD
vault unlock IN OUT PASSWORD
```

`lock` reads the file `IN`, encrypts it and writes the result to `OUT`. `unlock` reads a file made by `lock` and
writes the original bytes to `OUT`. `IN` and `OUT` are paths, `PASSWORD` is one argument (UTF-8 text, used as its bytes).

## File format

A locked file is `SALT + SEALED`:

- `SALT`: 16 random bytes, new for every `lock`.
- `SEALED`: AES-256-GCM of the whole input, as `NONCE + CIPHERTEXT + TAG` (12-byte random nonce, new for every
  `lock`; 16-byte tag), with the additional authenticated data `vault v1` (8 ASCII bytes).
- The key is PBKDF2-HMAC-SHA-256 of `PASSWORD` with `SALT`, 100000 iterations, 32 bytes.

So a locked file is exactly 44 bytes longer than its input, and files made by another program that follows this format
must unlock.

## Exit status

- `0`: done; `OUT` holds the result; nothing on stdout.
- `1`: `unlock` could not open the file: wrong password, any changed byte, or a file shorter than 44 bytes. `OUT` is
  not created or changed; a line on stderr starting with `error:`.
- `2`: a usage error (unknown command, wrong number of arguments) or a file that cannot be read or written; a line on
  stderr starting with `error:`.
