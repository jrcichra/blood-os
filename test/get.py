#!/usr/bin/env python3
"""The get yardstick on its own: a page from the host's server over the
programs' sockets, on the numbers 64 to 72. The machine gets a card (user-mode
net, so the host is 10.0.2.2) and the suite's own server answers on 8099."""
import subprocess, time, os, socket, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QEMU = "/usr/bin/qemu-system-x86_64"
SOCK = os.path.join(ROOT, "build", "get.sock")

serve_dir = os.path.join(ROOT, "build", "serve")
os.makedirs(serve_dir, exist_ok=True)
with open(os.path.join(serve_dir, "hello.txt"), "w") as f:
    f.write("get yardstick page\n")
serve = subprocess.Popen([sys.executable, "-m", "http.server", "8099", "--directory", serve_dir],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(0.7)
if os.path.exists(SOCK): os.unlink(SOCK)
q = subprocess.Popen([QEMU, "-accel", "kvm", "-m", "128", "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
    "-no-reboot", "-display", "none", "-serial", "unix:%s,server,nowait" % SOCK,
    "-netdev", "user,id=n0", "-device", "e1000,netdev=n0",
    "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % os.path.join(ROOT, "build", "proc2.img")],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.5)
s = socket.socket(socket.AF_UNIX)
for _ in range(40):
    try: s.connect(SOCK); break
    except Exception: time.sleep(0.25)
s.settimeout(0.05)
buf = b""
def pump(t):
    global buf
    end = time.time() + t
    while time.time() < end:
        try: b = s.recv(65536)
        except socket.timeout: continue
        except Exception: break
        if not b: break
        buf += b
pump(1.0)
s.sendall(b"net\n")
pump(3.0)
print("address:", [l for l in buf.split(b"\r\n") if b"ip " in l])
buf = b""
s.sendall(b"run get http://10.0.2.2:8099/hello.txt\n")
end = time.time() + 30
while time.time() < end and b"yardstick" not in buf:
    try: buf += s.recv(65536)
    except socket.timeout: continue
ok = b"yardstick" in buf
print("%s get fetches a page from the host's server" % ("ok  " if ok else "FAIL"),
      "" if ok else buf[-160:])
q.kill()
serve.kill()
sys.exit(0 if ok else 1)
