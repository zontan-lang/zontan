import ctypes, sys, os
libc = ctypes.CDLL(None)
prog = sys.argv[1].encode()
envs = [e.encode() for e in sys.argv[2:]]
argv = (ctypes.c_char_p * 2)(prog, None)
envp = (ctypes.c_char_p * (len(envs) + 1))(*envs, None)
libc.execve(prog, argv, envp)
print("execve failed", ctypes.get_errno())
