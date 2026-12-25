#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Build kernel-modules-luma-komodo from a Pixel 9 Pro XL boot image build: the
# directory scripts/mobile/komodo/build-boot.sh --out wrote, which holds
# luma-komodo-boot.img and modules/lib/modules/<release> (the stripped,
# signed modules_install tree of the same kernel build). The package holds
# /usr/lib/modules/<release> without the build and source links. It carries no
# boot image (see packaging/rpm/kernel-modules-luma-komodo.spec).
#
#   build-kernel-modules-luma-komodo.sh --build BUILD_BOOT_OUT_DIR

set -euo pipefail
repo_root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
usage='usage: build-kernel-modules-luma-komodo.sh --build BUILD_BOOT_OUT_DIR'
[ "${1:-}" = --build ] && [ -n "${2:-}" ] || { echo "$usage" >&2; exit 2; }
build=$(realpath -e "$2")
spec="$repo_root/packaging/rpm/kernel-modules-luma-komodo.spec"
kver=$(python3 -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["kernel"]["release"])' \
  "$repo_root/devices/google/komodo/device.toml")
grep -q "^%global kver $kver\$" "$spec" ||
  { echo "error: the spec's kver is not device.toml's kernel release $kver" >&2; exit 1; }
tree="$build/modules/lib/modules/$kver"
[ -f "$build/luma-komodo-boot.img" ] || [ -f "$build/luma-komodo-debug-boot.img" ] ||
  { echo "error: $build has no luma-komodo-boot.img (build it with scripts/mobile/komodo/build-boot.sh)" >&2; exit 1; }
[ -f "$tree/modules.dep" ] || { echo "error: $build has no modules/lib/modules/$kver" >&2; exit 1; }

output_dir="$repo_root/build/packages/kernel-modules-luma-komodo"
mkdir -p "$(dirname "$output_dir")"
work_dir=$(mktemp -d "$output_dir.work.XXXXXX")
trap 'rm -rf "$work_dir"' EXIT INT TERM
rpmbuild_dir="$work_dir/rpmbuild"
mkdir -p "$rpmbuild_dir"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS} "$work_dir/tree/usr/lib/modules"
cp -a "$tree" "$work_dir/tree/usr/lib/modules/$kver"
rm -f "$work_dir/tree/usr/lib/modules/$kver"/{build,source}
tar -C "$work_dir/tree" --sort=name --owner=0 --group=0 --numeric-owner \
  -cf "$rpmbuild_dir/SOURCES/komodo-kernel-modules.tar" usr
install -m 0644 "$repo_root/scripts/mobile/komodo/79-luma-komodo-compass.rules" "$rpmbuild_dir/SOURCES/"
install -m 0644 "$spec" "$rpmbuild_dir/SPECS/"
# Nothing is compiled: the aarch64 package is assembled on any host.
rpmbuild -ba --target aarch64 --define "_topdir $rpmbuild_dir" \
  "$rpmbuild_dir/SPECS/kernel-modules-luma-komodo.spec"
rm -rf "$output_dir"
install -d -m 0755 "$output_dir/RPMS/aarch64" "$output_dir/SRPMS"
install -m 0644 "$rpmbuild_dir"/RPMS/aarch64/*.rpm "$output_dir/RPMS/aarch64/"
install -m 0644 "$rpmbuild_dir"/SRPMS/*.rpm "$output_dir/SRPMS/"
printf 'Pixel 9 Pro XL kernel modules package: %s\n' "$output_dir"
