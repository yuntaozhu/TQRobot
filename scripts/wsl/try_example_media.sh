#!/bin/bash
set -eu
SDK=/mnt/d/bumi/bumi/third_party/noetix_sdk_bumi
cd "$SDK"
export LD_LIBRARY_PATH="$SDK/lib/x86_64:$SDK/dds/x86_64/lib:${LD_LIBRARY_PATH:-}"
# example_media sets CYCLONEDDS_URI from cwd/config/dds.xml
ip -4 -br addr
ffmpeg -y -i /mnt/d/bumi/bumi/test_response.mp3 -ac 2 -ar 16000 -sample_fmt s16 /tmp/bumi-test.wav 2>/tmp/bumi-ffmpeg.log
ls -l /tmp/bumi-test.wav
timeout 40 "$SDK/build/example_media" external_audio_playback /tmp/bumi-test.wav 2>&1 | tee /tmp/bumi-example-media.log || true
echo EXIT:$?
tail -n 60 /tmp/bumi-example-media.log
