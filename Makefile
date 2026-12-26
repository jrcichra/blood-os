# make        build the kernel
# make run    boot it (QEMU window, or in this terminal through Docker)
# make test   unit tests, then boot it headless and drive the shell over serial
BLOOD ?= $(or $(shell command -v blood),$(HOME)/.blood/bin/blood)
B := build
QEMU_ARGS := -m 128 -kernel $(B)/bloodos.elf -no-reboot $(if $(wildcard /dev/kvm),-accel kvm -cpu host,-cpu max) -accel tcg
CFLAGS := -O2 -ffreestanding -fno-stack-protector -fno-pic -mno-red-zone -mno-avx -Wall -Wextra
FONTS := $(wildcard vendor/fonts/*)
BROTLI_DATA := $(wildcard vendor/brotli/*)
WEB_DATA := $(wildcard kernel/web/*.js)

# iso and usb are recipes, not file rules: they name no file, so they always run
# and rebuild bloodos.iso and bloodos-usb.img from the kernel just built. Listing
# the image files here (as before) left them stale: no rule rebuilt them.
all: $(B)/bloodos.elf $(foreach p,$(USER_PROGS),$(B)/user-$(p).elf64) iso usb

# Baseline x86-64: the boot code only turns on SSE, not AVX.
$(B)/libbloodos.a: package.blood $(wildcard kernel/*.blood)
	@mkdir -p $(B)
	BLOOD_CPU=generic $(BLOOD) build bloodos --emit staticlib -o $@

$(B)/bloodos64.elf: $(B)/libbloodos.a $(B)/userprogs.o boot/boot.S boot/shim.c boot/linker.ld $(FONTS) $(BROTLI_DATA) $(WEB_DATA)
	clang -c boot/boot.S -o $(B)/boot.o
	clang -c $(CFLAGS) boot/shim.c -o $(B)/shim.o
	ld -n -static --gc-sections -T boot/linker.ld -o $@ $(B)/boot.o $(B)/shim.o $(B)/userprogs.o $(B)/libbloodos.a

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

# The lanes run side by side and at most four QEMU machines stand at once:
# the boot drive, the web drive, the net and iso drive, and the picture and
# store drive. The unit tests stand a lane of their own, the four tests over
# ten seconds tagged `slow` and run after the rest. What measures time -- the
# speed run and the gif page -- stands last, alone, so no lane's machine
# stands in its way.
test: all
	sh test/gifanim.sh
	@fail=0; \
	( sh test/boot.sh session && sh test/boot.sh net && sh test/boot.sh crash 6 && sh test/boot.sh quick && sh test/boot.sh windemo 30 && sh test/guard.sh ) & p1=$$!; \
	( sh test/web.sh && sh test/webload.sh && sh test/proc.sh ) & p2=$$!; \
	( sh test/getnet.sh && sh test/brotnet.sh && sh test/bootiso.sh && BLOOD=$(BLOOD) sh test/webpcheck.sh && sh test/webprelude.sh ) & p3=$$!; \
	( BLOOD=$(BLOOD) sh test/brotlicheck.sh && sh test/pngcheck.sh && sh test/monkey.sh short && sh test/persist.sh ) & p4=$$!; \
	( BLOOD_CPU=generic $(BLOOD) test --skip-tag speed --skip-tag slow && BLOOD_CPU=generic $(BLOOD) test --tag slow && BLOOD_CPU=generic $(BLOOD) test --timeout 2 -k "one megabyte of comment lines" ) & p5=$$!; \
	( sh test/progwin.sh && sh test/termwin.sh && sh test/wmwin.sh && sh test/conline.sh && sh test/alloc.sh && sh test/apps.sh ) & p6=$$!; \
	wait $$p1 || { echo "test: lane 1 (boot) failed"; fail=1; }; \
	wait $$p2 || { echo "test: lane 2 (web) failed"; fail=1; }; \
	wait $$p3 || { echo "test: lane 3 (net and iso) failed"; fail=1; }; \
	wait $$p4 || { echo "test: lane 4 (pictures and stores) failed"; fail=1; }; \
	wait $$p5 || { echo "test: lane 5 (units) failed"; fail=1; }; \
	wait $$p6 || { echo "test: lane 6 (windows) failed"; fail=1; }; \
	sh test/speed.sh && sh test/gifpage.sh && sh test/sound.sh; \
	test $$fail = 0

# ---- the programs of their own --------------------------------------------------
# Each is a Blood package with its own start, libc and layout, linked at the
# program's base; the built ELFs are packed into the kernel as the /bin table.
USER_PROGS := hello spin crash eat badcall compute exitc perf napper windemo calc soak mines cat upper wc cp ls get lines rundoor badrun sysmon badsysmon pipebad bigout term maptest doors settings paint pictures editor files runask stuck patfill patfind badall filldisk browser nap about postbig lazyheap edges hostile sumcheck gulp valuefuzz refuse deskfuzz

# The downloadable image carries the eleven apps and the console's tools:
# the test programs (hostile, gulp, badall, patfill and the rest) stand in the kernel
# image the tests boot with -kernel, and join the ISO and the stick only with
# WITH_TESTS=1.
APP_PROGS := term files editor browser about mines calc pictures paint settings sysmon hello cat upper wc cp ls get lines
TEST_PROGS := $(filter-out $(APP_PROGS),$(USER_PROGS))

# The image iso and usb carry: the slim one by default, the whole one with
# WITH_TESTS=1, so the test programs leave the download and stay for the tests.
ifeq ($(WITH_TESTS),1)
IMGSFX :=
else
IMGSFX := -slim
endif
IMGBIN := $(B)/bloodos$(IMGSFX).bin
IMGELF := $(B)/bloodos64$(IMGSFX).elf
IMGLISO := $(B)/loader-iso$(IMGSFX).bin
IMGLUSB := $(B)/loader-usb$(IMGSFX).bin
IMG1ET := $(B)/stage1-et$(IMGSFX).bin
IMG1MBR := $(B)/stage1-mbr$(IMGSFX).bin

# The browser program's prelude stands generated into build/, never in the
# tree: the patch carries the maker, not the two thousand lines it writes. Its
# object joins the browser's ELF through PROG_EXTRA_browser, and its fonts
# come from the kernel's bundled copy over SYS_FONT_MAP, so no blob of fonts
# stands anywhere.
$(B)/preludeblob.c: kernel/web/prelude.js tools/mkpreludeblob.py
	python3 tools/mkpreludeblob.py > $@

$(B)/preludeblob.o: $(B)/preludeblob.c
	clang -c $(CFLAGS) -mcmodel=large $< -o $@

$(B)/pixelfontblob.c: vendor/hostfont-8x16.bin tools/mkpixelblob.py
	python3 tools/mkpixelblob.py > $@

$(B)/pixelfontblob.o: $(B)/pixelfontblob.c
	clang -c $(CFLAGS) -mcmodel=large $< -o $@

PROG_EXTRA_browser := $(B)/preludeblob.o $(B)/pixelfontblob.o
# every source of every program is a prerequisite of its ELF: make does not
# carry staleness from the .a's own prerequisites up through it
$(foreach p,$(USER_PROGS),$(eval $(B)/user-$(p).elf64: $(wildcard user/$(p)/*.blood) $(wildcard user/$(p)/*.S) $(wildcard user/$(p)/package.blood)))
$(B)/user-browser.a: user/browser/machine.c
$(B)/user-browser.elf64: $(B)/preludeblob.o $(B)/pixelfontblob.o user/browser/machine.c

# The package a directory holds: the manifest names it, the directory is the
# name `run` uses, and the two need not match (user/calc is usercalc).
pkg_of = $(shell grep -m1 'name:' user/$1/package.blood | cut -d'"' -f2)

$(B)/user-%.a: user/%/package.blood $(wildcard user/*/*.blood) $(wildcard kernel/*.blood)
	@mkdir -p $(B)
	cd user/$* && BLOOD_CPU=generic $(BLOOD) build $(call pkg_of,$*) --emit staticlib -o ../../$(B)/user-$*.a

# the package file is a prerequisite here too: make does not carry staleness
# from the .a's own prerequisites up through it, and a program edited after
# its link would otherwise stay stale in the image
$(B)/user-%.elf64: $(B)/user-%.a user/start.S user/shim.c user/alloc.c user/linker.ld user/%/package.blood
	clang -c user/start.S -o $(B)/user-$*-start.o
	clang -c $(CFLAGS) -mcmodel=large user/shim.c -o $(B)/user-$*-shim.o
	clang -c $(CFLAGS) -mcmodel=large user/alloc.c -o $(B)/user-$*-alloc.o
	extra=""; for f in user/$*/*.S; do if test -f "$$f"; then clang -c "$$f" -o $(B)/user-$*-asm.o; extra="$(B)/user-$*-asm.o"; fi; done; ld -n -static -T user/linker.ld -o $@ $(B)/user-$*-start.o $(B)/user-$*-shim.o $(B)/user-$*-alloc.o $$extra $(B)/user-$*.a $(PROG_EXTRA_$*)

$(B)/userprogs.c: $(foreach p,$(USER_PROGS),$(B)/user-$(p).elf64) tools/mkuserprog.py
	python3 tools/mkuserprog.py $(shell echo $(USER_PROGS) | tr ' ' ,) $(B)/userprogs.c

$(B)/userprogs.o: $(B)/userprogs.c
	clang -c $(CFLAGS) $(B)/userprogs.c -o $@

# The slim table: the apps and the tools alone, for the download. Same maker, fewer names.
$(B)/userprogs-slim.c: $(foreach p,$(APP_PROGS),$(B)/user-$(p).elf64) tools/mkuserprog.py
	python3 tools/mkuserprog.py $(shell echo $(APP_PROGS) | tr ' ' ,) $(B)/userprogs-slim.c

$(B)/userprogs-slim.o: $(B)/userprogs-slim.c
	clang -c $(CFLAGS) $(B)/userprogs-slim.c -o $@

$(B)/bloodos64-slim.elf: $(B)/libbloodos.a $(B)/userprogs-slim.o boot/boot.S boot/shim.c boot/linker.ld $(FONTS) $(BROTLI_DATA) $(WEB_DATA)
	clang -c boot/boot.S -o $(B)/boot.o
	clang -c $(CFLAGS) boot/shim.c -o $(B)/shim.o
	ld -n -static --gc-sections -T boot/linker.ld -o $@ $(B)/boot.o $(B)/shim.o $(B)/userprogs-slim.o $(B)/libbloodos.a

$(B)/bloodos-slim.bin: $(B)/bloodos64-slim.elf
	objcopy -O binary $< $@
	python3 -c "import os,sys; p=sys.argv[1]; n=os.path.getsize(p); m=(n+2047)//2048*2048; open(p,'ab').write(b'\x00'*(m-n))" $@

$(B)/loader-iso-slim.bin: $(B)/bloodos-slim.bin $(B)/bloodos64-slim.elf boot/loader.S tools/mkdefs.py
	@mkdir -p $(B)/isod-slim
	python3 tools/mkdefs.py $(B)/bloodos64-slim.elf $(B)/bloodos-slim.bin 0 $(B)/isod-slim/loader_defs.inc 0
	clang -c -I$(B)/isod-slim boot/loader.S -o $(B)/loader-iso-slim.o
	ld -n --oformat binary -Ttext=0x8000 -e _loader $(B)/loader-iso-slim.o -o $@

$(B)/loader-usb-slim.bin: $(B)/bloodos-slim.bin $(B)/bloodos64-slim.elf boot/loader.S tools/mkdefs.py
	@mkdir -p $(B)/usbd-slim
	python3 tools/mkdefs.py $(B)/bloodos64-slim.elf $(B)/bloodos-slim.bin $(KERNEL_LBA_USB) $(B)/usbd-slim/loader_defs.inc 0
	clang -c -I$(B)/usbd-slim boot/loader.S -o $(B)/loader-usb-slim.o
	ld -n --oformat binary -Ttext=0x8000 -e _loader $(B)/loader-usb-slim.o -o $@

$(B)/stage1-et-slim.bin: $(B)/loader-iso-slim.bin boot/stage1.S
	LS=$$(python3 -c "import os;print((os.path.getsize('$(B)/loader-iso-slim.bin')+511)//512)"); \
	python3 tools/mkdefs.py $(B)/bloodos64-slim.elf $(B)/bloodos-slim.bin 0 $(B)/isod-slim/loader_defs.inc $$LS; \
	clang -c -I$(B)/isod-slim -DSTAGE1_ELTORITO boot/stage1.S -o $(B)/stage1-et-slim.o; \
	ld -n --oformat binary -Ttext=0x7C00 -e _stage1 $(B)/stage1-et-slim.o -o $@; \
	truncate -s 1024 $@

$(B)/stage1-mbr-slim.bin: $(B)/loader-usb-slim.bin boot/stage1.S
	LS=$$(python3 -c "import os;print((os.path.getsize('$(B)/loader-usb-slim.bin')+511)//512)"); \
	python3 tools/mkdefs.py $(B)/bloodos64-slim.elf $(B)/bloodos-slim.bin 0 $(B)/isod-slim/loader_defs.inc $$LS; \
	clang -c -I$(B)/isod-slim boot/stage1.S -o $(B)/stage1-mbr-slim.o; \
	ld -n --oformat binary -Ttext=0x7C00 -e _stage1 $(B)/stage1-mbr-slim.o -o $@

# ---- boot images: our own loader on a CD or a USB stick -------------------------
# Everything here is ours: no GRUB. The loader's geometry (where the kernel
# sits, how many sectors it is, its checksum, where _start is) is generated
# from the built kernel by tools/mkdefs.py. The ISO takes two passes: the
# kernel's LBA inside the ISO is only known once the ISO exists, so the loader
# is rebuilt with it and the ISO is built again; the LBA must not move.
KERNEL_LBA_USB := 63

.PHONY: iso usb

$(B)/bloodos.bin: $(B)/bloodos64.elf
	objcopy -O binary $< $@
	# The loader reads the kernel in 2048-byte chunks, so the image is padded
	# to a whole number of them: the last chunk is then full and the checksum
	# covers exactly the bytes that were read.
	python3 -c "import os,sys; p=sys.argv[1]; n=os.path.getsize(p); m=(n+2047)//2048*2048; open(p,'ab').write(b'\x00'*(m-n))" $@

$(B)/loader-iso.bin: $(B)/bloodos.bin $(B)/bloodos64.elf boot/loader.S tools/mkdefs.py
	@mkdir -p $(B)/isod
	python3 tools/mkdefs.py $(B)/bloodos64.elf $(B)/bloodos.bin 0 $(B)/isod/loader_defs.inc 0
	clang -c -I$(B)/isod boot/loader.S -o $(B)/loader-iso.o
	ld -n --oformat binary -Ttext=0x8000 -e _loader $(B)/loader-iso.o -o $@

$(B)/loader-usb.bin: $(B)/bloodos.bin $(B)/bloodos64.elf boot/loader.S tools/mkdefs.py
	@mkdir -p $(B)/usbd
	python3 tools/mkdefs.py $(B)/bloodos64.elf $(B)/bloodos.bin $(KERNEL_LBA_USB) $(B)/usbd/loader_defs.inc 0
	clang -c -I$(B)/usbd boot/loader.S -o $(B)/loader-usb.o
	ld -n --oformat binary -Ttext=0x8000 -e _loader $(B)/loader-usb.o -o $@

# Stage 1 needs the loader's size in sectors; the two loaders are the same
# code, so one number serves both.
$(B)/stage1-et.bin: $(B)/loader-iso.bin boot/stage1.S
	LS=$$(python3 -c "import os;print((os.path.getsize('$(B)/loader-iso.bin')+511)//512)"); \
	python3 tools/mkdefs.py $(B)/bloodos64.elf $(B)/bloodos.bin 0 $(B)/isod/loader_defs.inc $$LS; \
	clang -c -I$(B)/isod -DSTAGE1_ELTORITO boot/stage1.S -o $(B)/stage1-et.o; \
	ld -n --oformat binary -Ttext=0x7C00 -e _stage1 $(B)/stage1-et.o -o $@; \
	truncate -s 1024 $@    # two sectors: the loader must land at 0x8000

$(B)/stage1-mbr.bin: $(B)/loader-usb.bin boot/stage1.S
	LS=$$(python3 -c "import os;print((os.path.getsize('$(B)/loader-usb.bin')+511)//512)"); \
	python3 tools/mkdefs.py $(B)/bloodos64.elf $(B)/bloodos.bin 0 $(B)/isod/loader_defs.inc $$LS; \
	clang -c -I$(B)/isod boot/stage1.S -o $(B)/stage1-mbr.o; \
	ld -n --oformat binary -Ttext=0x7C00 -e _stage1 $(B)/stage1-mbr.o -o $@

iso: $(IMGELF) $(IMGLISO) $(IMG1ET) $(IMGBIN)
	set -e; \
	[ $$(stat -c %s $(IMG1ET) 2>/dev/null) = 1024 ] || $(MAKE) $(IMG1ET); \
	mkdir -p $(B)/isoroot/boot; \
	cp -f $(IMGBIN) $(B)/isoroot/bloodos.bin; \
	cat $(IMG1ET) $(IMGLISO) > $(B)/isoroot/boot/bootimg.bin; \
	truncate -s $$(( ($$(stat -c %s $(B)/isoroot/boot/bootimg.bin) + 511) / 512 * 512 )) $(B)/isoroot/boot/bootimg.bin; \
	python3 -c "open('$(B)/isoroot/boot/pad.bin','wb').write(b'BLOODOS-CAT-PAD'.ljust(2048, b'\x00'))"; \
	python3 tools/mkiso.py $(B)/isoroot $(B)/bloodos.iso $(IMG1ET) $(IMGLISO); \
	L1=$$(python3 tools/findklba.py $(B)/bloodos.iso $(IMGBIN)); \
	LSL=$$(python3 -c "import os;print((os.path.getsize('$(IMGLISO)')+511)//512)"); \
	python3 tools/mkdefs.py $(IMGELF) $(IMGBIN) $$((L1/4)) $(B)/isod$(IMGSFX)/loader_defs.inc $$LSL; \
	clang -c -I$(B)/isod$(IMGSFX) boot/loader.S -o $(B)/loader-iso$(IMGSFX).o; \
	ld -n --oformat binary -Ttext=0x8000 -e _loader $(B)/loader-iso$(IMGSFX).o -o $(IMGLISO); \
	cat $(IMG1ET) $(IMGLISO) > $(B)/isoroot/boot/bootimg.bin; \
	truncate -s $$(( ($$(stat -c %s $(B)/isoroot/boot/bootimg.bin) + 511) / 512 * 512 )) $(B)/isoroot/boot/bootimg.bin; \
	python3 tools/mkiso.py $(B)/isoroot $(B)/bloodos.iso $(IMG1ET) $(IMGLISO); \
	L2=$$(python3 tools/findklba.py $(B)/bloodos.iso $(IMGBIN)); \
	[ "$$L1" = "$$L2" ] || { echo "iso: kernel LBA moved: $$L1 -> $$L2"; exit 1; }

usb: $(IMGLUSB) $(IMG1MBR) $(B)/disk.img
	python3 tools/mkusb.py $(IMG1MBR) $(IMGLUSB) $(IMGBIN) $(B)/disk.img $(B)/bloodos-usb.img

clean:
	rm -rf build

.PHONY: all run test clean qemu-image iso usb
