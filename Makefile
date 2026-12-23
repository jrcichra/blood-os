# make        build the kernel
# make run    boot it (QEMU window, or in this terminal through Docker)
# make test   unit tests, then boot it headless and drive the shell over serial
BLOOD ?= $(or $(shell command -v blood),$(HOME)/.blood/bin/blood)
B := build
QEMU_ARGS := -m 128 -kernel $(B)/bloodos.elf -no-reboot $(if $(wildcard /dev/kvm),-accel kvm -cpu host,-cpu max) -accel tcg
CFLAGS := -O2 -ffreestanding -fno-stack-protector -fno-pic -mno-red-zone -mno-avx -Wall -Wextra
FONTS := $(wildcard vendor/fonts/*)

all: $(B)/bloodos.elf

# Baseline x86-64: the boot code only turns on SSE, not AVX.
$(B)/libbloodos.a: package.blood $(wildcard kernel/*.blood)
	@mkdir -p $(B)
	BLOOD_CPU=generic $(BLOOD) build bloodos --emit staticlib -o $@

$(B)/bloodos64.elf: $(B)/libbloodos.a boot/boot.S boot/shim.c boot/linker.ld $(FONTS)
	clang -c boot/boot.S -o $(B)/boot.o
	clang -c $(CFLAGS) boot/shim.c -o $(B)/shim.o
	ld -n -static --gc-sections -T boot/linker.ld -o $@ $(B)/boot.o $(B)/shim.o $(B)/libbloodos.a

# QEMU's -kernel loader wants a 32-bit ELF container; the code inside is 64-bit.
$(B)/bloodos.elf: $(B)/bloodos64.elf
	objcopy -O elf32-i386 --strip-debug $< $@

# A 16 MiB raw disk for `make run`: created when missing, kept (with its files) otherwise.
$(B)/disk.img:
	@mkdir -p $(B)
	truncate -s 16M $@

# Without a local QEMU, use one from a small container (text mode, in the terminal).
ifneq ($(shell command -v qemu-system-x86_64),)
run: all $(B)/disk.img
	qemu-system-x86_64 $(QEMU_ARGS) -drive file=$(B)/disk.img,format=raw,if=ide,index=0,media=disk
else
run: all $(B)/disk.img qemu-image
	docker run --rm -it $(if $(wildcard /dev/kvm),--device /dev/kvm) -v $(CURDIR)/$(B):/$(B) -w / bloodos-qemu \
	  qemu-system-x86_64 $(QEMU_ARGS) -drive file=/$(B)/disk.img,format=raw,if=ide,index=0,media=disk -display curses
endif

qemu-image:
	@docker image inspect bloodos-qemu >/dev/null 2>&1 || \
	  printf 'FROM alpine:3\nRUN apk add --no-cache qemu-system-x86_64 qemu-ui-curses\n' | docker build -t bloodos-qemu -

test: all
	BLOOD_CPU=generic $(BLOOD) test
	sh test/pngcheck.sh
	sh test/boot.sh session
	sh test/boot.sh net
	sh test/boot.sh crash 6
	sh test/boot.sh quick
	sh test/getnet.sh
	sh test/persist.sh

clean:
	rm -rf $(B)

.PHONY: all run test clean qemu-image
