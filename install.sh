#!/bin/sh
set -eu

repo="https://trassert.github.io/LumintoML"
installer="https://raw.githubusercontent.com/trassert/LumintoML/main/install.sh"
key="https://raw.githubusercontent.com/trassert/LumintoML/gh-pages/lumintoml.gpg"

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this script as root, for example:" >&2
    echo "  curl -fsSL $installer | sudo sh" >&2
    exit 1
fi

install -d -m 755 /etc/apt/keyrings
curl -fsSL "$key" -o /etc/apt/keyrings/lumintoml.gpg
chmod 644 /etc/apt/keyrings/lumintoml.gpg
echo "deb [signed-by=/etc/apt/keyrings/lumintoml.gpg] $repo/ stable main" \
    > /etc/apt/sources.list.d/lumintoml.list
apt-get update
apt-get install -y lumintoml
