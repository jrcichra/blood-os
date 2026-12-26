# WIN-ABI.md — the contract between a program and the desktop

A program with a window is a process of the image that the kernel loads and the
desktop draws into. This file is the contract both sides keep: the calls a
program makes, the events it is sent, and the one ask a program may make for
another app. The kernel's side of the table lives in `kernel/progwin.blood` and
`kernel/winsys.blood`; the program's side in `user/shim.c` and `user/lib`.

## Conventions

- A call takes numbers in `a0..a4` and answers in `rax`: either the result or a
  negative errno (`kernel/abi.blood`). An errno is never a trap.
- Text travels as (pointer, length) into the program's own memory; the kernel
  copies it in with its own bounds checks (`take`) and copies out with `give`.
  A buffer of bytes need not end in a zero: the length that counts is the one
  the call carries, not a `strlen`.
- One window for each program for now: a second `SYS_WIN_OPEN` gets the first.

## The calls

| number | name | arguments | answer |
|-------:|------|-----------|--------|
| 32 | SYS_WIN_OPEN | (title ptr, title len, w, h) | the window id, or ENOMEM/EBADADDR |
| 33 | SYS_WIN_BUFFER | (ptr): the drawn back buffer | 0 or an errno |
| 34 | SYS_WIN_PRESENT | (x, y, w, h, +a4) | 0 or an errno |
| 35 | SYS_WIN_EVENT | (out ptr, wait ms) | 0 when an event came, EWOULDBLOCK when none |
| 36 | SYS_WIN_TITLE | (out ptr, out len) | the bytes of the window's title copied out, or EBADADDR |
| 56 | SYS_WIN_SET_TITLE | (title ptr, title len) | 0 or an errno |
| 37 | SYS_WIN_TIMER | (ms): the timer between events | 0 or an errno |
| 38 | SYS_CLIP_GET | (out ptr, out len) | the bytes taken |
| 39 | SYS_CLIP_PUT | (ptr, len) | 0 or an errno |
| 42 | SYS_FONT_MAP | (index): a bundled font | its length from bit 40 on |
| 49 | SYS_TERM_READ | (ptr, len) | the keys a Terminal sent, 0 when none |

## The events

One queued event is kind plus three values plus a time (`kernel/progwin.blood`).
The kinds: KEY 1, MOVE 2, PRESS 3, RELEASE 4, WHEEL 5, RESIZE 6, FOCUS 7,
CLOSE 8, TIMER 9. CLOSE is the window's close button asking the program to go;
a program that does not answer within two seconds is asked on the screen, in
the desktop's own style, before the machine ends it.

## SYS_RUN 46 — a program asking for another program

`SYS_RUN (path ptr, len, argv ptr, argc, input handle a4, output handle a5)`
starts any program of the image by name and answers its pid, or an errno.
`a4` and `a5` are the caller's own pipe ends for the child's input and output —
0 each means the console — so a program can wire a child into its own pipes.
The kernel's one start stands on `bloodos.system.spawn_named` (kernel/sys.blood):
the shell's `run`, the launcher and this door are the same start. The errnos:
ENOENT for a name no program stands on, EBADTEXT for an image the loader
refuses, ENOSLOT when the table of programs is full, ENOMEM when there is no
frame for the child, EBADF for a handle that is not the caller's own pipe, and
EBADADDR for a pointer outside the caller.

The program asks through `u_run(path ptr, len, argv, argc)` in `user/shim.c`;
`u_run_io` adds the two pipe handles. The argv is an array of `argc` pointers,
standing in the program's own memory, each pointing at a NUL-terminated string:
opening a file from Files is this call with argv = [app, path], as
`user/runask` exercises it (`runask NAME [path...]`), building its argv at the
address `u_scratch` gives it in the program's own memory.

**Are six registers enough?** For this ask, yes: `a0..a5` carry the name, its
length, the argv array, its count and the two pipe handles, and the answer
(pid or errno) rides in `rax` as every call's does. The slots are now full: a
later ask that carries more will need a buffer the program stands up and points
at, not more slots here. Two limits stand with it: a path travels whole inside
one argv word, so a path with spaces and of two hundred characters stays one
argument (`runask` joins the shell's words back together), and the program's
own argv block gives the top stack page to the arguments, which a path of a
few hundred characters uses with room to spare.

A child of the door is an ordinary program of the machine: `ps` lists it, and
its end code comes back through SYS_CHILD_EXIT 50 (EWOULDBLOCK while it runs,
ENOENT for no such program). Ctrl-C ends the foreground program of the shell
as it ever did; a child of the door is a background one, ended by its window's
close or by its own exit.