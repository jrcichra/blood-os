# BloodOS

A small x86-64 kernel written in [Blood](https://github.com/anomalyco/blood) 0.0.19 that boots in QEMU.
There is no operating system underneath: no files, processes, threads or stdio.

- `boot/boot.S` boots to 64-bit mode and holds the interrupt stubs. `boot/shim.c` is the bit of libc
  that Blood's runtime needs. `boot/linker.ld` lays out the image.
- `kernel/*.blood` is everything else. `hw` = ports, timer, clock; `screen` = 80x25 text;
  `keyboard` = keys; `shell` = `System` (the machine's state) and the commands; `kernel` = entry point.
- Tests sit next to the code as `kernel/NAME_tests.blood` and must not touch hardware, so keep logic in
  plain functions and drawing or key reading in thin functions with `needs { bloodos.hw.Hw, std.Unsafe }`.

## Commands (put `~/.blood/bin` on PATH)

- `blood check`: type-check. `BLOOD_CPU=generic blood test`: unit tests (without the variable, linking fails with a TLS
  error). Add `-k TEXT` to pick tests. Use these for the inner loop.
- `make`: build the image. `sh test/boot.sh`: boot it and drive the shell over serial.

## Blood in one minute

Blood looks like Rust but is not. **Read `blood guide language`, `blood guide std` and `blood guide traps`
before writing code**, and copy the style of `kernel/keyboard.blood` and its tests.

- `let x: u64 = 0` is already mutable. Never write `let mut`. No `as`: `x.to_u8()`, `x.to_i64()`.
- Every file starts with `namespace bloodos.NAME`. No imports; use full paths (`bloodos.screen.Color`).
- `fn f(x: T) -> U needs { S } fails { E }`. Methods: `fn Thing.go(mut t: Thing)`, called `t.go()`.
- Parameters are read-only borrows unless `mut` or `move`. Returning borrowed text needs `.clone()`.
- `.Some(x)`, `.None`; `if x is .Some(v) { }`; `a ?? default`; `match x { .A => 1, .B(n) => n, _ => 0 }`.
- Strings: `"n=$n ${a + b}"`, `s.len()`, `s.byte(i)`, `s[a..b].clone()`. Build text with
  `std.bytes.Bytes` (`push_byte`, `push_str`, `to_str() ?? ""`).
- `loop` needs a `break` or `return`; write `while true { }` for an endless loop.
- **Arithmetic overflow, unsigned subtraction below zero, division by zero and out-of-range indexing trap,
  and a trap halts the machine.** Guard them wherever the user controls the values.
- Closures can't be stored. `needs` lists services, never functions.
