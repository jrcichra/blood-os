// The way into a program: ring 3, entered by the kernel with its stack and
// tables already in place. The thread-local block is set up in C (the linker's
// size symbols are read there), the masks are set, umain runs, and its answer
// is the exit code.
.code64
.section .text
.global _start
_start:
    // every floating-point exception masked before anything touches SSE
    mov $0x1F80, %eax
    push %rax
    ldmxcsr (%rsp)
    pop %rax
    call user_tls_init
    // argc and argv, where a program expects them
    mov (%rsp), %rdi
    lea 8(%rsp), %rsi
    // the program's name, for the runtime's trap hook
    push %rdi
    push %rsi
    mov %rsi, %rdi
    call shim_note_argv
    pop %rsi
    pop %rdi
    call umain
    // the answer is the exit code
    mov %rax, %rbx
    xor %eax, %eax
    int $0x80
.halt:
    cli
    hlt
    jmp .halt

// ---- setjmp/longjmp, which the Blood runtime unwinds traps with ------------
.global _setjmp, _longjmp
_setjmp:
    mov %rbx, 0(%rdi); mov %rbp, 8(%rdi); mov %r12, 16(%rdi); mov %r13, 24(%rdi)
    mov %r14, 32(%rdi); mov %r15, 40(%rdi)
    lea 8(%rsp), %rax; mov %rax, 48(%rdi)
    mov (%rsp), %rax; mov %rax, 56(%rdi)
    xor %eax, %eax
    ret
_longjmp:
    // every unwind of the runtime is a trap: it leaves by a name, what and a
    // code that is not zero, never by a quiet 0
    call shim_unwind_report
    mov %esi, %eax
    test %eax, %eax
    jnz 1f
    inc %eax
1:  mov 0(%rdi), %rbx; mov 8(%rdi), %rbp; mov 16(%rdi), %r12; mov 24(%rdi), %r13
    mov 32(%rdi), %r14; mov 40(%rdi), %r15; mov 48(%rdi), %rsp
    jmp *56(%rdi)

.section .note.GNU-stack, "", @progbits