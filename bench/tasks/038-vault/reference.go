package main

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/pbkdf2"
	"crypto/rand"
	"crypto/sha256"
	"fmt"
	"os"
)

const (
	saltSize   = 16
	nonceSize  = 12
	iterations = 100000
	minimum    = saltSize + nonceSize + 16
)

var aad = []byte("vault v1")

func fail(code int, message string) {
	fmt.Fprintf(os.Stderr, "error: %s\n", message)
	os.Exit(code)
}

func sealer(password string, salt []byte) cipher.AEAD {
	key, err := pbkdf2.Key(sha256.New, password, salt, iterations, 32)
	if err != nil {
		fail(2, err.Error())
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		fail(2, err.Error())
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		fail(2, err.Error())
	}
	return gcm
}

func lock(password string, plain []byte) []byte {
	header := make([]byte, saltSize+nonceSize)
	if _, err := rand.Read(header); err != nil {
		fail(2, err.Error())
	}
	salt, nonce := header[:saltSize], header[saltSize:]
	return sealer(password, salt).Seal(header, nonce, plain, aad)
}

func unlock(password string, locked []byte) ([]byte, bool) {
	if len(locked) < minimum {
		return nil, false
	}
	salt := locked[:saltSize]
	nonce := locked[saltSize : saltSize+nonceSize]
	plain, err := sealer(password, salt).Open(nil, nonce, locked[saltSize+nonceSize:], aad)
	return plain, err == nil
}

func main() {
	argv := os.Args[1:]
	if len(argv) != 4 || (argv[0] != "lock" && argv[0] != "unlock") {
		fail(2, "usage: vault lock|unlock IN OUT PASSWORD")
	}
	data, err := os.ReadFile(argv[1])
	if err != nil {
		fail(2, fmt.Sprintf("%s: %v", argv[1], err))
	}
	var result []byte
	if argv[0] == "lock" {
		result = lock(argv[3], data)
	} else {
		plain, ok := unlock(argv[3], data)
		if !ok {
			fail(1, "wrong password or damaged file")
		}
		result = plain
	}
	if err := os.WriteFile(argv[2], result, 0o644); err != nil {
		fail(2, fmt.Sprintf("%s: %v", argv[2], err))
	}
}
