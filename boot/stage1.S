// Stage 1 of the BloodOS boot loader: 16-bit BIOS code, the one sector a PC
// loads first. Two builds come out of this one source (see the Makefile):
//
//   El Torito ("no emulation", from a CD): the BIOS has already loaded the
//   whole boot image at 0x7C00, so the stage-2 loader sits at 0x8000 right
//   behind this sector: jump there.
//
//   MBR (from a disk or a USB stick): read the stage-2 loader, LOADER_SECTORS
//   sectors from LBA 1, into 0x8000:0000 with the INT 13h disk extensions,
//   then jump there. A BIOS without the extensions cannot boot a BloodOS disk
//   anyway, so that is a plain error.
//
// Errors are printed with the INT 10h teletype and the machine halts. There is
// no waiting here beyond the BIOS calls themselves, and nothing is trusted:
// the drive number comes from the BIOS in DL and is only passed on.
#include "loader_defs.inc"            // LOADER_SECTORS

.code16
.section .text
.global _stage1
_stage1:
    cli
    // Normalise the code segment: some BIOSes start the boot sector at
    // 07C0:0000, some at 0000:7C00. A far jump to this same instruction
    // with CS = 0 makes every later absolute offset true whatever the entry
    // was, and the loader behind it is entered the same way.
    ljmp  $0, $s1_ent
s1_ent:
    xorw  %ax, %ax
    movw  %ax, %ds
    movw  %ax, %es
    movw  %ax, %ss
    movw  $0x7A00, %sp                // a stack below this sector
    movb  %dl, 0x7B10                 // remember the boot drive

#ifdef STAGE1_ELTORITO
    // The image was loaded whole: the loader is at 0x8000 already.
    jmp   second
#else
    // A disk address packet at 0x7B00, in the layout GRUB and SeaBIOS use:
    // size, reserved, sector count, buffer offset, buffer segment, LBA (quad).
    // It reads LOADER_SECTORS sectors from LBA 1 into 0x8000:0000. The packet
    // is built here, not stored in the image, so the code stays well inside
    // the 440 bytes an MBR allows.
    movb  $16, 0x7B00                 // packet size
    movb  $0, 0x7B01                  // reserved
    movw  $LOADER_SECTORS, 0x7B02     // sectors to read
    movw  $0, 0x7B04                  // buffer offset
    movw  $0x0800, 0x7B06             // buffer segment: 0x0800 * 16 = 0x8000
    movl  $1, 0x7B08                  // first sector: LBA 1
    movl  $0, 0x7B0C                  // the LBA is a quad: clear its top half too

    // A USB stick or a disk offered with 63 sectors and CHS only cannot be
    // read in LBA mode at all: say so plainly instead of failing obscurely.
    sti
    movb  $0x41, %ah
    movb  0x7B10, %dl
    int   $0x13
    cli
    cld
    jnc   s1_ext
    jmp   chs
s1_ext:
    cmpw  $0xAA55, %bx
    jne   chs

    // Read, retrying a couple of times: a tired drive may need one more try.
    movb  $3, 0x7B11
retry:
    sti
    movb  $0x42, %ah
    movb  0x7B10, %dl
    movw  $0x7B00, %si
    int   $0x13
    cli
    cld
    jnc   second
    decb  0x7B11
    jnz   retry
fail:
    movw  $msg, %si
    call  puts
    jmp   halt
chs:
    movw  $msg_chs, %si
    call  puts
halt:
    cli
1:  hlt
    jmp   1b
#endif

second:
    xorw  %ax, %ax
    pushw %ax                          // CS = 0
    movw  $0x8000, %ax
    pushw %ax                          // and the loader at 0x8000
    lret                              // far jump into it

// puts: SI points at a NUL-terminated string; each byte goes out as a teletype
// character and on the serial line. Bounded by the NUL, so it always ends.
puts:
    cld
1:  lodsb
    testb %al, %al
    jz    2f
    pushw %ax
    movb  $0x0E, %ah
    movb  $0, %bl
    int   $0x10
    popw  %ax
    call  ser_put
    jmp   1b
2:  ret

// ser_put: AL to COM1, waiting at most 100000 polls for the transmitter.
ser_put:
    pushw %ax
    pushw %cx
    movw  $100000, %cx
1:  movw  $0x3FD, %dx
    inb   %dx, %al
    testb $0x20, %al
    jnz   2f
    loop  1b
2:  movw  $0x3F8, %dx
    popw  %cx
    popw  %ax
    outb  %al, %dx
    ret

.section .rodata
msg:
    .asciz "BloodOS: cannot read the boot loader\r\n"
msg_chs:
    .asciz "BloodOS: this BIOS reads the disk in CHS mode only, no LBA\r\n"