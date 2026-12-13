#!/bin/sh
set -eu

repo="https://trassert.github.io/LumintoML"

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this script as root, for example:" >&2
    echo "  curl -fsSL $repo/install.sh | sudo sh" >&2
    exit 1
fi

install -d -m 755 /etc/apt/keyrings
curl -fsSL "$repo/lumintoml.gpg" -o /etc/apt/keyrings/lumintoml.gpg
chmod 644 /etc/apt/keyrings/lumintoml.gpg
echo "deb [signed-by=/etc/apt/keyrings/lumintoml.gpg] $repo/ stable main" \
    > /etc/apt/sources.list.d/lumintoml.list
apt-get update
apt-get install -y lumintoml
