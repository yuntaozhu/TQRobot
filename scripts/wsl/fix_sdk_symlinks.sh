#!/bin/bash
set -eu
libdir=/mnt/d/bumi/bumi/third_party/noetix_sdk_bumi/dds/x86_64/lib
cd "$libdir"
for base in libcycloneddsidl libcycloneddsidlc libcycloneddsidlcxx libddsc libddscxx; do
  real="${base}.so.11.0.0"
  rm -f "${base}.so" "${base}.so.11"
  ln -sfn "$real" "${base}.so.11"
  ln -sfn "$real" "${base}.so"
done
ls -l libddsc.so libddsc.so.11 libddscxx.so libddscxx.so.11
file libddsc.so.11.0.0
