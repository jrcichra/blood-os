# BloodOS

[![ci](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

A small operating system that boots in QEMU, written in [Blood](https://github.com/anomalyco/blood).
There is no Linux underneath: it drives the screen, keyboard, serial port, timer and clock itself.

It has a shell with history, a file system that is saved to disk, a full-screen text editor, a BASIC interpreter, Snake,
a desktop with a mouse (movable windows, a terminal, a file browser and an editor; type `desktop`), and its own
TCP/IP stack: `net`, `ping` and `get https://...` work on the real internet. HTTPS uses Blood's own TLS 1.3
library (`vendor/tls`, pre-alpha) with a TLS 1.2 client of our own beside it. Neither is audited, so do not trust them
with secrets. The browser reuses connections, loads pictures side by side, and has a cache and cookies (`about:cookies`).

The browser lays pages out with its own CSS engine (blocks, floats, flexbox, grid, tables), checked against Chromium's
measurements in `test/layout-ref`. Its HTML parser follows the standard, broken markup included, and builds the same tree as
Chromium for all 242 cases in `test/parse-ref`.

**JavaScript stands off by default.** The Settings window or `write /settings.txt js=1`
turns it on; with it off no script is fetched, parsed or run, and pages cost what they
cost on a machine without a script engine. With it on, pages run: the DOM, events,
timers, `console` and `fetch` work. jQuery works in the named subset written in
`NOTES-web.md`: `$()` over the document, ready, each, on (click and input), html, text,
css, append, remove and val; the library's own init never runs, and a page using anything
out of the subset gets one line naming the method. The goal is an operating system that is
Blood all the way up, with its own programs rather than Linux ones.

## Screenshots

| Shell | Snake |
|---|---|
| ![The BloodOS shell listing its commands and files](docs/shell.png) | ![Snake running in text mode](docs/snake.png) |
| Programs |
| ![The shell starting spin in the background, listing it with ps and ending it with kill](docs/shellprogs.png) |
| Desktop | Editor |
| ![The desktop with the Terminal, Files and About windows open](docs/desktop.png) | ![The Editor window with its Save and Close buttons](docs/editor.png) |
| Browser |
| ![A small newspaper page in the browser: a red bar with a menu, an article with a floated picture beside a column with a table, and three cards in a row](docs/browser.png) |
| Wikipedia |
| ![The Blood article on Wikipedia: text with links and references flowing beside the infobox with its picture and table](docs/wikipedia.png) |
| Mines and Calculator |
| ![Minesweeper with a flagged cell and an open area beside the Calculator showing 1+3 = 4](docs/apps.png) |
| Files, Pictures and Paint |
| ![The Files window listing the root in its columns, the demo landscape in Pictures, and two strokes drawn in Paint](docs/files.png) |
| Editor, Settings and System monitor |
| ![The Editor with its line numbers and status line, the Settings window with its wallpaper and clock choices, and the System monitor with memory, uptime and the windows' time shares](docs/tools.png) |

## Boot it

`make iso` builds `build/bloodos.iso` and `make usb` builds `build/bloodos-usb.img`, both started by our own BIOS boot loader
(no GRUB, no UEFI). Every CI run keeps both as a download (`bloodos-images`). They are tested in QEMU, with KVM and without, and **not on real hardware**: this is an experiment, so try it
in a virtual machine first. BloodOS saves files only to a disk of its own or to one that is entirely empty; a disk with
anything else on it is left alone.

## How it's made

This is an experiment in AI-written software. **Claude Opus 5.6** orchestrates: it plans, writes the briefs,
reviews, merges and tests. Up to four **Qwen4 35B** (`qwen4-35b-a3b`) agents, running on a home GPU, write the
modules. Opus wrote the first boot code, shell and drivers itself, before handing the coding over.
For most of 2026-12-24 a Qwen4 35B also led the work. Since that evening Opus leads again, with four **Claude Haiku 5.5**
agents writing the modules.

## Run it

```sh
make run     # Ctrl-Alt-2 then `quit`, or type `off`, to leave
make test    # unit tests, then boot it headless and drive the shell
```

`make run` boots with a 16 MiB disk at `build/disk.img` and keeps it between runs, so the files you save
(`write`, the editor, `sync`) are still there at the next boot. Without a disk the files live in memory only.

You need Blood 0.0.19, Clang and GNU binutils. If QEMU isn't installed, `make run` uses one from a small
Docker image and draws the screen in your terminal. For a real window on Arch:
`sudo pacman -S qemu-system-x86 qemu-ui-gtk`.

## What is and isn't Blood

| Part | Language | Why |
|---|---|---|
| `kernel/` | Blood | The kernel: drivers, interrupt setup, shell, files, editor, BASIC, Snake, desktop |
| `boot/boot.S` | Assembly | Gets the CPU into 64-bit mode; interrupt stubs; port I/O instructions |
| `boot/shim.c` | C | Memory allocator and the few libc functions Blood's runtime calls |

Blood has no bare-metal target yet. The kernel is built as a Linux static library and linked against
`shim.c` instead of libc.

## Write a program

A program is a folder under `user/` and a name in `USER_PROGS` in the Makefile: `user/hello`
is the smallest one that works. The Makefile builds each name into a static library and links
it into the image, so `make` is all it takes to put a new one in. `run hello` says hello from
ring 3 and reads a file the way any program does; `run spin &` stands it beside the shell;
`ps` lists what stands running and `kill NAME` ends it.

## Limits

- Programs stand of their own: `run NAME`, `run NAME &`, `ps` and `kill` start, list and stop
  them in ring 3, each with its own memory. One processor stands shared in one-millisecond
  turns, and a program that crashes ends itself and leaves the machine standing. A fault in
  the kernel itself halts the machine with a message.
- Files are saved to the first disk when there is one and restored at the next boot; with no disk they live
  in memory only and are gone after a power off.
- A Blood trap (overflow, bad index) in a program ends that program; the same in the kernel halts
  the machine with a message.
- `BLOOD_CPU=generic` is required, because the boot code turns on SSE but not AVX.
