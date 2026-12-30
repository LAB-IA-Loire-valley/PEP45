#!/bin/sh
set -eu
socat TCP-LISTEN:11441,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/sockets/surya &
socat TCP-LISTEN:11436,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/sockets/qwen &
exec /runtime/bin/python3.12 -S /runner.py "$1"
