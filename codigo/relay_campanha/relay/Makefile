
ifeq ($(shell uname -s),Darwin)
RADIOCONDA ?= $(HOME)/radioconda
else
RADIOCONDA ?= /usr
endif
CFLAGS     ?= -O2 -Wall -Wextra -Wno-unused-parameter
CROSS      ?=
PLUTO_LIBS ?= ./pluto-libs

.PHONY: selftest arm clean

pluto_relay: pluto_relay.c
	$(CC) $(CFLAGS) -I$(RADIOCONDA)/include -o $@ $< -L$(RADIOCONDA)/lib -Wl,-rpath,$(RADIOCONDA)/lib -liio -lm -lpthread

pluto_relay_selftest: pluto_relay.c
	$(CC) $(CFLAGS) -DNO_IIO -o $@ $< -lm -lpthread

selftest: pluto_relay_selftest
	./pluto_relay_selftest --selftest

arm: pluto_relay.c
ifneq ($(wildcard $(PLUTO_LIBS)/sysroot/usr/lib/arm-linux-gnueabihf/libc_nonshared.a),)
	CROSS=$(CROSS) PLUTO_LIBS=$(PLUTO_LIBS) bash build_arm_firmware.sh
else
	$(CROSS)gcc $(CFLAGS) -mfpu=neon -mfloat-abi=hard -I$(RADIOCONDA)/include -o pluto_relay_arm $< -L$(PLUTO_LIBS) -Wl,-rpath-link,$(PLUTO_LIBS) -Wl,-l:libiio.so.0 -lm -lpthread
endif

clean:
	rm -f pluto_relay pluto_relay_selftest pluto_relay_arm
