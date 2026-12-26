# PROC-ABI: the calls a program of BloodOS makes

One page for people who write programs. The numbers live in `kernel/abi.blood`,
the copies over a program's pages in `kernel/handsys.blood`, and `test/abi.py`
walks the two against each other in both directions: no number twice, no
number the C side speaks — a `sys()` line in `user/shim.c` or a `u_call()` in a
program — that the list does not carry, and no number the list carries that the
C side does not speak, by its line, by a u_call, or by the ledger in the script
that says why no line is needed today. A call answers a number or a negative error; it
never traps, whatever the program sends.

## The small ones

| # | call | arguments | answers |
|---|------|-----------|---------|
| 0 | exit | code in rbx | the program is done |
| 1 | write | fd, ptr, len | bytes: fd 1 and 2 are the serial line unless a pipe is attached |
| 2 | more_heap | pages | the new end, or 0 when the machine refused |
| 3 | time | () | ticks since boot |
| 4 | yield | () | 0: the slice goes back |
| 5 | sleep | ms | 0: the program waits, the desktop does not |
| 40 | wait | handle, want (0 read, 1 write) | 0: the program is on the wait list until the object is ready or a minute passes |
| 41 | set_fs | address | 0 or an errno: the thread pointer |

## Files, folders and pipes (6 to 29)

| # | call | arguments | answers |
|---|------|-----------|---------|
| 6 | open | path ptr, len, mode (0 read, 1 write, 2 create, 3 append) | handle or errno |
| 7 | read | handle, ptr, len | bytes (0 at the end), EWOULDBLOCK on an empty pipe with a writer |
| 8 | write_file | handle, ptr, len | bytes written or errno |
| 9 | close | handle | 0 or errno |
| 10 | list | handle, ptr, len | bytes of `name\tdir\tsize\n`, truncated at len |
| 11 | seek | handle, offset i64, whence (0 start, 1 now, 2 end) | new position or errno |
| 12 | size | handle | bytes or errno |
| 13 | truncate | handle, size | 0 or errno |
| 14 | mkdir | path ptr, len | 0 or errno |
| 15 | remove | path ptr, len | 0 or errno |
| 16 | rename | from ptr, len, to ptr, to len | 0 or errno |
| 17 | stat | path ptr, len | dir flag and size packed, or errno |
| 18 | grant | prefix ptr, len, write flag | 0 or errno: the shell gives grants at spawn |
| 26 | pipe_create | () | pipe id or errno |
| 27 | pipe_attach | pipe id, end (0 read, 1 write) | handle, or EACCES unless the caller made the pipe or it was wired to the caller |
| 47 | settings_get | ptr, len | bytes: the settings as text, one key=value line each, or EBADADDR |
| 48 | settings_put | ptr, len | 0, or EBADTEXT: the text is not UTF-8, a key or a value is not known, or it is over 4 KiB |
| 28 | pipe_read | handle, ptr, len | bytes, EWOULDBLOCK, or 0 when every writer is gone |
| 29 | pipe_write | handle, ptr, len | bytes taken, or EWOULDBLOCK when the pipe is full |

A handle is 64 bits: slot in the low six, kind in the next two (0 file, 1
folder, 2 socket, 3 pipe), generation above; a closed slot's generation only
moves up, so an old handle number is spent for good. fd 0, 1 and 2 stand for
the ends the shell attached to a pipeline program; with no pipe, fd 0 reads
the end of input at once and fd 1 and 2 are the serial line.

A pipe belongs to someone: it was made by one process, and the kernel wires it
to the programs that may use it — a child `SYS_RUN` hands a pipe to, a stage
the shell's pipeline wires. `pipe_attach` answers EACCES (-6) for any other id,
guessed or borrowed, and the wiring stays with the pipe: a pid is never handed
out again, so a pipe whose owner has died passes to no stranger.

The settings live in the kernel, not in a file a program can reach: /settings.txt
stays closed to programs (NEVER_WRITE), and a program reads and saves the
settings through 47 and 48 — the kernel checks the text (UTF-8, known keys,
known values, 4 KiB at most), keeps its own copy and saves the file itself. The
shell's `settings` command reads back what a program saved.

## Starting a program (46)

| # | call | arguments | answers |
|---|------|-----------|---------|
| 46 | run | path ptr, len, argv ptr, argc, a4 input handle, a5 output handle | the child's pid or errno |
| 50 | child_exit | pid | the end code once the child has ended: its code, 130 for a kill, 256 plus the vector for a fault; EWOULDBLOCK while it runs; ENOENT for a pid that was never a child here |

a4 and a5 are the caller's own pipe handles (from 26 and 27): a4 must be a read
end of the caller's pipe, a5 a write end. The child gets its own handle on each
pipe and its stdin and stdout are those ends; the caller keeps and closes its
own. 0 for a4 or a5 is the console, as before. A handle that is not a pipe of
the caller, or is the wrong end, answers EBADF and nothing starts. If the child
cannot be wired after it is made, it is ended whole and the call answers ENOMEM.

The end code of a child is kept for a while after it ends (the last 64), so 50 can read it once the parent sees the read end at 0 bytes.
Only the caller's table is looked in, so a value in those registers that is no
handle of the caller is EBADF, never a handle of another program.

## The windows (32 to 39) and the font (42)

| # | call | arguments | answers |
|---|------|-----------|---------|
| 32 | win_open | title ptr, len, w, h | window id or errno |
| 33 | win_buffer | id | the buffer's address |
| 34 | win_present | id, x, y, w, h | 0 or errno |
| 35 | win_event | id, wait ms | the next event, or none after the wait: the program sleeps, it does not poll |
| 36 | win_title | (out ptr, out len) | the window's title copied into the program's memory, or EBADADDR |
| 37 | win_timer | id, ms | 0: the timer fires once |
| 38 | clip_get | ptr, len | bytes of clipboard text |
| 39 | clip_put | ptr, len | 0 or errno |
| 42 | font_map | index | a bundled font and its length |

## The machine's own calls (43 to 54)

| # | call | arguments | answers |
|---|------|-----------|---------|
| 43 | proc_list | ptr, len | bytes: the ps lines, one per program, as ps prints them |
| 44 | mem_info | ptr | 0: five u64s — heap free, total, peak, live, frames in use |
| 45 | power | off | the power button; off true ends the machine, off false does nothing |
| 51 | clock | () | seconds since 1970-01-01T00:00:00Z from the CMOS clock |
| 52 | cpu | ptr, len | bytes written: the cpu's name |
| 53 | mon_sample | ptr, len | bytes: the last monitor sample as text, one line each |
| 54 | kill | pid | 0 or an errno: ENOENT for a pid that is not there, EACCES for 0 and for the caller itself; the ending stands where the desktop's kill stands, so frames, handles and windows all go back |
| 58 | heap_room | () | bytes the caller's heap still holds, room against the limit the spawn set: a program asks before it spends, so a second window's heap is its own and never the machine's whole heap |
| 56 | win_set_title | title ptr, len | 0 or errno: the window's new name; the desk's title bar and the task bar follow it |
| 55 | tone | freq Hz, ms | 0 or an errno: EINVAL for a number out of bounds (20..20000 Hz, 1..10000 ms), ENODEV for no sound card; the ring plays itself, so the machine never waits |
| 57 | play | path ptr, len | 0 or an errno: a sound file played through the sound card by the desk's play_file_sound; the path is read the way the other path calls read one, a lie answered, never read |

20 to 25 stand in the list as the name sockets the browser's world answers;
64 to 72 stand over them and no program line speaks 20 to 25 today.

## The network (64 to 72)

| # | call | arguments | answers |
|---|------|-----------|---------|
| 64 | net_lookup | name ptr, len, wait ms | the address, or EWOULDBLOCK while the name is on its way |
| 65 | net_connect | socket, ip u32, port u16 | 0 or errno |
| 66 | net_send | socket, ptr, len | bytes taken or errno |
| 67 | net_recv | socket, ptr, len | bytes or EWOULDBLOCK |
| 68 | net_state | socket | 0 lookup, 1 resolved, 2 connecting, 3 open, 4 peer closed, 5 closed, 6 failed |
| 69 | net_close | socket | 0 or errno |
| 70 | net_time | () | refused by name: call 3 |
| 71 | net_yield | () | refused by name: call 4 |
| 72 | net_random | ptr, len | bytes or errno |

Nothing in the network blocks: a socket with nothing to read answers
EWOULDBLOCK and call 40 puts the program on the wait list; the pump wakes it
when bytes or the end of a connection arrive.

## Grants: what a started program may write

A program the shell starts carries the grants of its caller: it may read
anything, and write only under the person's folders — `/home`, `/tmp` and the
folder it was started in. `/bin` and `/settings.txt` stand in `NEVER_WRITE`
(kernel/handles.blood): no grant covers them, whoever asks.

- **files** and **editor** need the person's folders and nothing more: they
  write through the cache's flush and open-for-write, under `/home`, `/tmp` or
  the cwd, and an answer of EACCES shows in their status line as "not allowed
  here" (user/lib/realfs.blood `why`). They never write `/settings.txt`; the
  settings program writes it through SYS_SETTINGS_PUT, which the kernel keeps
  for itself.
- **paint**, **pictures**, **term**, **sysmon** and **settings** get the same
  grants; paint saves where the person saved, pictures reads only.
- The built-in windows of the desktop write where the desktop itself is
  allowed, which is the same rule.

Shown by test/proc.py, in the grants block: `run cp /welcome.txt
/settings.txt` and `run cp /welcome.txt /bin/ls` both answer "cannot write
the target", and `run cp /welcome.txt /home/grant.txt` goes through and `cat`
reads it back — the grants of a started program are enough for files and
editor, and never reach the settings.

## Shared code: what the pool does not hold

A program started from the image does not carry its code in frames. The pages
of its text segment and of its read-only segment stand on the image's own
physical pages, mapped into the program's store user, present, not writable
and - for rodata - not executable; the data, bss, stack and heap are frames
as before. Two instances of one program stand on the same pages of code and
read-only data and each has its own data, so a write to code or rodata faults
in the writer and leaves the image alone: the kernel answers EFAULT (-16) for
a write into a page it will not let a program write, and a program that
writes its own text faults where it writes.

Consequences the tests hold to:

- `ps` counts frames, and the shared pages are not frames: a program's frame
  count is its data, stack and heap only.
- Ending a program returns its frames to the pool but never the shared pages:
  they belong to the image, and a second start of the same program maps them
  again without copying.
- A program loaded from a disk that is not the image (the `load` door, the
  file system's own copies) still takes frames for everything, as before.

## The errors

-1 ENOMEM, -2 EBADADDR, -3 ENOENT, -4 EBADF, -5 ETOOBIG, -6 EACCES,
-7 EBADNAME, -8 ENOSPC, -9 EWOULDBLOCK, -10 ENOTCONN, -11 EPIPE,
-12 ENOSLOT, -13 EBADTEXT, -14 ENODEV, -15 EINVAL, -16 EFAULT.

`/bin` and `/settings.txt` stay out of reach of any grant: the kernel keeps
them to itself whatever the shell asks for.
