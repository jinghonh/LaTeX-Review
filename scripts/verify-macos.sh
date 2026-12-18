#!/bin/sh
set -eu
if [ "$(uname -s)" != "Darwin" ]; then
  echo '仅在 macOS 上运行此验证入口' >&2
  exit 1
fi
"$(dirname "$0")/verify-tests.sh" full
