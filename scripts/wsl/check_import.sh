#!/bin/bash
set -eu
export LD_LIBRARY_PATH=/mnt/d/bumi/bumi/third_party/noetix_sdk_bumi/dds/x86_64/lib:/mnt/d/bumi/bumi/third_party/noetix_sdk_bumi/lib/x86_64
export PYTHONPATH=/mnt/d/bumi/bumi/third_party/noetix_sdk_bumi/build
python3 -c 'import mediacontrol_py; print("IMPORT_OK", mediacontrol_py.__file__)'
