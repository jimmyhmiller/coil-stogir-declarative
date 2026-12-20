#!/bin/sh
# Fetch and verify inputs outside the checkout. Safe to reuse the archive
# cache, but apply the patch only to a clean extraction.
set -eu
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
mkdir -p "${1:?Supply a scratch directory}"
cd "$1"
mkdir -p archives logs roc-dev roc-large/packages

unpack() {
    archive="archives/$1"
    digest=$2
    url=$3
    target=$4
    strip=$5
    if [ ! -f "$archive" ]; then
        curl -fLSs --retry 3 "$url" -o "$archive.tmp"
        mv "$archive.tmp" "$archive"
    fi
    printf '%s  %s\n' "$digest" "$archive" | shasum -a 256 -c -
    mkdir "$target"
    tar -xf "$archive" --strip-components="$strip" -C "$target"
}

unpack roc.tar.gz ad989c4329682e4b7b4c6ed5adfd438fc763be8a4b2d6f659d88f0e1a5744250 \
    https://codeload.github.com/roc-lang/roc/tar.gz/refs/tags/0.1.0 roc-source 1
unpack zig.tar.xz 75f1bc7a1e9852f17ec9a0c1895f767c4ec56d46bc8a834920eece1d0359dd8d \
    https://ziglang.org/download/0.17.1/zig-aarch64-macos-0.17.1.tar.xz zig 1
unpack example.tar.gz e41355b994172996bfa10ec367f35bd523c32f04ab890bb86b5f2450a02af07a \
    https://codeload.github.com/roc-lang/basic-cli/tar.gz/refs/tags/0.28.0 roc-large/packages/cli-repo 1
unpack platform.tar.zst 56fe75a1fa52bc45427231ccf098ee877483db6b31c77101482f6d67797d55aa \
    https://github.com/roc-lang/basic-cli/releases/download/0.29.0/9WyaGWRAjfxQYBS6Q1BkXR3F1mauDvLUzQDaQmLVAWWC.tar.zst roc-large/packages/cli29 0
unpack http.tar.zst e9efaa950e72f6f76cdf6eaf00424572fa69b04ba612732357ac0453678f02b4 \
    https://github.com/roc-lang/http/releases/download/1.0.0/6ZUwqYhCS8PU9Mo6MF7oV82ET2o7KYb57CLKDq4cq4sS.tar.zst roc-large/packages/http 0

cd roc-source
patch -p1 < "$here/roc.patch"
cp "$here/dispatch.zig" src/backend/dev/
