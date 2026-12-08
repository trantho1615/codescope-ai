#!/usr/bin/env bash
# Dependency-free HTTP probe (no curl in slim images): healthcheck-http <port> <path>
set -euo pipefail
exec 3<>"/dev/tcp/127.0.0.1/$1"
printf 'GET %s HTTP/1.0\r\nHost: localhost\r\n\r\n' "$2" >&3
head -n1 <&3 | grep -q ' 200 '
