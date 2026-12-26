// Multiboot entry: 32-bit protected mode -> 64-bit long mode -> kmain (Blood).
// Also the interrupt stubs. They only touch the tick counter and the key ring
// buffer, so Blood code never runs inside a hardware interrupt.
.set MB_FLAGS, 3                       // page-align modules, pass memory info
.section .multiboot, "a"
.align 4
.long 0x1BADB002, MB_FLAGS, -(0x1BADB002 + MB_FLAGS)

.section .text.boot, "ax"
.code32
.global _start
_start:
    cli
    mov $stack_top, %esp
    mov %eax, %esi                     // multiboot magic, kept out of cpuid/loops' way
    mov %ebx, %ebp                     // multiboot info pointer
    // Identity-map the first 4 GiB with 2 MiB pages.
    mov $pdpt, %eax
    or $3, %eax
    mov %eax, pml4
    mov $pd, %eax
    or $3, %eax
    mov $pdpt, %edi
    mov $4, %ecx
1:  mov %eax, (%edi)
    add $4096, %eax
    add $8, %edi
    loop 1b
    mov $pd, %edi
    mov $0x83, %eax                    // present | writable | 2 MiB
    mov $2048, %ecx
2:  mov %eax, (%edi)
    add $0x200000, %eax
    add $8, %edi
    loop 2b
    // Split the 2 MiB page around the guard page into 4 KiB pages, and leave
    // the guard page unmapped: a stack standing out of its room stands faulted
    // on the guard, on the interrupt stack, with a clean line instead of a
    // triple fault through the page tables that lie below it.
    mov $guard_page, %eax
    and $0xFFE00000, %eax
    mov %eax, base_tmp
    mov $guard_page, %eax
    sub base_tmp, %eax
    shr $12, %eax
    mov %eax, guard_idx
    mov $pd2, %edi
    xor %ecx, %ecx
3:  mov base_tmp, %edx
    mov %ecx, %eax
    shl $12, %eax
    or %eax, %edx
    or $3, %edx
    mov guard_idx, %eax
    cmp %eax, %ecx
    je 4f
    mov %edx, (%edi)
    jmp 5f
4:  movl $0, (%edi)
5:  add $8, %edi
    inc %ecx
    cmp $512, %ecx
    jb 3b
    // The 2 MiB entry over the guard page stands replaced by pd2.
    mov base_tmp, %eax
    shr $21, %eax
    mov $pd, %edi
    mov %eax, %edx
    shl $3, %edx
    add %edx, %edi
    mov $pd2, %edx
    or $3, %edx
    mov %edx, (%edi)
    mov $pml4, %eax
    mov %eax, %cr3
    mov %cr4, %eax
    or $0x620, %eax                    // PAE | OSFXSR | OSXMMEXCPT
    mov %eax, %cr4
    mov $0xC0000080, %ecx              // EFER.LME | NXE: pages may be marked not executable
    rdmsr
    or $0x900, %eax
    wrmsr
    mov %cr0, %eax
    and $0xFFFFFFFB, %eax              // clear EM
    or $0x80010002, %eax               // PG | WP | MP
    mov %eax, %cr0
    lgdt gdt_ptr
    ljmp $8, $long_mode

.code64
long_mode:
    mov $16, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %ss
    mov %ax, %fs
    mov %ax, %gs
    mov $stack_top, %rsp
    // TSS: interrupts switch to their own stack (IST1), because compiled Blood
    // code may keep live data below %rsp (the red zone).
    lea irq_stack_top(%rip), %rax
    mov %rax, tss + 4                  // rsp0: ring 3 lands here
    mov $tss, %rax
    mov %ax, gdt_tss + 2
    shr $16, %rax
    mov %al, gdt_tss + 4
    mov %ah, gdt_tss + 7
    mov $40, %ax                         // the TSS descriptor: fifth entry now
    ltr %ax
    mov %esi, %edi
    mov %ebp, %esi
    call shim_start                    // C: thread-local block, heap, then kmain
9:  cli
    hlt
    jmp 9b

// ---- interrupts -----------------------------------------------------------
.text
.macro EXC n, code
exc\n:
    .if \code == 0
    push $0
    .endif
    push $\n
    jmp exc_common
.endm
EXC 0,0
EXC 1,0
EXC 2,0
EXC 3,0
EXC 4,0
EXC 5,0
EXC 6,0
EXC 7,0
EXC 8,1
EXC 9,0
EXC 10,1
EXC 11,1
EXC 12,1
EXC 13,1
EXC 14,1
EXC 15,0
EXC 16,0
EXC 17,1
EXC 18,0
EXC 19,0
EXC 20,0
EXC 21,1
EXC 22,0
EXC 23,0
EXC 24,0
EXC 25,0
EXC 26,0
EXC 27,0
EXC 28,0
EXC 29,1
EXC 30,1
EXC 31,0
exc_common:                            // vector, error code, rip are on the stack
    // a fault from ring 3 is that program's own: name it and unwind, so the
    // desktop closes one window and nothing else
    testb $3, 24(%rsp)
    jnz 2f
    mov 0(%rsp), %rdi
    mov 8(%rsp), %rsi
    mov 16(%rsp), %rdx
    mov %cr2, %rcx
    and $-16, %rsp
    cld
    call kfault
    jmp 3f
2:  // The whole machine state of the program stands in its slot: a fault the
    // kernel can repair -- a heap page with no frame yet -- goes on with the
    // same instruction, and any other fault ends the program as before.
    push %rdi
    mov cur_slot(%rip), %rdi
    mov %rax, O_GP + 0(%rdi)
    mov %rcx, O_GP + 8(%rdi)
    mov %rdx, O_GP + 16(%rdi)
    mov %rbx, O_GP + 24(%rdi)
    mov %rsi, O_GP + 32(%rdi)
    mov 0(%rsp), %rax                  // the rdi this fault came with
    mov %rax, O_GP + 40(%rdi)
    mov %rbp, O_GP + 48(%rdi)
    mov %r8,  O_GP + 56(%rdi)
    mov %r9,  O_GP + 64(%rdi)
    mov %r10, O_GP + 72(%rdi)
    mov %r11, O_GP + 80(%rdi)
    mov %r12, O_GP + 88(%rdi)
    mov %r13, O_GP + 96(%rdi)
    mov %r14, O_GP + 104(%rdi)
    mov %r15, O_GP + 112(%rdi)
    mov 24(%rsp), %rax
    mov %rax, O_RIP(%rdi)              // the faulting instruction runs again
    mov 40(%rsp), %rax
    mov %rax, O_FLAG(%rdi)
    mov 48(%rsp), %rax
    mov %rax, O_RSP(%rdi)
    fxsave O_FX(%rdi)
    pop %rdi
    mov 40(%rsp), %rax
    mov %rax, fault_rsp(%rip)          // the stack the fault came on
    mov 48(%rsp), %rax
    mov %rax, fault_ss(%rip)           // and its segment

    mov 0(%rsp), %rax
    mov %rax, fault_vec(%rip)
    mov 8(%rsp), %rax
    mov %rax, fault_code(%rip)
    mov 16(%rsp), %rax
    mov %rax, fault_rip(%rip)
    mov %cr2, %rax
    mov %rax, fault_addr(%rip)
    mov $2, %eax                       // fault: this program dies
    mov %eax, slice_reason(%rip)
    jmp slice_unwind
3:  cli
    hlt
    jmp 3b

.set SLOT,   4096
.set O_JMP,  0
.set O_FX,   64
.set O_GP,   576
.set O_RIP,  704
.set O_RSP,  712
.set O_FLAG, 720
.set O_CR3,  736
.set O_FS,   728
.set O_KFS,  744

// The interrupted program into its slot: %rsp points at the frame the CPU
// left (rip, cs, rflags, rsp, ss) and every register is still the program's.
.macro SAVE_USER
    push %rdi
    mov cur_slot(%rip), %rdi
    mov %rax, O_GP + 0(%rdi)
    mov %rcx, O_GP + 8(%rdi)
    mov %rdx, O_GP + 16(%rdi)
    mov %rbx, O_GP + 24(%rdi)
    mov %rsi, O_GP + 32(%rdi)
    pop %rax
    mov %rax, O_GP + 40(%rdi)          // rdi
    mov %rbp, O_GP + 48(%rdi)
    mov %r8,  O_GP + 56(%rdi)
    mov %r9,  O_GP + 64(%rdi)
    mov %r10, O_GP + 72(%rdi)
    mov %r11, O_GP + 80(%rdi)
    mov %r12, O_GP + 88(%rdi)
    mov %r13, O_GP + 96(%rdi)
    mov %r14, O_GP + 104(%rdi)
    mov %r15, O_GP + 112(%rdi)
    mov 0(%rsp), %rax
    mov %rax, O_RIP(%rdi)
    mov 16(%rsp), %rax
    mov %rax, O_FLAG(%rdi)
    mov 24(%rsp), %rax
    mov %rax, O_RSP(%rdi)
    fxsave O_FX(%rdi)
.endm

irq_timer:
    push %rax
    incq ticks(%rip)
    mov $0x20, %al
    outb %al, $0x20
    pop %rax
    // a tick from ring 3 ends the slice when its time is out: the frame the
    // CPU left holds the code segment, and ring 3 shows in its low bits
    testb $3, 8(%rsp)
    jz 1f
    decq cur_slice(%rip)
    jnz 1f
    SAVE_USER
    mov $3, %eax                      // tick: the slice is over
    mov %eax, slice_reason(%rip)
    jmp slice_unwind
1:  iretq

irq_keyboard:
    push %rax
    push %rcx
    push %rdx
    inb $0x60, %al
    mov key_head(%rip), %ecx
    lea 1(%rcx), %edx
    and $255, %edx
    cmp key_tail(%rip), %edx
    je 1f                              // full: drop the key
    mov %al, key_ring(%rcx)
    mov %edx, key_head(%rip)
1:  mov $0x20, %al
    outb %al, $0x20
    pop %rdx
    pop %rcx
    pop %rax
    iretq

irq_mouse:
    push %rax
    push %rcx
    push %rdx
    inb $0x60, %al
    mov mouse_head(%rip), %ecx
    lea 1(%rcx), %edx
    and $1023, %edx
    cmp mouse_tail(%rip), %edx
    je 1f
    mov %al, mouse_ring(%rcx)
    mov %edx, mouse_head(%rip)
1:  mov $0x20, %al
    outb %al, $0xA0
    outb %al, $0x20
    pop %rdx
    pop %rcx
    pop %rax
    iretq

// ---- ring 3: a program's way in and out -----------------------------------
// One slot per program: the setjmp frame the unwind restores, the SSE state,
// the registers a syscall came with, and the iret frame a slice starts on.
// hw_enter_user(slot, ticks): the kernel's callee-saved registers, SSE state
// and thread pointer kept, the program's tables and registers loaded, iretq.
.global hw_enter_user
hw_enter_user:
    cli
    // when the program's first instruction will run, as far as we can say:
    // here, one cycle before iretq does
    rdtsc
    shl $32, %rdx
    or %rdx, %rax
    mov %rax, entry_tsc(%rip)
    mov %rsi, cur_slice(%rip)
    shl $12, %rdi
    lea proc_slots(%rip), %rax
    add %rax, %rdi
    mov %rdi, cur_slot(%rip)
    mov %rbx, O_JMP + 0(%rdi)
    mov %rbp, O_JMP + 8(%rdi)
    mov %r12, O_JMP + 16(%rdi)
    mov %r13, O_JMP + 24(%rdi)
    mov %r14, O_JMP + 32(%rdi)
    mov %r15, O_JMP + 40(%rdi)
    lea 8(%rsp), %rax
    mov %rax, O_JMP + 48(%rdi)
    mov (%rsp), %rax
    mov %rax, O_JMP + 56(%rdi)
    fxsave kernel_fx(%rip)
    fxrstor O_FX(%rdi)
    mov $0xC0000100, %ecx              // FS base: the thread pointer
    rdmsr
    mov %eax, O_KFS(%rdi)
    mov %edx, O_KFS + 4(%rdi)
    xor %eax, %eax                     // null selectors, so iretq leaves the base
    mov %eax, %fs
    mov %eax, %gs
    mov O_FS(%rdi), %eax
    mov O_FS + 4(%rdi), %edx
    wrmsr
    mov O_CR3(%rdi), %rax
    mov %rax, %cr3
    push $0x23                         // ss: user data, ring 3
    push O_RSP(%rdi)
    mov O_FLAG(%rdi), %rax
    and $0xCD5, %eax                   // the arithmetic flags are the program's,
    or $0x202, %eax                    // interrupts stay on, the rest stays off
    push %rax
    push $0x1B                         // cs: user code, ring 3
    push O_RIP(%rdi)
    mov O_GP + 0(%rdi), %rax
    mov O_GP + 8(%rdi), %rcx
    mov O_GP + 16(%rdi), %rdx
    mov O_GP + 24(%rdi), %rbx
    mov O_GP + 32(%rdi), %rsi
    mov O_GP + 48(%rdi), %rbp
    mov O_GP + 56(%rdi), %r8
    mov O_GP + 64(%rdi), %r9
    mov O_GP + 72(%rdi), %r10
    mov O_GP + 80(%rdi), %r11
    mov O_GP + 88(%rdi), %r12
    mov O_GP + 96(%rdi), %r13
    mov O_GP + 104(%rdi), %r14
    mov O_GP + 112(%rdi), %r15
    mov O_GP + 40(%rdi), %rdi
    iretq

// Every way out of a slice ends here, interrupts off, on the interrupt stack:
// the kernel's own state comes back and hw_enter_user returns the reason.
slice_unwind:
    cld
    lea pml4(%rip), %rax
    mov %rax, %cr3
    mov $0x10, %eax
    mov %eax, %ss
    fxrstor kernel_fx(%rip)
    mov cur_slot(%rip), %rdi
    mov $0xC0000100, %ecx
    mov O_KFS(%rdi), %eax
    mov O_KFS + 4(%rdi), %edx
    wrmsr
    mov O_JMP + 0(%rdi), %rbx
    mov O_JMP + 8(%rdi), %rbp
    mov O_JMP + 16(%rdi), %r12
    mov O_JMP + 24(%rdi), %r13
    mov O_JMP + 32(%rdi), %r14
    mov O_JMP + 40(%rdi), %r15
    mov O_JMP + 48(%rdi), %rsp
    mov slice_reason(%rip), %eax
    sti
    jmp *O_JMP + 56(%rdi)

// int 0x80 from a program: rax is the call, rbx rcx rdx rsi rdi r8 its
// arguments. The slice ends here; the answer waits in the slot's rax.
.global int80_entry
int80_entry:
    SAVE_USER
    mov O_GP + 0(%rdi), %rax
    mov %rax, sys_num(%rip)
    mov O_GP + 24(%rdi), %rcx
    mov %rcx, sys_args + 0(%rip)
    mov O_GP + 8(%rdi), %rcx
    mov %rcx, sys_args + 8(%rip)
    mov O_GP + 16(%rdi), %rcx
    mov %rcx, sys_args + 16(%rip)
    mov O_GP + 32(%rdi), %rcx
    mov %rcx, sys_args + 24(%rip)
    mov O_GP + 40(%rdi), %rcx
    mov %rcx, sys_args + 32(%rip)
    mov O_GP + 56(%rdi), %rcx
    mov %rcx, sys_args + 40(%rip)
    mov O_GP + 24(%rdi), %rdx          // the exit code, when it is call 0
    mov %rdx, exit_code(%rip)
    mov $1, %ecx                       // a call to answer
    test %rax, %rax
    jnz 1f
    mov $4, %ecx                       // call 0: the program is done
1:  mov %ecx, slice_reason(%rip)
    jmp slice_unwind

// ---- the scratch the unwind and the calls use, read from Blood ------------
.global hw_sys_num
hw_sys_num: mov sys_num(%rip), %rax; ret
.global hw_sys_arg
hw_sys_arg: mov sys_args(,%rdi,8), %rax; ret
.global hw_fault_vec
hw_fault_vec: mov fault_vec(%rip), %rax; ret
.global hw_fault_code
hw_fault_code: mov fault_code(%rip), %rax; ret
.global hw_fault_rip
hw_fault_rip: mov fault_rip(%rip), %rax; ret
.global hw_fault_addr
hw_fault_addr: mov fault_addr(%rip), %rax; ret
.global hw_kern_pml4
hw_kern_pml4: mov $pml4, %rax
    ret
.global hw_proc_slots
hw_proc_slots: lea proc_slots(%rip), %rax; ret
.global hw_sys_ret
hw_sys_ret:                             // the answer a syscall leaves in rax
    mov cur_slot(%rip), %rdx
    mov %rdi, O_GP + 0(%rdx)
    ret
.global hw_scratch
hw_scratch: lea user_scratch(%rip), %rax; ret
.global hw_fault_rsp
hw_fault_rsp: mov fault_rsp(%rip), %rax; ret
.global hw_fault_ss
hw_fault_ss: mov fault_ss(%rip), %rax; ret
.global hw_exit_code
hw_exit_code: mov exit_code(%rip), %rax; ret
// (dst, src, count): only the program's tables know its addresses, and they
// carry the kernel's too, so the copy runs on them. The range is checked first.
.global hw_copyin, hw_copyout
hw_copyin:
hw_copyout:
    pushfq
    cli
    mov %rdx, %rcx
    mov %cr3, %r8
    mov cur_slot(%rip), %rax
    mov O_CR3(%rax), %rax
    mov %rax, %cr3
    rep movsb
    mov %r8, %cr3
    popfq
    ret

irq_ignore:
    push %rax
    mov $0x20, %al
    outb %al, $0xA0
    outb %al, $0x20
    pop %rax
    iretq

// ---- the hardware primitives Blood calls (extern service Hw) -----------------
.global hw_outb, hw_inb, hw_outw, hw_inw, hw_inl, hw_outl, hw_ticks, hw_key, hw_wait, hw_idt_load, hw_vector, hw_tsc, hw_cpuid, hw_mouse, hw_copy, hw_load, hw_store, hw_rdrand, hw_rdrand_out, hw_stack_used, hw_stack_peak, hw_stack_reset, hw_outsl, hw_insl
hw_outb:  mov %edi, %edx; mov %esi, %eax; outb %al, %dx; ret
hw_inb:   mov %edi, %edx; xor %eax, %eax; inb %dx, %al; ret
hw_outw:  mov %edi, %edx; mov %esi, %eax; outw %ax, %dx; ret
hw_inw:   mov %edi, %edx; xor %eax, %eax; inw %dx, %ax; ret
hw_outl:  mov %edi, %edx; mov %esi, %eax; outl %eax, %dx; ret
hw_inl:   mov %edi, %edx; inl %dx, %eax; ret
hw_outsl:                             // (port, buf, dwords): one rep outsl per sector
    mov %edi, %edx                     // port -> DX
    mov %rsi, %rdi                     // buf -> ES:DI
    cld
    rep outsl                          // ECX dwords from DS:DI to DX
    ret
hw_insl:                              // (port, buf, dwords): one rep insl per sector
    mov %edi, %edx
    mov %rsi, %rdi
    cld
    rep insl
    ret
hw_ticks: mov ticks(%rip), %rax; ret
hw_wait:  hlt; ret                      // sleep until the next interrupt
hw_tsc:   rdtsc; shl $32, %rdx; or %rdx, %rax; ret
hw_key:                                // next scancode, or -1
    mov key_tail(%rip), %ecx
    mov $-1, %eax
    cmp key_head(%rip), %ecx
    je 1f
    movzbl key_ring(%rcx), %eax
    inc %ecx
    and $255, %ecx
    mov %ecx, key_tail(%rip)
1:  ret
hw_mouse:                              // next byte from the mouse, or -1
    mov mouse_tail(%rip), %ecx
    mov $-1, %eax
    cmp mouse_head(%rip), %ecx
    je 1f
    movzbl mouse_ring(%rcx), %eax
    inc %ecx
    and $1023, %ecx
    mov %ecx, mouse_tail(%rip)
1:  ret
hw_copy:                               // (to address, from, count of u32): copy pixels out
    mov %rdx, %rcx
    rep movsl
    ret
hw_load:  mov (%rdi), %eax; ret          // device registers: never cached or merged
hw_store: mov %esi, (%rdi); ret
hw_cpuid:                              // (leaf, reg 0..3 = eax ebx ecx edx)
    push %rbx
    mov %edi, %eax
    xor %ecx, %ecx
    cpuid
    cmp $1, %esi
    cmove %ebx, %eax
    cmp $2, %esi
    cmove %ecx, %eax
    cmp $3, %esi
    cmove %edx, %eax
    pop %rbx
    ret
hw_vector:                             // address of the stub for vector %edi
    mov %edi, %edi
    mov vectors(,%rdi,8), %rax
    ret
hw_idt_load:                           // (table address): load it, enable interrupts
    sub $16, %rsp
    movw $4095, (%rsp)
    mov %rdi, 2(%rsp)
    lidt (%rsp)
    add $16, %rsp
    sti
    ret
hw_rdrand:                             // one RDRAND word into the fixed slot below;
    push %rbx                          // eax = 1 when it came, 0 when the CPU kept refusing
    mov $32, %ecx
1:  rdrand %rax
    jnc 2f
    mov %rax, rdrand_slot(%rip)
    mov $1, %eax
    pop %rbx
    ret
2:  pause
    dec %ecx
    jnz 1b
    xor %eax, %eax
    pop %rbx
    ret
hw_rdrand_out: mov rdrand_slot(%rip), %rax; ret
hw_stack_used:                         // bytes of the kernel stack in use right now, and the peak ever
    lea stack_top(%rip), %rax
    sub %rsp, %rax
    cmp stack_peak(%rip), %rax
    jbe 1f
    mov %rax, stack_peak(%rip)
1:  ret
hw_stack_peak: mov stack_peak(%rip), %rax; ret
hw_stack_reset: movq $0, stack_peak(%rip); ret

// ---- setjmp/longjmp, which Blood uses to unwind out of a trap ----------------
.global _setjmp, _longjmp
_setjmp:
    mov %rbx, 0(%rdi); mov %rbp, 8(%rdi); mov %r12, 16(%rdi); mov %r13, 24(%rdi)
    mov %r14, 32(%rdi); mov %r15, 40(%rdi)
    lea 8(%rsp), %rax; mov %rax, 48(%rdi)
    mov (%rsp), %rax; mov %rax, 56(%rdi)
    xor %eax, %eax
    ret
_longjmp:
    mov %esi, %eax
    test %eax, %eax
    jnz 1f
    inc %eax
1:  mov 0(%rdi), %rbx; mov 8(%rdi), %rbp; mov 16(%rdi), %r12; mov 24(%rdi), %r13
    mov 32(%rdi), %r14; mov 40(%rdi), %r15; mov 48(%rdi), %rsp
    jmp *56(%rdi)

.section .rodata
.align 8
vectors:
.irp n,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    .quad exc\n
.endr
    .quad irq_timer, irq_keyboard
    .rept 10
    .quad irq_ignore
    .endr
    .quad irq_mouse, irq_ignore, irq_ignore, irq_ignore
    .rept 80
    .quad irq_ignore
    .endr
    .quad int80_entry                  // vector 0x80: a program's call in
    .rept 127
    .quad irq_ignore
    .endr
    .rept 80
    .quad irq_ignore
    .endr
    .quad int80_entry                  // vector 0x80: a program's call in
    .rept 127
    .quad irq_ignore
    .endr

.data
.align 8
gdt:
    .quad 0
    .quad 0x00AF9A000000FFFF           // 64-bit code
    .quad 0x00CF92000000FFFF           // data
    .quad 0x00AFFA000000FFFF           // 64-bit user code, ring 3
    .quad 0x00CFF2000000FFFF           // user data, ring 3
gdt_tss:
    .word 103, 0
    .byte 0, 0x89, 0, 0
    .long 0, 0
gdt_ptr:
    .word gdt_ptr - gdt - 1
    .quad gdt
.align 16
tss:
    .skip 36                           // reserved, rsp0-2, reserved
    .quad irq_stack_top                // ist1
    .skip 58                           // ist2-7, reserved
    .word 104                          // no I/O permission map
ticks: .quad 0
rdrand_slot: .quad 0
stack_peak: .quad 0
base_tmp: .long 0
guard_idx: .long 0
key_head: .long 0
key_tail: .long 0
mouse_head: .long 0
mouse_tail: .long 0

.bss
.align 4096
pml4: .skip 4096
pdpt: .skip 4096
pd:   .skip 4096 * 4
pd2:  .skip 4096
guard_page: .skip 4096
.skip 1048576
stack_top:
.skip 16384
irq_stack_top:
user_scratch: .space 65536
key_ring: .skip 256
mouse_ring: .skip 1024

// ---- the program slots and the scratch the unwind and the calls use -------
proc_slots:
.space SLOT * 16
cur_slot: .quad 0
cur_slice: .quad 0
slice_reason: .quad 0
.global entry_tsc
entry_tsc: .quad 0
sys_num: .quad 0
sys_args: .space 6 * 8
fault_vec: .quad 0
fault_code: .quad 0
fault_rip: .quad 0
fault_addr: .quad 0
fault_rsp: .quad 0
fault_ss: .quad 0
exit_code: .quad 0
.align 16
kernel_fx:
.space 512

// ---- bundled fonts for bloodos.type ------------------------------------------
// One blob in .rodata: each font behind its length as a little-endian u32, in the
// order sans-regular, sans-oblique, mono-regular. The two functions hand Blood the
// first and the one-past-the-last byte. They live in .text.boot, which the linker
// script KEEP()s, so the blob stays in the image even while no Blood code refers
// to it yet (--gc-sections would otherwise drop both).
.section .text.boot, "ax"
.global hw_font_blob, hw_font_blob_end
hw_font_blob:
    lea font_blob(%rip), %rax
    ret
hw_font_blob_end:
    lea font_blob_end(%rip), %rax
    ret

.section .rodata.fonts, "a"
.align 4096          // programs map these pages whole, nothing else rides on them
font_blob:
.incbin "vendor/fonts/bloodos-fonts.bin"
font_blob_end:
.align 4096

// ---- bundled brotli data for bloodos.brotli ----------------------------------
// The RFC 7932 static dictionary and the 648-byte table of the 121 word
// transforms, each a blob in .rodata. The two functions per blob hand Blood the
// first and the one-past-the-last byte, as for the fonts. They live in .text.boot,
// which the linker script KEEP()s, so the blobs stay in the image.
.section .text.boot, "ax"
.global hw_br_dict, hw_br_dict_end, hw_br_trans, hw_br_trans_end
hw_br_dict:
    lea br_dict(%rip), %rax
    ret
hw_br_dict_end:
    lea br_dict_end(%rip), %rax
    ret
hw_br_trans:
    lea br_trans(%rip), %rax
    ret
hw_br_trans_end:
    lea br_trans_end(%rip), %rax
    ret

.section .rodata.brotli, "a"
.align 8
br_dict:
.incbin "vendor/brotli/brotli-dict.bin"
br_dict_end:
br_trans:
.incbin "vendor/brotli/brotli-trans.bin"
br_trans_end:

// ---- the bundled web prelude for bloodos.web ---------------------------------
// The JavaScript layer that stands the browser's objects -- document, window,
// Element, Event, fetch and the rest -- embedded like the fonts. The function
// hands Blood the first and the one-past-the-last byte, as for the others.
.section .text.boot, "ax"
.global hw_web_prelude, hw_web_prelude_end
hw_web_prelude:
    lea web_prelude(%rip), %rax
    ret
hw_web_prelude_end:
    lea web_prelude_end(%rip), %rax
    ret

.section .rodata.web, "a"
.align 8
web_prelude:
.incbin "kernel/web/prelude.js"
web_prelude_end:

.section .note.GNU-stack, "", @progbits
