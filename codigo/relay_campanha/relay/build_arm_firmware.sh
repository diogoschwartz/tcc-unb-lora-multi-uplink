#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
compiler="${CROSS:-arm-linux-gnueabihf-}gcc"
runtime="${PLUTO_LIBS:-./pluto-libs}/sysroot"
headers="${PLUTO_LIBS:-./pluto-libs}/include"
crt_dir="$runtime/usr/lib/arm-linux-gnueabihf"
gcc_headers="$("$compiler" -print-file-name=include)"
gcc_target_headers="$("$compiler" -print-file-name=libc.so | xargs dirname)/../include"
object_file="$(mktemp /tmp/pluto-relay-arm.XXXXXX.o)"
trap 'rm -f "$object_file"' EXIT
test -f "$crt_dir/libc_nonshared.a"
test -f "$headers/iio.h"
"$compiler" -std=gnu11 -O2 -Wall -Wextra -Wno-unused-parameter \
    -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -nostdinc \
    -isystem "$gcc_headers" -isystem "$runtime/usr/include/arm-linux-gnueabihf" \
    -isystem "$runtime/usr/include" -isystem "$gcc_target_headers" \
    -I"$headers" -c pluto_relay.c -o "$object_file"
"$compiler" -nostdlib -o pluto_relay_arm \
    "$crt_dir/Scrt1.o" "$crt_dir/crti.o" \
    "$("$compiler" -print-file-name=crtbeginS.o)" "$object_file" \
    -L"$runtime/usr/lib" -L"$runtime/lib" \
    -Wl,-rpath-link,"$runtime/usr/lib:$runtime/lib" \
    -Wl,-l:libiio.so.0 -Wl,-l:libm.so.6 -Wl,-l:libpthread.so.0 \
    -Wl,-l:libc.so.6 "$crt_dir/libc_nonshared.a" \
    -Wl,-l:ld-linux-armhf.so.3 -lgcc \
    "$("$compiler" -print-file-name=crtendS.o)" "$crt_dir/crtn.o"
