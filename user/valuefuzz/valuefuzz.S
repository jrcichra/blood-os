// The value fuzzer's hands: raw doors and a buffer of odd bytes. Everything a
// program can ask the machine for stands one int 0x80 away, so the fuzzer asks
// for the strange things directly: u_raw is the call itself, u_bufaddr is a
// buffer of its own to point at, u_fill stands one byte over all of it and
// u_seq stands a table of odd bytes (cut characters, NULs, 0xFF) over it.
// The convention is the machine's own: rax the call, rbx rcx rdx rsi rdi r8
// its arguments (boot.S, int80_entry).

.code64
.section .text

.global u_raw
u_raw:                        // (n, a0, a1, a2, a3, a4, a5) -> rax
    push %rbx
    mov %r8, %r11             // a3 to a spare
    mov 16(%rsp), %r8         // a5 (the seventh argument, on the stack)
    mov %rdi, %rax            // the call
    mov %rsi, %rbx            // a0
    mov %r9, %rdi             // a4
    mov %rcx, %r10            // a2 to a spare
    mov %rdx, %rcx            // a1
    mov %r10, %rdx            // a2
    mov %r11, %rsi            // a3
    int $0x80
    pop %rbx
    ret

.section .bss
.align 16
vf_buf:
.space 262144                 // 256 KiB to point at and to fill

.section .text
.global u_bufaddr
u_bufaddr:
    lea vf_buf(%rip), %rax
    ret

.global u_fill                // (byte, count): the byte over the whole buffer
u_fill:
    lea vf_buf(%rip), %r10
    mov %rsi, %rcx
    test %rcx, %rcx
    jz 2f
1:  mov %dil, (%r10)
    inc %r10
    dec %rcx
    jnz 1b
2:  ret

.section .rodata
// The odd tables: a start of a character with nothing after it, an orphan
// continuation, bytes that are no text at all, and one whole character.
seq_0: .byte 0xC3
seq_1: .byte 0xE4, 0xB8
seq_2: .byte 0xF0, 0x9F, 0x98
seq_3: .byte 0x80
seq_4: .byte 0xFF, 0xFE, 0xFD
seq_5: .ascii "ok"
seq_6: .byte 0xC3, 0xA9
seq_7: .ascii "vftmp"
seq_8: .ascii "theme=dark"
seq_ptrs:
    .quad seq_0, 1
    .quad seq_1, 2
    .quad seq_2, 3
    .quad seq_3, 1
    .quad seq_4, 3
    .quad seq_5, 2
    .quad seq_6, 2
    .quad seq_7, 5
    .quad seq_8, 10

.section .text
.global u_seq                 // (table, count): the table, cycled, over the buffer
u_seq:
    lea vf_buf(%rip), %r10
    mov %rdi, %rax
    shl $4, %rax
    lea seq_ptrs(%rip), %r11
    add %rax, %r11
    mov (%r11), %rcx          // the table
    mov 8(%r11), %rdx         // its length
    mov %rsi, %r9             // how many bytes
    xor %r8, %r8              // the index into it
    test %rdx, %rdx
    jz 9f
1:  movzbq (%rcx,%r8,1), %rax
    mov %al, (%r10)
    inc %r10
    inc %r8
    cmp %rdx, %r8
    jb 2f
    xor %r8, %r8
2:  dec %r9
    jnz 1b
9:  ret