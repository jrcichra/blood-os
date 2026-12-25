"""Two stuck windows side by side, 200 keys, the focus changed every ten:
each program gets exactly its own keys in order, none lost, none in the shell.
Not in the list of TASK10 point 7; it is the test of the key routing of point 4.
"""
import os, socket, subprocess, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SER = ROOT + "/build/focus.ser"; MON = ROOT + "/build/focus.mon"
for f in (SER, MON):
    try: os.unlink(f)
    except OSError: pass
q = subprocess.Popen(["qemu-system-x86_64","-m","128","-kernel",ROOT+"/build/bloodos.elf","-no-reboot","-display","none","-cpu","max","-accel","tcg","-serial","unix:%s,server,nowait"%SER,"-monitor","unix:%s,server,nowait"%MON], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ser = mon = None
for _ in range(40):
    try:
        ser = socket.socket(socket.AF_UNIX); ser.connect(SER)
        mon = socket.socket(socket.AF_UNIX); mon.connect(MON)
        break
    except Exception:
        ser = None; time.sleep(0.25)
ser.settimeout(0.5); mon.settimeout(0.5)
out = bytearray()
stop = False
def reader():
    while not stop:
        try:
            b = ser.recv(65536)
            if not b: return
            out.extend(b)
        except socket.timeout: continue
        except Exception: return
th = threading.Thread(target=reader, daemon=True)
th.start()
def pump(t): time.sleep(t)
def say(l, t=1.0):
    ser.sendall(l.encode()+b"\n"); pump(t)
pos = [512, 384]
def move(x, y):
    mon.sendall(("mouse_move %d %d\n" % (x - pos[0], y - pos[1])).encode())
    pos[0], pos[1] = x, y
    time.sleep(0.12)
def click(x, y, t=0.3):
    move(x, y)
    mon.sendall(b"mouse_button 1\n"); time.sleep(0.15)
    mon.sendall(b"mouse_button 0\n"); time.sleep(t)
pump(2.0)
say("run stuck A &", 1.2)
say("run stuck B &", 1.2)
say("desktop", 2.0)
# B to the right of A
move(300, 102)
mon.sendall(b"mouse_button 1\n"); time.sleep(0.2)
move(700, 102); time.sleep(0.25)
mon.sendall(b"mouse_button 0\n"); pump(0.6)
# twenty blocks of ten keys; the taskbar changes the focus every block
for i in range(20):
    tag = "A" if i % 2 == 0 else "B"
    click(163 if tag == "A" else 313, 750, 0.25)
    for d in range(10):
        mon.sendall(("sendkey %d\n" % d).encode()); time.sleep(0.15)
pump(2.0)
stop = True; th.join(2)
txt = bytes(out).decode("latin-1")
lines = [l.strip("\r") for l in txt.split("\n")]
keys = [l for l in lines if len(l) == 2 and l[0] in "AB" and l[1] in "0123456789"]
want = []
for i in range(20):
    tag = "A" if i % 2 == 0 else "B"
    for d in range(10): want.append(tag + str(d))
print("KEYS:", len(keys), "MATCH:", keys == want)
if keys != want:
    print("GOT:", keys[:60])
noise = [l for l in lines if l and not l.startswith("turn:") and not l.startswith(">") and len(l) != 2 and "BloodOS" not in l and "no disk" not in l and "started" not in l and l.startswith(("win", )) is False and len(l) < 4]
print("NOISE:", noise[:10])
try:
    ser.sendall(b"off\n")
except Exception: pass
pump(1.0); q.kill()
