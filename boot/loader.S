// Stage 2 of the BloodOS boot loader: 16-bit real-mode code linked at 0x8000,
// started by stage 1 (from an El Torito CD image or an MBR on a disk or USB
// stick). It does everything the kernel needs before the jump:
//
//   - checks the CPU is 64-bit capable (CPUID),
//   - enables and verifies the A20 line (fast gate, then the keyboard
//     controller),
//   - walks the BIOS memory map (INT 15h E820) and turns it into a multiboot
//     memory map, refusing to start with too little memory,
//   - reads the kernel with the INT 13h disk extensions in small pieces
//     through a buffer below 1 MiB, copies it high in protected mode (real
//     mode cannot reach past 64 KiB of a segment, and a real CPU or KVM
//     raises #GP on the first word above the limit) and zeroes what is past
//     the end of the file (.bss), adding every word up as it goes, and
//     checks the sum against the one baked into this loader at build time,
//   - asks VBE (INT 10h 4F00-4F02) for a linear 1024x768x32 mode, else any
//     32-bit mode of at least 800x600, copies the text-mode glyph plane out
//     first (the desktop's font) and sets the mode,
//   - builds the multiboot information block the kernel already knows from
//     QEMU's -kernel boot (same layout, plus a few fields of our own at the
//     end: the framebuffer and the glyph copy), and
//   - enters 32-bit protected mode and jumps to the kernel at 1 MiB with
//     eax = the multiboot magic and ebx = the information block, so boot.S
//     does not change.
//
// Every wait is bounded and nothing is trusted: a bad BIOS, a short read or a
// corrupt kernel ends in a plain text message on the screen and the serial
// line, then a halt. BIOS calls may clobber any register, so every piece of
// state that crosses one lives in memory, and DS is kept at 0 except inside
// the subroutine touching a structure above 64 KiB.
#include "loader_defs.inc"    // KERNEL_LBA KERNEL_SECTORS KERNEL_SUM KERNEL_ENTRY BSS_WORDS

// Where things live in low memory. BASEU is BASE, or 0x10000 when the BIOS
// parked its extended data area over BASE; every structure is reached through
// BASEU, so both fit below 1 MiB. The E820 buffer sits at 0x5000, below
// 64 KiB, so DS = 0 reaches it; the kernel read buffer has a segment of its own.
.set BASE,   0x28000
.set INFO,   BASE                 // multiboot information block (128 bytes)
.set MMAP,   BASE + 0x1000        // memory map entries, 64 of them
.set VBEI,   BASE + 0x1800        // scratch for the VBE info block
.set VBEM,   BASE + 0x1A00        // scratch for a mode info block
.set BUF,    0x5000               // E820 buffer
.set KBUF,   0x40000              // the kernel read buffer, 32 KiB: above every
                                  // structure of either base, below any BIOS data
.set KCHUNK, 32768                // bytes one BIOS call reads: 64 disk sectors
.set GLYPH,  BASE + 0x3000        // copy of the text-mode glyph plane
// Scratch below the boot sector (0x7B00 holds a disk address packet).
.set DRV,    0x7B10               // boot drive, from the BIOS in DL
.set TOTK,   0x7B14               // total usable memory, KiB
.set BELO,   0x7B18               // usable memory below 1 MiB, KiB
.set DONE,   0x7B1C               // kernel bytes copied so far
.set LEFT,   0x7B20               // kernel sectors left to read
.set GFXA,   0x7B24               // framebuffer address, 0 when none
.set GPIT,   0x7B28               // its pitch
.set GWX,    0x7B2C               // its width
.set GHY,    0x7B30               // its height
.set GBPP,   0x7B34               // its bits per pixel
.set VMOD,   0x7B38               // the VBE mode number chosen
.set BEST,   0x7B3A               // fallback mode found so far
.set BASEU,  0x7B3C               // the structure base actually used
.set ES1,    0x7B40               // A20 test saves
.set ES2,    0x7B46
.set MMCNT,  0x7B44               // memory map entries written
.set MML,    0x7B46               // memory map length in bytes
.set E8CNT,  0x7B4A               // E820 loop counter
.set E8CONT, 0x7B4C               // E820 continuation value
.set EO,     0x7B50               // offset inside the E820 buffer
.set PASS,   0x7B52               // VBE pass: 1 then 2
.set LISTSEG, 0x7B54              // VBE mode list segment
.set LISTOFF, 0x7B56              // VBE mode list offset
.set MODEN,  0x7B58               // the mode number being examined
.set GCNT,   0x7B5A               // glyph copy counter
.set WORDS,  0x7B5C               // words in the current kernel chunk
.set LSI,    0x7B60               // position in the VBE mode list
.set KLTRY,  0x7B62               // read retries left for this chunk
.set SHIFT,  0x7B63               // log2 of the drive's INT 13h sector size
.set CHB,    0x7B6C               // bytes in the kernel chunk being read now
.set CHW,    0x7B6E               // words in that chunk
.set KATT,   0x7B70               // kernel re-reads so far
.set TOTB,   0x7B74               // kernel image bytes
.set CSZ,    0x7B78               // bytes per chunk, halved on each re-read
.set SO,     0x7B7A               // the chunk's offset inside KBUF
.set KCH,    0x7B7C               // times this chunk came back like its neighbour
.set E8TRY,  0x7B64               // INT 15h E820 retries left for this entry
.set CS16,   0x7B66               // the CS the loader was entered with
.set RETOFF, 0x7B68               // far pointer back into real mode: offset
.set RETSEG, 0x7B6A               // and segment
.set SUMLO_EXP, KERNEL_SUM % 0x10000
.set SUMHI_EXP, (KERNEL_SUM >> 16) % 0x10000

// Port I/O: an immediate value only fits ports below 256 (the E6 form), a
// register value goes through DX (the EC/ED/EE forms). gas in 16-bit mode
// refuses the immediate forms with a port register, so the E6 form is bytes.
.macro OUTI port, val
    movb  $\val, %al
    .if \port < 256
    .byte 0xE6, \port
    .else
    movw  $\port, %dx
    outb  %al, %dx
    .endif
.endm
.macro OUTR port, reg
    movw $\port, %dx
    outb \reg, %dx
.endm
.macro IN8 port, reg
    movw $\port, %dx
    inb %dx, \reg
.endm
.macro INW port, reg
    movw $\port, %dx
    inw %dx, \reg
.endm
// The segment of BASEU + off, into a segment register.
.macro STRSEG off, sr
    movl BASEU, %eax
    addl $\off, %eax
    shrl $4, %eax
    movw %ax, \sr
.endm
// DEBUG_LOADER builds put a single marker byte on the serial line at each
// stage, so a hang or a death can be placed between two of them.
#ifdef DEBUG_LOADER
.macro MARK ch
#ifndef NOSER
    pushw %ax
    movb $\ch, %al
    call ser_put
    popw %ax
#endif
.endm
#else
.macro MARK ch
.endm
#endif

.code16
.section .text
.global _loader
_loader:
    cli
    // Normalise the code segment: some BIOSes start the boot image at
    // 07C0:0000, some at 0000:7C00. A far jump to this same instruction with
    // CS = 0 makes every later absolute offset true whatever the entry was.
    ljmp  $0, $kl_ent
kl_ent:
    movw  %cs, %ax                 // now zero: the protected-mode copy comes
    movw  %ax, CS16                // back here through this segment
    cld
    xorw  %ax, %ax
    movw  %ax, %ds
    movw  %ax, %es
    movw  %ax, %ss
    movw  $0x7A00, %sp
#ifdef PROBE_MEM
    // Diagnostic build: where can a counter stand so a warm reset keeps it?
    // CMOS writes do not stick in this QEMU, and low RAM may be the BIOS's
    // own. For each candidate address: print the byte as it stands, stand a
    // 0x5A marker in it, reset through the keyboard controller, print again.
    // From the second round on, an address that survived shows as a 'Z'.
    xorw  %si, %si
1:  movw  probe_mem(%si), %ax
    cmpw  $0xFFFF, %ax
    je    2f
    pushw %si
    pushw %ax
    shrw  $4, %ax
    movw  %ax, %es
    xorw  %bx, %bx
    movb  (%bx), %al
    pushw %ax
    call  ser_put
    popw  %ax
    popw  %ax
    shrw  $4, %ax
    movw  %ax, %es
    xorw  %bx, %bx
    movb  $0x5A, (%bx)
    popw  %si
    addw  $2, %si
    jmp   1b
2:  movb  $0x20, %al
    call  ser_put
    movb  $0x0A, %al
    call  ser_put
    movb  $0xFE, %al
    out   %al, $0x64
    hlt
#endif
    movb  %dl, DRV
    // The start count: two bytes of low RAM, 0x2000 and 0x2001, that the
    // warm-reset probe (PROBE_MEM) shows the BIOS leaves alone, with the
    // count's check beside it. The entry of every start stands the next try's
    // number in them, because that is the one window a warm reset keeps: a
    // write made later in the boot does not live until the entry of the
    // start after it, which the probes say plainly. kl_reset only reads the
    // number back out of RAM, and the kernel clears the count when it starts.
    movb  0x2000, %al
    movb  %al, %bl
    xorb  $0xC3, %bl
    cmpb  0x2001, %bl
    je    18f
    movb  $0, %al
18: incb  %al
    movb  %al, 0x2000
    xorb  $0xC3, %al
    movb  %al, 0x2001
    // A CD drive number is 0xE0 or above and this BIOS talks to it in
    // 2048-byte blocks; a disk or USB stick speaks 512-byte sectors. SHIFT
    // holds log2 of whichever one applies, for the kernel read below.
    cmpb  $0xE0, %dl
    jae   10f
    movb  $9, SHIFT
    jmp   11f
10: movb  $11, SHIFT
11:
    MARK  'A'

    // Where may the structures go? The BIOS extended data area (its segment
    // is stored in memory at 0x40E) usually lives near the top of
    // conventional memory; if it covers BASE, fall back to 0x10000, which
    // nothing claims.
#ifndef NO_BASECHK
    movw  0x40E, %ax               // the EBDA segment, in the BIOS data area
    testw %ax, %ax
    jz    1f
    movzwl %ax, %eax
    shll  $4, %eax
    movl  $BASE + 0x4000, %ecx
    cmpl  %ecx, %eax
    jb    2f
1:  movl  $BASE, BASEU
    jmp   3f
2:  movl  $0x10000, BASEU
#else
    movl  $BASE, BASEU
#endif
3:
    MARK  'B'
#ifndef NO_BANNER
    movw  $m_boot, %si
    call  puts
#endif
    MARK  'C'

    // ---- the CPU must be 64-bit capable ------------------------------------
    // The extended leaf limit comes from leaf 0x80000000, not leaf 0.
#ifndef NO_CPUCHK
    movl  $0x80000000, %eax
    cpuid
    cmpl  $0x80000001, %eax
    jb    no64
    movl  $0x80000001, %eax
    cpuid
    testl $0x20000000, %edx         // LM: long mode available
    jz    no64
#endif
    MARK  'D'

    // ---- A20 ----------------------------------------------------------------
#ifndef NO_A20
    call  a20_on
    jc    no_a20
#endif
    MARK  'E'

    // ---- the memory map ------------------------------------------------------
#ifndef NO_E820
    call  e820_scan
#else
    movl  $65536, TOTK              // debug builds may skip the scan
#endif
    MARK  'F'
    movl  TOTK, %eax
    cmpl  $16384, %eax              // 16 MiB minimum
    jb    no_mem
    MARK  'G'

    // ---- the kernel: read, checksum, copy ------------------------------------
    call  kernel_load
    MARK  'H'

    // ---- graphics: glyphs first, then the mode --------------------------------
    call  glyph_copy
    MARK  'I'
    call  vbe_find
    MARK  'J'

    // ---- the multiboot information block --------------------------------------
    call  info_build
    MARK  'K'

    // ---- 32-bit protected mode, and go ----------------------------------------
    MARK  'L'
    call  pm_jump

// ---- failures ---------------------------------------------------------------
no64:
    movw  $m_no64, %si
    call  puts
    jmp   die
no_a20:
    movw  $m_a20, %si
    call  puts
    jmp   die
no_mem:
    movw  $m_mem, %si
    call  puts
    jmp   die
kl_fail:
    // A drive or a BIOS that will not read a big chunk gets small ones, from
    // this chunk on; only a small one that fails is a bad disk.
    cmpw  $2048, CSZ
    jbe   1f
    movw  $2048, CSZ
    jmp   kl_loop
1:
    movw  $m_disk, %si
    call  puts
    jmp   kl_reset
sum_fail:
    movw  $m_sum, %si
    call  puts
    jmp   die
kl_chs:
    movw  $m_chs, %si
    call  puts
die:
    cli
1:  hlt
    jmp   1b

// ---- output -------------------------------------------------------------------
// puts: SI = NUL-terminated string; every byte to the screen (INT 10h
// teletype, which stops working once a graphics mode is set) and to the serial
// line (a bounded wait, so a dead port cannot hang the loader).
puts:
    cld
1:  lodsb
    testb %al, %al
    jz    2f
    pushw %ax
    pushw %si                      // a real BIOS may destroy SI in the call
    sti                            // real BIOSes expect interrupts on here
    movb  $0x0E, %ah
    movb  $0, %bl
    int   $0x10
    cli
    cld                            // and it may leave the direction flag set
    popw  %si
    popw  %ax
    call  ser_put
    jmp   1b
2:  ret

// ser_put: AL to COM1, waiting at most 100000 polls for the transmitter.
// The poll reads the line status into AL, so the character is kept on the
// stack across the wait and only written out afterwards.
ser_put:
    pushw %ax
    pushw %cx
    movw  $100000, %cx
1:  IN8   0x3FD, %al
    testb $0x20, %al
    jnz   2f
    loop  1b
2:  popw  %cx
    popw  %ax
    OUTR  0x3F8, %al
    ret


// ---- A20 ----------------------------------------------------------------------
// a20_on: CF clear when the line works afterwards. Try the fast gate first,
// then the keyboard controller; both are verified by writing different
// patterns to two addresses one megabyte apart and reading them back.
a20_on:
    call  a20_test
    jz    a20_ok                    // ZF set: already on
    IN8   0x92, %al                 // fast A20 gate
    testb $2, %al
    jnz   1f
    orb   $2, %al
    OUTR  0x92, %al
1:  call  a20_test
    jz    a20_ok
    // The keyboard controller: read its command byte, set bit 1, write it
    // back. Every wait is a bounded poll.
    movw  $100000, %cx
1:  IN8   0x64, %al
    testb $2, %al
    jz    2f
    loop  1b
    stc
    ret
2:  OUTI  0x64, 0x20                // read the command byte
    movw  $100000, %cx
1:  IN8   0x64, %al
    testb $1, %al
    jnz   2f
    loop  1b
    stc
    ret
2:  IN8   0x60, %al                 // the command byte
    orb   $2, %al                   // A20 enable
    movw  $100000, %cx
1:  IN8   0x64, %al
    testb $2, %al
    jz    2f
    loop  1b
    stc
    ret
2:  OUTI  0x64, 0x60                // write the command byte: the next byte
    OUTR  0x60, %al                 // to 0x60 is the new command byte
    call  a20_test
    jnz   a20_fail
a20_ok:
    clc
    ret
a20_fail:
    stc
    ret

// a20_test: ZF set when 0x6000 and 0x106000 do not alias, i.e. the A20 line
// works. Both words are saved and restored.
a20_test:
    pushw %ax
    pushw %bx
    movw  0x6000, %ax
    movw  %ax, ES1
    movw  $0x1000, %ax
    movw  %ax, %es
    movw  %es:0x6000, %ax
    movw  %ax, ES2
    movw  $0xAAAA, %ax
    movw  %ax, 0x6000
    movw  %ax, %es:0x6000
    movw  $0x5555, %ax
    movw  %ax, %es:0x6000
    movw  0x6000, %bx
    cmpw  $0xAAAA, %bx
    jne   1f
    movw  %es:0x6000, %bx
    cmpw  $0x5555, %bx
    jne   1f
    // restore, without touching the flags the caller tests
    movw  ES1, %ax
    movw  %ax, 0x6000
    movw  ES2, %ax
    movw  %ax, %es:0x6000
    xorw  %ax, %ax
    movw  %ax, %es
    popw  %bx
    popw  %ax
    ret
1:  movw  ES1, %ax
    movw  %ax, 0x6000
    movw  ES2, %ax
    movw  %ax, %es:0x6000
    xorw  %ax, %ax
    movw  %ax, %es
    popw  %bx
    popw  %ax
    ret

// ---- the memory map -------------------------------------------------------------
// e820_scan: walk INT 15h E820 (at most 64 entries), total the usable memory
e820_scan:
    movl  $0, TOTK
    movl  $0, BELO
    movl  $0, MMCNT
    movl  $0, MML
    movw  $64, E8CNT
    movw  $0, EO
1:  // ES:DI points at this entry's slot in the buffer; the BIOS writes there.
    movw  $0x500, %ax                // BUF's segment (0x5000 >> 4)
    movw  %ax, %es
    movw  EO, %di
    movb  $3, E8TRY
e8retry:
    sti                            // real BIOSes expect interrupts on here
    movw  $0xE820, %ax
    movl  $0x534D4150, %edx         // "SMAP"
    movl  $24, %ecx
    int   $0x15
    cli
    cld
    jnc   e8again
    decb  E8TRY
    jz    3f
    movw  $0, %cx
e8pause:loop e8pause
    jmp   e8retry
e8again:
    // The BIOS must answer with the SMAP signature and a packet at least
    // as wide as the fields we read; anything else means the call failed.
    cmpl  $0x534D4150, %eax
    jne   3f
    cmpw  $20, %cx
    jb    3f
    // DS and ES again: a BIOS call may leave them anywhere.
    xorw  %ax, %ax
    movw  %ax, %ds
    movw  $0x500, %ax
    movw  %ax, %es
    movl  %ebx, E8CONT              // 0: this was the last entry
    // Something in the low megabyte is not trusted to leave the BIOS
    // buffer alone, so the entry is copied to a private slab at 0x5400
    // straight away and everything below reads from there.
    movw  $0x540, %ax
    movw  %ax, %es
    movw  EO, %di
    movw  $0x5000, %si
    addw  EO, %si
    movw  $24, %cx
    rep movsb
    xorw  %ax, %ax
    movw  %ax, %ds
    // An entry of length zero carries nothing: skip it.
    movw  $0x5400, %si
    addw  EO, %si
    cmpl  $0, 8(%si)
    jne   e8len
    cmpl  $0, 12(%si)
    je    e8next
e8len:
    // A region four gibibytes or more across is not a thing any real
    // firmware reports: this is the BIOS running past the end of the map,
    // so stop here rather than let one bad entry poison the totals.
    movl  12(%si), %ecx
    testl %ecx, %ecx
    jnz   3f
    // --- usable memory below 1 MiB ---
    movl  4(%si), %ecx              // base, high
    testl %ecx, %ecx
    jnz   4f
    movl  (%si), %eax               // base, low
    cmpl  $0x100000, %eax
    jae   4f
    movl  $0x100000, %edx
    subl  %eax, %edx                // room below 1 MiB
    movl  8(%si), %eax              // length, low
    cmpl  %edx, %eax
    jbe   2f
    movl  %edx, %eax
2:  shrl  $10, %eax
    addl  %eax, BELO
4:  // --- total usable ---
    movl  12(%si), %ecx             // length, high
    testl %ecx, %ecx
    jnz   5f
    movl  8(%si), %eax
    shrl  $10, %eax
    addl  %eax, TOTK
    jmp   6f
5:  movl  $0xFFF00000, TOTK         // more than 4 GiB: plenty
6:  // --- the multiboot entry: size, addr, len, type ---
    movl  (%si), %eax
    pushl %eax
    movl  4(%si), %eax
    pushl %eax
    movl  8(%si), %eax
    pushl %eax
    movl  12(%si), %eax
    pushl %eax
    movl  16(%si), %eax             // type
    cmpl  $3, %eax
    je    7f
    cmpl  $4, %eax
    je    8f
    cmpl  $1, %eax
    je    9f
    movl  $4, %eax
    jmp   9f
7:  movl  $2, %eax
    jmp   9f
8:  movl  $3, %eax
9:  pushl %eax
    STRSEG 0x1000, %ds
    movl  MML, %edi
    movl  $20, 0(%di)               // the size field does not count itself
    popl  %eax
    movl  %eax, 20(%di)             // type
    popl  %eax
    movl  %eax, 16(%di)             // length, high
    popl  %eax
    movl  %eax, 12(%di)             // length, low
    popl  %eax
    movl  %eax, 8(%di)              // base, high
    popl  %eax
    movl  %eax, 4(%di)              // base, low
    xorw  %ax, %ax
    movw  %ax, %ds
    movl  MML, %eax
    addl  $24, %eax
    movl  %eax, MML
    movl  MMCNT, %eax
    addl  $1, %eax
    movl  %eax, MMCNT
e8next:
    movw  EO, %ax
    addw  $24, %ax
    movw  %ax, EO
    decw  E8CNT
    jz    3f
    movl  E8CONT, %eax
    testl %eax, %eax
    jnz   1b
3:  xorw  %ax, %ax
    movw  %ax, %ds
    movw  %ax, %es
    ret
// ---- the kernel -------------------------------------------------------------------
// kernel_load: read KERNEL_SECTORS sectors from KERNEL_LBA in chunks of 64
// through KBUF, copy each chunk to 0x100000 + DONE, and add every word up.
// Past the end of the file the image is zero (.bss). The sum must equal
// KERNEL_SUM, baked in at build time.
//
// Real mode cannot do the copying: every segment stops at 64 KiB, and a real
// CPU or KVM raises #GP on the first access above the limit (TCG does not
// check, which is why the bug hid). So each chunk, and the .bss zeroing, runs
// in a protected-mode window: interrupts off, the GDT loaded, the protection
// enable set, a short jump to flush the pipeline, flat 4 GiB data segments,
// the copy, then a 64 KiB real-mode-like data segment, the protection cleared
// and a far jump back into real mode that reloads CS. The window is repeated
// for every chunk, because a BIOS call may reset the segment limits.
kernel_load:
    movb  $0, KATT
kl_body:
    // A BIOS may offer this drive in CHS mode only: without the disk
    // extensions there is no way to read the kernel, so say so plainly.
    sti
    movb  $0x41, %ah
    movb  DRV, %dl
    int   $0x13
    cli
    cld
    jnc   kl_ext
    jmp   kl_chs
kl_ext:
    cmpw  $0xAA55, %bx              // the extensions' signature
    jne   kl_chs
    // The far pointer back into real mode: the offset of each window's way
    // out, and the segment the loader was entered with (stage 1 normalises
    // it to zero).
    movw  CS16, %ax
    movw  %ax, RETSEG
    movl  $0, DONE
    // The chunk: 32 KiB. Every BIOS call and every window below has a fixed
    // price, and at 2 KiB a chunk the image took over half a minute from a USB
    // stick. A drive that will not read that much at once gets 2 KiB chunks
    // from there on (kl_fail); a re-read keeps the size it has, for halving
    // it never healed a bad read.
    movw  $KCHUNK, CSZ
    movl  $KERNEL_SECTORS, %eax
    shll  $9, %eax
    movl  %eax, TOTB
    xorw  %bp, %bp                   // running sum: BP = low 16 bits,
    xorw  %bx, %bx                   // BX = how often it carried
    // The disk address packet at 0x7B00, in the layout GRUB and SeaBIOS use:
    // size, reserved, sector count, buffer offset, buffer segment, LBA (quad).
    // The buffer is KBUF.
    movb  $16, 0x7B00
    movb  $0, 0x7B01
    movw  $0, 0x7B04
    movw  $(KBUF >> 4), 0x7B06
    movl  $0, 0x7B0C                // the LBA is a quad: clear its top half too
kl_loop:
    movb  $0, KCH                   // a fresh chunk gets its whole suspicion
    movl  TOTB, %eax
    subl  DONE, %eax
    testl %eax, %eax
    jz    kl_bss
#ifdef DEBUG_LOADER
    testb $0xFF, %al
    jnz   kl_dot
    movb  $0x2E, %al                 // '.'
    call  ser_put
kl_dot:
#endif
    // This chunk: a whole one while the image holds it, else what is left.
    movzwl CSZ, %ecx
    cmpl  %eax, %ecx
    jbe   1f
    movl  %eax, %ecx                 // a part chunk at the end
1:  movw  %cx, CHB
    movzwl %cx, %eax
    shrl  $1, %eax
    movw  %ax, CHW
    // The packet: the drive's unit (a sector, or a CD's block), the count
    // this chunk spans, and the first unit of it.
    movb  SHIFT, %cl
    movl  $1, %eax
    shll  %cl, %eax                  // the unit's bytes
    decl  %eax
    movl  DONE, %esi
    andl  %eax, %esi                 // the chunk's offset inside its unit
    movw  %si, SO
    movzwl CHB, %ecx
    addl  %esi, %ecx
    addl  %eax, %ecx                 // offset + chunk + unit - 1
    movb  SHIFT, %cl
    shrl  %cl, %ecx
    movw  %cx, 0x7B02
    movl  DONE, %eax
    movb  SHIFT, %cl
    shrl  %cl, %eax
    addl  $KERNEL_LBA, %eax
    movl  %eax, 0x7B08              // DAP: first block or sector
    // Read the chunk, trying a few times: a drive that is still settling
    // (or a BIOS that needs a second look at the media) fails once in a
    // while, and a retry is what every bootloader does.
    movb  $4, KLTRY
kl_retry:
    sti
    movb  $0x42, %ah
    movb  DRV, %dl
    movw  $0x7B00, %si
    int   $0x13
    cli
    cld
    jnc   kl_read
    decb  KLTRY
    jz    kl_fail
    // The read failed: the BIOS timed out inside the USB transfer, and the
    // completion it lost leaves every later read one block behind. Read the
    // chunk once more and throw the answer away: that is the read which
    // absorbs the lag, so the retry below gets the block it asked for.
    movb  $0x42, %ah
    movb  DRV, %dl
    movw  $0x7B00, %si
    sti
    int   $0x13
    cli
    cld
    movb  $64, %dl                   // a pause between tries: a drive that
kl_pause1:
    movw  $0, %cx                    // is still settling needs a moment
kl_pause2:
    loop  kl_pause2
    decb  %dl
    jnz   kl_pause1
    jmp   kl_retry
kl_read:
    // --- the protected-mode window: copy the chunk to 0x100000 + DONE ---
    movw  $kl_rt16, RETOFF
    cli
    lgdt  gdtp
    movl  %cr0, %eax
    orl   $1, %eax
    movl  %eax, %cr0
    jmp   kl_pm1
kl_pm1:
    movw  $0x10, %ax                 // flat 4 GiB data
    movw  %ax, %ds
    movw  %ax, %es
    movl  $KBUF, %esi
    addl  SO, %esi
    movl  DONE, %edi
    addl  $0x100000, %edi
    movzwl CHW, %ecx
    .byte 0x67                      // addr32: ESI/EDI as 32-bit pointers
    rep movsw
    // Stale check: a device out of step answers with the block before it, so
    // the chunk just read is compared with the one copied immediately below it
    // in memory. Equal means out of step -- or a chunk truly like its
    // neighbour, which the whole-image sum still guards: a dummy read absorbs
    // the lag and the chunk is read again, at most eight times, then it stands.
    cmpl  $0x100000, %edi
    jbe   2f                          // the first chunk has no neighbour
    movl  $KBUF, %esi
    addl  SO, %esi
    movl  DONE, %edi
    movzwl CHB, %eax
    subl  %eax, %edi
    addl  $0x100000, %edi
    movzwl CHB, %ecx
    .byte 0x67
    rep cmpsb
    jne   2f                          // different: a true read
    incb  KCH
    cmpb  $8, KCH
    jae   2f                          // taken as it stands
    movw  $kl_rt16c, RETOFF           // out of step: reset, read it again
2:  movw  $0x18, %ax                 // a 64 KiB segment, like real mode
    movw  %ax, %ds
    movw  %ax, %es
    movl  %cr0, %eax
    andl  $0xFFFFFFFE, %eax
    movl  %eax, %cr0
    ljmp  *RETOFF
kl_rt16:
    xorw  %ax, %ax
    movw  %ax, %ds
    movw  %ax, %es
    cld
    sti
    // Add the chunk's words into the running sum (SI walks KBUF + the offset),
    // counting the zero words on the way: a chunk that came back all zeroes is
    // a read the device answered with nothing. No true chunk of this image is
    // all zeroes but the padding at its end, and that stands after eight tries.
    movw  SO, %si
    movzwl CHW, %ecx
    xorw  %dx, %dx
    movw  $(KBUF >> 4), %ax          // the buffer's own segment, for this loop only
    movw  %ax, %ds
kl_sum1:
    lodsw
    addw  %ax, %bp
    jnc   kl_sum2
    incw  %bx
kl_sum2:
    testw %ax, %ax
    jne   kl_sum3
    incw  %dx
kl_sum3:
    loop  kl_sum1
    xorw  %ax, %ax
    movw  %ax, %ds
    cmpw  CHW, %dx
    jne   kl_sum4
    incb  KCH
    cmpb  $8, KCH
    jae   kl_sum4
    jmp   kl_rt16c               // out of step or answered with nothing
kl_sum4:
    // DONE += this chunk's bytes; one chunk done.
    movzwl CHB, %eax
    addl  %eax, DONE
    jmp   kl_loop
// The chunk came back like the one below it: the device is out of step. Read
// it once more and throw the answer away, so the read after it gets the block
// it asked for. The DAP still holds the chunk; the sum has not seen it yet.
kl_rt16c:
    xorw  %ax, %ax
    movw  %ax, %ds
    movw  %ax, %es
    cld
    cli
    movb  $0x42, %ah
    movb  DRV, %dl
    movw  $0x7B00, %si
    sti
    int   $0x13
    cli
    movb  $4, KLTRY
    jmp   kl_retry
kl_bss:
    // Zero what is past the end of the file: the kernel's .bss. It starts
    // KERNEL_SECTORS sectors in bytes above 1 MiB and runs above 1 MiB as
    // well, so this too is a protected-mode window.
    movl  $BSS_WORDS, %ecx
    testl %ecx, %ecx
    jz    kl_sum
    movw  $kl_rt16b, RETOFF
    cli
    lgdt  gdtp
    movl  %cr0, %eax
    orl   $1, %eax
    movl  %eax, %cr0
    jmp   kl_bss1
kl_bss1:
    movw  $0x10, %ax                 // flat 4 GiB data
    movw  %ax, %ds
    movw  %ax, %es
    movl  $0x100000, %edi
    movl  $KERNEL_SECTORS, %eax
    shll  $9, %eax
    addl  %eax, %edi                // 0x100000 + KERNEL_SECTORS * 512
    xorw  %ax, %ax
    .byte 0x67
    rep stosw
    movw  $0x18, %ax
    movw  %ax, %ds
    movw  %ax, %es
    movl  %cr0, %eax
    andl  $0xFFFFFFFE, %eax
    movl  %eax, %cr0
    ljmp  *RETOFF
kl_rt16b:
    xorw  %ax, %ax
    movw  %ax, %ds
    movw  %ax, %es
    cld
    sti
kl_sum:
    // The sum must match: BP holds the low 16 bits, BX the carry count.
    cmpw  $SUMLO_EXP, %bp
    jne   kl_bad
    cmpw  $SUMHI_EXP, %bx
    jne   kl_bad
    ret
kl_bad:
#ifdef HALT_FIRST_BAD
    // Diagnostic build: stop at the first bad sum, so a catcher can dump the
    // machine and compare it with the image while the fault is fresh.
    jmp   sum_fail
#endif
    jmp   kl_reread
kl_reread:
    // The sum is not the image's: the read was bad. Read the whole image
    // again at the same chunk size, twice, before giving up on the disk and
    // starting over: a re-read is said on the screen, "reading again (2 of
    // 3)", so a slow boot can be told from a broken one.
    cmpb  $2, KATT
    jae   kl_reset
    incb  KATT
    movw  $m_again, %si
    movw  $0x7A00, %di
1:  lodsb
    cmpb  $0x23, %al                  // the placeholder: the attempt's number
    jne   2f
    movb  KATT, %al
    addb  $0x31, %al
2:  testb %al, %al
    jz    3f
    movb  %al, (%di)
    incw  %di
    jmp   1b
3:  movb  $0, (%di)
    movw  $0x7A00, %si
    call  puts
    jmp   kl_body
// ---- the disk answers wrong: start over ---------------------------------------
// kl_reset: the read was bad and reading again did not heal it. TASK32 proved
// the device's own state stays wrong for the whole boot and that nothing in
// the loader puts it back — a machine reset does. So count the starts in two
// bytes of low RAM the warm-reset probe (PROBE_MEM) shows the BIOS leaves
// alone, with a check byte's worth of paranoia beside the count: a warm reset
// keeps both. Three starts and the machine stops with a sentence instead of
// looping for ever; the kernel clears the count when it starts.
kl_reset:
    movb  0x2000, %al              // the try's number the entry stood in
    cmpb  $3, %al
    jae   kl_dead
    movw  $m_reset, %si            // say the try: "starting over (2 of 3)"
    movw  $0x7A00, %di
2:  lodsb
    cmpb  $0x23, %al               // the placeholder: the try's number
    jne   3f
    movb  0x2000, %al
    addb  $0x30, %al
3:  testb %al, %al
    jz    4f
    movb  %al, (%di)
    incw  %di
    jmp   2b
4:  movb  $0, (%di)
    movw  $0x7A00, %si
    call  puts
    // Reset the machine: the reset port first, then the keyboard controller,
    // then a triple fault. Whichever one the machine answers, it never comes
    // back here; a port the machine ignores simply falls through to the next
    // one, and the die under the last is what a machine that answers none of
    // them ends in.
    movw  $0xCF9, %dx               // past 0xFF a port is named in DX only
    movb  $0x06, %al
    outb  %al, %dx
    movb  $0xFE, %al
    out   %al, $0x64
    cli
    lidt  kl_idtr
    int   $0x03
    jmp   die
kl_dead:
    movw  $m_dead, %si
    call  puts
    jmp   die
// ---- the text-mode glyphs ---------------------------------------------------------
// glyph_copy: copy the 8x16 font out of the VGA glyph plane (plane 2, 32 bytes
// per glyph slot, first 16 bytes used) into GLYPH, before a graphics mode
// takes the plane away. The register dance mirrors what the kernel's
// display.font() does in text mode.
glyph_copy:
    OUTI  0x3C4, 2                  // sequencer: planar, 8-bit... as text mode
    OUTI  0x3C5, 4
    OUTI  0x3C4, 4
    OUTI  0x3C5, 7
    OUTI  0x3CE, 4                  // graphics: read plane 2 only
    OUTI  0x3CF, 2
    OUTI  0x3CE, 5
    OUTI  0x3CF, 0
    OUTI  0x3CE, 6
    OUTI  0x3CF, 0
    movw  $0xA000, %ax
    movw  %ax, %ds
    xorw  %si, %si
    STRSEG 0x3000, %es
    xorw  %di, %di
    movw  $256, GCNT
1:  movw  $16, %cx
2:  movsb
    loop  2b
    addw  $16, %si                  // skip the rest of the 32-byte slot
    decw  GCNT
    jnz   1b
    OUTI  0x3C4, 2                  // put the sequencer and graphics back
    OUTI  0x3C5, 3
    OUTI  0x3C4, 4
    OUTI  0x3C5, 3
    OUTI  0x3CE, 4
    OUTI  0x3CF, 0
    OUTI  0x3CE, 5
    OUTI  0x3CF, 0x10
    OUTI  0x3CE, 6
    OUTI  0x3CF, 0x0E
    xorw  %ax, %ax
    movw  %ax, %ds
    ret

// ---- graphics ----------------------------------------------------------------------
// vbe_find: INT 10h 4F00 for the controller, then walk the mode list with
// 4F01. Pass 1 looks for a linear 1024x768x32 mode; pass 2 for any 32-bit
// mode of at least 800x600 with a linear framebuffer. The winner is set with
// 4F02 (bit 14 asks for the linear framebuffer) and its address, pitch and
// size are kept for the information block. With no VBE, or nothing that fits,
// the graphics fields stay zero and the machine keeps text mode.
vbe_find:
    movw  $0x4F00, %ax
    STRSEG 0x1800, %es
    xorw  %di, %di
    sti
    int   $0x10
    cli
    cld
    xorw  %di, %di
    STRSEG 0x1800, %ds
    cmpl  $0x41534556, 0(%di)       // "VESA"
    jne   vbe_none
    movw  0x0E, %ax                 // the mode list: segment
    movw  %ax, LISTSEG
    movw  0x10, %ax                 // and offset, inside the block itself
    movw  %ax, LISTOFF
    xorw  %ax, %ax
    movw  %ax, %ds
    movw  $1, PASS
    movw  $0xFFFF, BEST
vbe_pass:
    movw  LISTSEG, %ds
    movw  LISTOFF, %si
1:  movw  LSI, %si
    movw  (%si), %ax                // the mode number
    addw  $2, %si
    movw  %si, LSI
    cmpw  $0xFFFF, %ax
    je    2f
    movw  %ax, MODEN
    movw  MODEN, %cx
    STRSEG 0x1A00, %es
    xorw  %di, %di
    movw  $0x4F01, %ax
    sti
    int   $0x10
    cli
    cld
    xorw  %di, %di
    STRSEG 0x1A00, %ds
    movw  0(%di), %ax
    testw $1, %ax                    // supported
    jz    1b
    movl  0x28, %eax
    testl %eax, %eax                 // a linear framebuffer address
    jz    1b
    movzwl 0x12, %ebx                // width
    movzwl 0x14, %ecx                // height
    movzbl 0x19, %edx                // bits per pixel
    cmpb  $32, %dl
    jne   1b
    movzwl 0x10, %eax                // pitch
    movl  %ebx, %edx
    addl  %edx, %edx
    addl  %edx, %edx                 // width * 4
    cmpl  %edx, %eax
    jb    1b                         // pitch below one row of pixels
    cmpw  $1, PASS
    jne   3f
    cmpl  $1024, %ebx
    jne   1b
    cmpl  $768, %ecx
    jne   1b
    movw  MODEN, %ax
    movw  %ax, BEST
    jmp   vbe_set
3:  cmpl  $800, %ebx
    jb    1b
    cmpl  $600, %ecx
    jb    1b
    movw  MODEN, %ax
    movw  %ax, BEST
    jmp   vbe_set
2:  // end of the list: pass 1 runs again as pass 2, then give up
    cmpw  $1, PASS
    jne   vbe_none
    movw  $2, PASS
    jmp   vbe_pass
vbe_set:
    movw  BEST, %ax
    orw   $0x4000, %ax              // linear framebuffer
    sti
    int   $0x10
    cli
    cld
    cmpw  $0x004F, %ax
    jne   vbe_none
    // Read the chosen mode's fields into the scratch slots.
    movw  BEST, %cx
    STRSEG 0x1A00, %es
    xorw  %di, %di
    movw  $0x4F01, %ax
    sti
    int   $0x10
    cli
    cld
    xorw  %di, %di
    STRSEG 0x1A00, %ds
    movzwl 0x10, %eax
    movl   %eax, GPIT
    movzwl 0x12, %eax
    movl   %eax, GWX
    movzwl 0x14, %eax
    movl   %eax, GHY
    movzbl 0x19, %eax
    movl   %eax, GBPP
    movl   0x28, %eax
    movl   %eax, GFXA
    movw   BEST, %ax
    movw   %ax, VMOD
    xorw   %ax, %ax
    movw   %ax, %ds
    ret
vbe_none:
    movl  $0, GFXA
    movl  $0, GPIT
    movl  $0, GWX
    movl  $0, GHY
    movl  $0, GBPP
    movw  $0, VMOD
    xorw  %ax, %ax
    movw  %ax, %ds
    ret

// ---- the multiboot information block ------------------------------------------------
// info_build: fill the block at BASEU. The layout is the multiboot one the
// kernel already reads (flags, mem_lower, mem_upper, cmdline, mods, mmap,
// boot_loader_name, vbe fields), followed by fields of ours: the framebuffer
// address, pitch, width, height, bits per pixel and the glyph copy. QEMU's
// own -kernel boot passes the same standard part; the extra fields are zero
// there, and the kernel's sanity checks ignore them.
info_build:
    // The strings first: an empty command line and the loader's name.
    STRSEG 0, %es
    movb  $0, %es:0x80
    movw  $m_name, %si
    movw  $0x82, %di
    movw  $8, %cx
    rep movsb
    // Zero the block, then fill it. Values gathered with DS = 0 ride the
    // stack across the switch to the block's segment.
    xorw  %ax, %ax
    movw  %ax, %ds
    movl  GFXA, %eax
    testl %eax, %eax
    jz    1f
    movl  BASEU, %ecx
    addl  $0x3000, %ecx
    jmp   2f
1:  xorl  %ecx, %ecx
2:  pushl %ecx                      // glyph blob
    movl  GFXA, %eax
    pushl %eax                      // framebuffer address
    movl  GPIT, %eax
    pushl %eax
    movl  GWX, %eax
    pushl %eax
    movl  GHY, %eax
    pushl %eax
    movl  GBPP, %eax
    pushl %eax
    movzwl VMOD, %eax
    pushl %eax
    movl  MML, %eax
    pushl %eax
    movl  BASEU, %eax
    addl  $0x1000, %eax
    pushl %eax
    movl  BASEU, %eax
    addl  $0x80, %eax
    pushl %eax
    movl  BASEU, %eax
    addl  $0x82, %eax
    pushl %eax
    movl  TOTK, %eax
    subl  BELO, %eax
    pushl %eax
    movl  BELO, %eax
    pushl %eax
    STRSEG 0, %ds
    xorw  %di, %di
    movw  $32, %cx
3:  movw  $0, (%di)
    addw  $2, %di
    loop  3b
    popl  %eax
    movl  %eax, 4                   // mem_lower
    popl  %eax
    movl  %eax, 8                   // mem_upper
    popl  %eax
    movl  %eax, 64                  // boot_loader_name
    popl  %eax
    movl  %eax, 16                  // cmdline
    popl  %eax
    movl  %eax, 48                  // mmap_addr
    popl  %eax
    movl  %eax, 44                  // mmap_length
    popl  %eax
    movw  %ax, 80                   // vbe_mode
    popl  %eax
    movl  %eax, 108                 // bits per pixel
    popl  %eax
    movl  %eax, 104                 // height
    popl  %eax
    movl  %eax, 100                 // width
    popl  %eax
    movl  %eax, 96                  // pitch
    popl  %eax
    movl  %eax, 88                  // framebuffer address, low
    popl  %eax
    movl  %eax, 112                 // glyph blob
    movl  $0x241, 0                 // flags: memory, mmap, loader name
    movl  $0, 92                    // framebuffer address, high
    movl  $0x424C4F53, 116          // "BLOS": this block was filled by us, so
                                    // the kernel may trust the video fields;
                                    // GRUB and QEMU's -kernel fill them
                                    // differently and field 112 is not a font
                                    // in either of theirs
    ret

// ---- protected mode -------------------------------------------------------------------
// pm_jump: a flat 32-bit GDT, the protection enable, and a far jump into the
// kernel's 32-bit entry with the multiboot registers set. boot.S takes it from
// there exactly as QEMU's -kernel boot leaves it.
pm_jump:
    cli
    // DS still points at the information block; the GDT descriptor that
    // follows is addressed linearly, so DS has to be back at zero first.
    xorw  %ax, %ax
    movw  %ax, %ds
    movw  %ax, %es
    lgdt gdtp
    movl %cr0, %eax
    orl  $1, %eax
    movl %eax, %cr0
    ljmp $8, $pm32
.code32
pm32:
    movw $0x10, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movl BASEU, %ebx                // the information block
    movl $0x2BADB002, %eax          // the multiboot magic
    movl $0x100000, %ecx
    addl $KERNEL_ENTRY, %ecx        // where _start sits in the image
    jmp  *%ecx

.section .rodata
m_boot:
    .asciz "BloodOS loader\r\n"
m_no64:
    .asciz "BloodOS: this CPU is not 64-bit\r\n"
m_a20:
    .asciz "BloodOS: cannot enable A20\r\n"
m_mem:
    .asciz "BloodOS: too little memory (16 MiB needed)\r\n"
m_disk:
    .asciz "BloodOS: disk error reading the kernel\r\n"
m_sum:
    .asciz "BloodOS: kernel checksum failed\r\n"
m_again:
    .ascii "reading again (# of 3)\r\n"
    .byte 0
m_reset:
    .ascii "BloodOS: the disk answers wrong, starting over (# of 3)\r\n"
    .byte 0
m_dead:
    .ascii "BloodOS cannot read this disk.\r\n"
    .byte 0
kl_idtr:
    .word 0, 0, 0                  // limit 0, base 0: an int is a triple fault
probe_mem:
    .word 0x1000, 0x2000, 0x3000, 0x4000, 0x6000, 0x7000, 0x7C00, 0x2000
    .word 0x9000, 0x9800, 0x9C00, 0x9FC0, 0xFFFF
m_chs:
    .asciz "BloodOS: this BIOS reads the disk in CHS mode only, no LBA\r\n"
m_name:
    .ascii "BloodOS\0"
    .align 4
gdt:
    .quad 0
    .quad 0x00CF9A000000FFFF        // 32-bit code, base 0, limit 4 GiB
    .quad 0x00CF92000000FFFF        // data, base 0, limit 4 GiB
    .quad 0x000092000000FFFF        // data, base 0, limit 64 KiB: the
                                    // real-mode-like segment the copy hands
                                    // back to before leaving protected mode
gdtp:
    .word gdtp - gdt - 1
    .long gdt

.section .note.GNU-stack, "", @progbits
