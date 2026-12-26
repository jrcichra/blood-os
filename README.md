# BloodOS

[![ci](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

A small operating system that boots in QEMU, written in [Blood](https://github.com/anomalyco/blood).
There is no Linux underneath: it drives the screen, keyboard, serial port, timer and clock itself.
It has a shell, a file system that is saved to disk, a desktop with a mouse, a text editor, a BASIC
interpreter, Snake, and a browser with its own TCP/IP stack: `net`, `ping` and `get https://...` work
on the real internet. The browser reuses connections, loads pictures side by side, and has a cache and
cookies (`about:cookies`). It lays pages out with its own CSS engine, checked against Chromium's
measurements in `test/layout-ref`, and its HTML parser builds the same tree as Chromium for all 242
cases in `test/parse-ref`.

## Build and start

You need Blood 0.0.19, Clang, GNU binutils and QEMU. Then:

```sh
make        # the kernel, every program under user/, and both images
make run    # boot it in a window; Ctrl-Alt-2 then `quit`, or type `off`, to leave
make test   # unit tests, then boot it headless and drive the shell
```

`make iso` builds `build/bloodos.iso` and `make usb` builds `build/bloodos-usb.img`; both are started
by our own BIOS boot loader, with no GRUB and no UEFI. `make run` boots with a 16 MiB disk at
`build/disk.img` and keeps it between runs, so the files you save (`write`, the editor, `sync`) are
still there at the next boot; without a disk they live in memory only. A USB start that reads wrong
answers starts the machine over by itself, up to three times, and then says it cannot read the disk.
It is tested in QEMU, with KVM and without, and **not on real hardware**: this is an experiment, so
try it in a virtual machine first. BloodOS saves files only to a disk of its own or to one that is
entirely empty; a disk with anything else on it is left alone. `BLOOD_CPU=generic` is required,
because the boot code turns on SSE but not AVX. If QEMU isn't installed, `make run` uses one from a
small Docker image and draws the screen in your terminal.

## Pictures

| The desktop with four windows | The browser on a local page |
|---|---|
| ![The desktop with the Terminal, Files, Editor and Pictures windows standing at once](docs/desktop4.png) | ![The browser on a page the machine's own file system holds, drawn by its own engine](docs/browser-local.png) |
| The Terminal, a program itself | The shell |
| ![The Terminal after `cat`, `run calc &`, `ps` and `date`, with the Calculator it started beside it](docs/terminal.png) | ![The BloodOS shell listing its commands and files](docs/shell.png) |
| Files, Pictures and Paint | Editor, Settings and System monitor |
| ![The Files window listing the root in its columns, the demo landscape in Pictures, and two strokes drawn in Paint](docs/files.png) | ![The Editor with its line numbers and status line, the Settings window with its wallpaper and clock choices, and the System monitor with memory, uptime and the windows' time shares](docs/tools.png) |

## Using it

`help` lists the shell's words: `run NAME`, `run NAME &`, `ps` and `kill` start, list and end
programs; `mv`, `rm` and `write` move, remove and save files; `desktop` opens the desk with its windows -
Terminal, Files, Editor, Browser, About, Mines, Calculator, Pictures, Paint, Settings and the System
monitor - and every window moves by its title bar and closes by its own close button; the mouse wheel scrolls the one under the pointer. **JavaScript stands off
by default.** The Settings window or `settings js 1` turns it on; with it off no script is
fetched, parsed or run. With it on, pages run: the DOM, events, timers, `console` and `fetch` work.
jQuery works only in the named subset: `$()` over the document, ready, each, on (click and input),
html, text, css, append, remove and val; a page using anything out of the subset gets one line
naming the method.

## Write a small program

A program is a folder under `user/` and a name in `USER_PROGS` in the Makefile; `user/hello` is the
smallest one that works. It prints its own words with `u_puts` and reads a file with `u_read_file`,
the two calls every program has, and `make` links it into the image. Then `run hello` says hello
from ring 3, `run spin &` stands a second program beside the shell, `ps` lists what stands running
and `kill PID` or
`killall NAME` ends it. Programs stand of their own: each has its own memory, and a program that
crashes ends itself and leaves the machine standing.

## What is and isn't Blood

| Part | Language | Why |
|---|---|---|
| `kernel/` | Blood | The kernel: drivers, interrupt setup, shell, files, editor, BASIC, Snake, desktop |
| `boot/boot.S` | Assembly | Gets the CPU into 64-bit mode; interrupt stubs; port I/O instructions |
| `boot/shim.c` | C | Memory allocator and the few libc functions Blood's runtime calls |

Blood has no bare-metal target yet. The kernel is built as a Linux static library and linked against
`shim.c` instead of libc.

## What does not work yet

- Not on real hardware at all: every check here runs in QEMU.
- One processor: background programs take turns on it, one millisecond of machine time at a time.
  Two programs never run at the same moment, and a turn ends when its millisecond ends.
- The TLS stack (`vendor/tls`, pre-alpha, with a TLS 1.2 client of our own beside it) is not audited:
  do not trust it with secrets. JavaScript, when turned on, works only in the subset above.
- Without a disk the files live in memory only and are gone after a power off.
- Memory is tight with 128 MiB, the size `make run` gives the machine: all eleven apps fit at once beside
  each other, and the next one is refused with a line in the task bar. Even a small one takes about 4 MiB.
- The browser window still runs inside the desktop; the other windows are programs of their own, About among them.
- A Blood trap (overflow, bad index) in a program ends that program; the same in the kernel halts
  the machine with a message. A fault in the kernel itself stops the machine and says why.

## How it's made

This is an experiment in AI-written software. **Claude Opus 5.6** orchestrates: it plans, writes the briefs,
reviews, merges and tests. Up to four **Qwen4 35B** (`qwen4-35b-a3b`) agents, running on a home GPU, write the
modules. Opus wrote the first boot code, shell and drivers itself, before handing the coding over.
For most of 2026-12-24 a Qwen4 35B also led the work; since that evening Opus leads again. Four
**Claude Haiku 5.5** agents wrote modules that night, and since 2026-12-25 it is the four Qwen agents again.
