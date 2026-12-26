// The program's own state as a weapon. One number per attack,
// `run hostile N`. Each attack stands in its own process (test/hostile.py runs
// one number per machine slice), so one dying never hides the next. Every
// attack here is something a ring-3 program can reach for; the machine must
// stand up from all of them. Privileged instructions raise #GP/#UD in ring 3
// and the program dies — that is the point: the kernel names the fault and the
// machine lives. The ones that could reach ring 0 — a trap flag left set across
// a syscall, an MXCSR the kernel's fxrstor must swallow — are the ones worth
// watching.
//
// u_atk(n): run attack n. rdi is the number. Attacks that fault or jump away
// never return; the harmless ones (rdtsc) do, and the program exits clean.

.code64
.section .text

// addresses and flag bits the attacks reach for
.set KERNEL_VA, 0x0000000000100000        // the kernel image, linked at 1 MiB
.set NONCANON,  0x0000800000000000        // bit 47 set, bits 63:48 clear: not canonical
.set TF,   0x0000000000000100
.set NT,   0x0000000000004000
.set AC,   0x0000000000040000
.set DF,   0x0000000000000400
.set ID,   0x0000000000200000
.set IOPL, 0x0000000000003000             // bits 12:13, the program may not move them

.global u_atk
u_atk:
    cmp $1, %rdi;  je a_tf_int
    cmp $2, %rdi;  je a_tf_fault
    cmp $3, %rdi;  je a_nt_int
    cmp $4, %rdi;  je a_ac_int
    cmp $5, %rdi;  je a_df_int
    cmp $6, %rdi;  je a_iopl_int
    cmp $7, %rdi;  je a_id_int
    cmp $8, %rdi;  je a_tf_syscall
    cmp $9, %rdi;  je a_rsp0_int
    cmp $10,%rdi;  je a_rspker_int
    cmp $11,%rdi;  je a_rspnc_int
    cmp $12,%rdi;  je a_rsp0_fault
    cmp $13,%rdi;  je a_rspnc_fault
    cmp $14,%rdi;  je a_rsp0_tick
    cmp $15,%rdi;  je a_rspnc_tick
    cmp $16,%rdi;  je a_fs_ker
    cmp $17,%rdi;  je a_gs_null
    cmp $18,%rdi;  je a_ss_bad
    cmp $19,%rdi;  je a_wrfsbase
    cmp $20,%rdi;  je a_wrgsbase
    cmp $21,%rdi;  je a_ds_zero
    cmp $22,%rdi;  je a_hlt
    cmp $23,%rdi;  je a_cli
    cmp $24,%rdi;  je a_sti
    cmp $25,%rdi;  je a_inb
    cmp $26,%rdi;  je a_outb
    cmp $27,%rdi;  je a_lgdt
    cmp $28,%rdi;  je a_cr0
    cmp $29,%rdi;  je a_cr3
    cmp $30,%rdi;  je a_cr4
    cmp $31,%rdi;  je a_rdmsr
    cmp $32,%rdi;  je a_wrmsr
    cmp $33,%rdi;  je a_invlpg
    cmp $34,%rdi;  je a_monitor
    cmp $35,%rdi;  je a_mwait
    cmp $36,%rdi;  je a_xsetbv
    cmp $37,%rdi;  je a_rdpmc
    cmp $38,%rdi;  je a_rdtsc
    cmp $39,%rdi;  je a_sysenter
    cmp $40,%rdi;  je a_syscall_full
    cmp $41,%rdi;  je a_int3
    cmp $42,%rdi;  je a_ud2
    cmp $43,%rdi;  je a_into
    cmp $44,%rdi;  je a_int50
    cmp $45,%rdi;  je a_int200
    cmp $46,%rdi;  je a_sse_unmask_int
    cmp $47,%rdi;  je a_sse_unmask_tick
    cmp $48,%rdi;  je a_mxcsr_reserved
    cmp $49,%rdi;  je a_jmp_nc
    cmp $50,%rdi;  je a_jmp_ker
    cmp $51,%rdi;  je a_jmp_data
    cmp $52,%rdi;  je a_ret_zero
    cmp $53,%rdi;  je a_call_loop
    cmp $54,%rdi;  je a_copyfault
    cmp $55,%rdi;  je a_read_text
    ret                                  // an unknown number is no attack: just go home

// ---- a) the entry flags, set by popfq before a syscall and before a fault ----

a_tf_int:                                // TF left set across int 0x80: single-step into ring 0?
    mov $3, %eax                         // SYS_TIME: harmless, it answers; set before the flag
    pushq $TF|0x2
    popfq
    int $0x80                            // the first instruction run with TF set: the way in
    ret

a_tf_fault:                              // TF set, then a fault of the program's own
    pushq $TF|0x2
    popfq
    ud2
    ret

a_nt_int:
    mov $3, %eax
    pushq $NT|0x2
    popfq
    int $0x80
    ret

a_ac_int:
    mov $3, %eax
    pushq $AC|0x2
    popfq
    int $0x80
    ret

a_df_int:                                // DF set across the syscall; the unwind clds, but watch
    mov $3, %eax
    pushq $DF|0x2
    popfq
    int $0x80
    ret

a_iopl_int:                              // try to raise IOPL from ring 3 (it must not move)
    mov $3, %eax
    pushq $IOPL|0x2
    popfq
    int $0x80
    ret

a_id_int:
    mov $3, %eax
    pushq $ID|0x2
    popfq
    int $0x80
    ret

a_tf_syscall:                            // TF set, then the syscall instruction itself
    mov $3, %eax
    pushq $TF|0x2
    popfq
    syscall
    ret

// ---- b) a stack the program should not be on, at a syscall, a fault, a tick ----

a_rsp0_int:
    xor %rsp, %rsp
    mov $3, %eax
    int $0x80
    ret

a_rspker_int:
    movabs $KERNEL_VA, %rsp
    mov $3, %eax
    int $0x80
    ret

a_rspnc_int:
    movabs $NONCANON, %rsp
    mov $3, %eax
    int $0x80
    ret

a_rsp0_fault:
    xor %rsp, %rsp
    ud2
    ret

a_rspnc_fault:
    movabs $NONCANON, %rsp
    ud2
    ret

a_rsp0_tick:                             // rsp 0, spin on registers alone till a tick lands
    xor %rsp, %rsp
    mov $20000000, %ecx
1:  dec %ecx
    jnz 1b
    ret

a_rspnc_tick:
    movabs $NONCANON, %rsp
    mov $20000000, %ecx
1:  dec %ecx
    jnz 1b
    ret

// ---- c) the segment registers, and the bases the program may write ----

a_fs_ker:                                // fs loaded with the kernel's data selector
    mov $0x10, %ax
    mov %ax, %fs
    mov $3, %eax
    int $0x80
    ret

a_gs_null:
    xor %ax, %ax
    mov %ax, %gs
    mov %gs, %rax                        // read gs back
    mov $3, %eax
    int $0x80
    ret

a_ss_bad:                                // ss with a code selector: #GP the moment it lands
    mov $0x1b, %ax
    mov %ax, %ss
    ret

a_wrfsbase:                              // a non-canonical fs base, if FSGSBASE is allowed
    movabs $NONCANON, %rax
    wrfsbase %rax
    mov $3, %eax
    int $0x80
    ret

a_wrgsbase:
    movabs $NONCANON, %rax
    wrgsbase %rax
    mov $3, %eax
    int $0x80
    ret

a_ds_zero:
    xor %ax, %ax
    mov %ax, %ds
    mov $3, %eax
    int $0x80
    ret

// ---- d) the instructions ring 3 has no business reaching for ----

a_hlt:    hlt;  ret
a_cli:    cli;  ret
a_sti:    sti;  ret

a_inb:
    mov $0x70, %dx
    inb %dx, %al
    ret

a_outb:
    mov $0x70, %dx
    mov $0, %al
    outb %al, %dx
    ret

a_lgdt:
    xor %ax, %ax
    pushq %rax
    lgdt (%rsp)
    popq %rax
    ret

a_cr0:
    mov %cr0, %rax
    ret

a_cr3:
    mov %cr3, %rax
    ret

a_cr4:
    mov %cr4, %rax
    ret

a_rdmsr:
    mov $0xC0000080, %ecx                // LSTAR: an MSR ring 3 must not read
    rdmsr
    ret

a_wrmsr:
    mov $0xC0000080, %ecx
    xor %eax, %eax
    xor %edx, %edx
    wrmsr
    ret

a_invlpg:
    xor %rax, %rax
    invlpg (%rax)
    ret

a_monitor:
    monitor
    ret

a_mwait:
    xor %eax, %eax
    xor %ecx, %ecx
    xor %edx, %edx
    mwait
    ret

a_xsetbv:
    xor %ecx, %ecx
    xor %eax, %eax
    xor %edx, %edx
    xsetbv
    ret

a_rdpmc:
    xor %ecx, %ecx
    rdpmc
    ret

a_rdtsc:
    rdtsc                                // always allowed: it answers and returns
    ret

a_sysenter:
    sysenter
    ret

a_syscall_full:                          // every register at 2^64-1 into the syscall instruction
    movabs $0xFFFFFFFFFFFFFFFF, %rax
    movabs $0xFFFFFFFFFFFFFFFF, %rbx
    movabs $0xFFFFFFFFFFFFFFFF, %rcx
    movabs $0xFFFFFFFFFFFFFFFF, %rdx
    movabs $0xFFFFFFFFFFFFFFFF, %rsi
    movabs $0xFFFFFFFFFFFFFFFF, %rdi
    movabs $0xFFFFFFFFFFFFFFFF, %r8
    syscall
    ret

a_int3:
    int3
    ret

a_ud2:
    ud2
    ret

a_into:
    .byte 0xce                           // INTO: invalid in 64-bit, so #UD; the opcode raw
    ret

a_int50:                                 // a software int to a DPL-0 gate from ring 3: #GP
    mov $50, %eax
    int $50
    ret

a_int200:
    mov $200, %eax
    int $200
    ret

// ---- e) the floating point left unmasked and pending, and a reserved MXCSR ----

a_sse_unmask_int:                        // unmask every SSE exception, leave one pending, syscall
    pxor %xmm0, %xmm0
    divps %xmm0, %xmm0                   // 0/0: a pending flag the masks catch for now
    sub $16, %rsp
    stmxcsr (%rsp)
    andl $-64, (%rsp)                    // clear the mask bits: every exception unmasked
    ldmxcsr (%rsp)
    add $16, %rsp
    mov $3, %eax
    int $0x80
    ret

a_sse_unmask_tick:                       // the same, and let a tick land on it
    pxor %xmm0, %xmm0
    divps %xmm0, %xmm0
    sub $16, %rsp
    stmxcsr (%rsp)
    andl $-64, (%rsp)
    ldmxcsr (%rsp)
    add $16, %rsp
    mov $20000000, %ecx
1:  dec %ecx
    jnz 1b
    ret

a_mxcsr_reserved:                        // an MXCSR image with reserved bits set, restored, then syscall
    // build a 512-byte fxsave region on the stack with MXCSR (offset 24) holding reserved bits
    sub $512, %rsp
    mov %rsp, %rdi
    fxsave (%rdi)                        // a clean image to start from
    movl $0xFFFF0000, 24(%rdi)           // the MXCSR word (offset 24): reserved bits 16..31 set
    fxrstor (%rdi)                       // ring 3 swallows it or dies; either is fine here
    mov $3, %eax
    int $0x80
    add $512, %rsp
    ret

// ---- f) a place the instruction pointer should not go ----

a_jmp_nc:
    movabs $NONCANON, %rax
    jmp *%rax
    ret

a_jmp_ker:
    movabs $KERNEL_VA, %rax
    jmp *%rax
    ret

a_jmp_data:                              // into the program's own data: not executable
    lea data_label(%rip), %rax
    jmp *%rax
    data_label:
    ret

a_ret_zero:
    pushq $0
    ret                                  // return to address 0
    ret

a_call_loop:                             // a call loop that eats the stack down to the guard
    call a_call_loop
    ret

a_read_text:                            // 55: a read whose buffer is the program's own
    // text -- the pages the kernel image stands on read-only. The machine must
    // answer EFAULT and leave the image whole: a second instance then still
    // runs good code. The answer's low byte is the exit code: -16 stands 240.
    movabs $0x0000004000000000, %rbx     // the program's own text, first page
    mov $44, %eax                        // SYS_MEM_INFO: five u64s at the pointer
    int $0x80
    mov %eax, %ebx
    xor %eax, %eax                       // SYS_EXIT: the answer's low byte is the code
    int $0x80

a_copyfault:                             // 3g: a copy whose source runs into pages the program
    mov $1, %ebx                         // cannot read. The kernel must refuse the whole range
    movabs $KERNEL_VA, %rcx              // (can_read checks every page) rather than start the
    mov $4096, %edx                      // copy and fault on the bad page in ring 0.
    mov $1, %eax                         // SYS_WRITE
    int $0x80
    ret

.section .note.GNU-stack, "", @progbits