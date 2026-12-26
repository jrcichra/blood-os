// The resource hog's hands: the raw door and a buffer to point at. u_raw is
// the int 0x80 call itself (rax the call, rbx rcx rdx rsi rdi r8 its
// arguments -- boot.S, int80_entry), u_bufaddr is a buffer of the program's
// own to name files with, u_fill stands one byte over all of it.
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
rf_buf:
.space 4096

.section .text
.global u_bufaddr
u_bufaddr:
    lea rf_buf(%rip), %rax
    ret

.global u_fill                // (byte, count): the byte over the whole buffer
u_fill:
    lea rf_buf(%rip), %r10
    mov %rsi, %rcx
    test %rcx, %rcx
    jz 2f
1:  mov %dil, (%r10)
    inc %r10
    dec %rcx
    jnz 1b
2:  ret
