#!/bin/sh
# Sandbox entrypoint: runs the surefire filter given as $1 fully offline. Dependencies come from the read-only
# /opt/m2 (tail repository); anything Maven writes goes to /workspace/.m2. The exit code is also written to a file
# because the runner reads results after the container has exited.
set -u
filter="${1:?usage: run-tests <surefire filter>}"
cd /workspace/src || exit 2
mkdir -p /workspace/.tmp
# jansi extracts a native library; /tmp is noexec in the sandbox.
export MAVEN_OPTS="-Djansi.tmpdir=/workspace/.tmp"
mvn -o -B -q \
  -Dmaven.repo.local=/workspace/.m2 \
  -Dmaven.repo.local.tail=/opt/m2 \
  -Dtest="$filter" \
  -Dsurefire.failIfNoSpecifiedTests=false \
  -DtrimStackTrace=true \
  test
code=$?
echo "$code" > /workspace/.exit
exit "$code"
