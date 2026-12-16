#!/bin/sh
set -eu

repo="https://trassert.github.io/LumintoML"
installer="https://raw.githubusercontent.com/trassert/LumintoML/main/install.sh"
keyring=/etc/apt/keyrings/lumintoml.gpg

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this script as root, for example:" >&2
    echo "  curl -fsSL $installer | sudo sh" >&2
    exit 1
fi

install -d -m 755 /etc/apt/keyrings
curl -fsSL "$repo/lumintoml.gpg" -o "$keyring"
chmod 644 "$keyring"
echo "deb [signed-by=$keyring] $repo/ stable main" \
    > /etc/apt/sources.list.d/lumintoml.list
apt-get update
apt-get install -y lumintoml
