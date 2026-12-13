#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
trt="${TRTEXEC:-$(command -v trtexec || echo /usr/src/tensorrt/bin/trtexec)}"
[[ -x "$trt" ]] || { echo 'Set TRTEXEC to the trtexec executable' >&2; exit 1; }
out=$(mktemp -d ./bench-XXXXXX)
echo "$out"
measure(){
  local mode=$1
  shift
  "$trt" --onnx=SmartSort_Can/sort.onnx --saveEngine="$out/$mode.engine" --warmUp=1000 --duration=10 --noTF32 "$@" 2>&1 | tee "$out/$mode.log"
}
measure fp32
measure fp16 --fp16
if [[ -n "${1:-}" ]]; then
  [[ -s "$1" ]] || { echo 'Missing calibration cache' >&2; exit 1; }
  measure int8 --int8 --calib="$1"
fi
