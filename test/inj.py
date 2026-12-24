#!/usr/bin/env python3
"""Sends one line to a QEMU monitor on a unix socket and closes again.
Usage: inj.py SOCKET LINE"""
import socket
import sys
import time

s = socket.socket(socket.AF_UNIX)
s.connect(sys.argv[1])
s.sendall((sys.argv[2] + "\n").encode())
time.sleep(0.05)
try:
    s.settimeout(0.1)
    s.recv(4096)
except OSError:
    pass
s.close()