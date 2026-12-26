#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build the Luma boot image for the Pixel 9 Pro XL (komodo).
#
#   scripts/mobile/komodo/build-boot.sh --kernel <linux, branch zumapro> \
#       --firmware DIR --busybox-rpm busybox-1.37.0-7.fc44.aarch64.rpm \
#       --mali-fw /usr/lib/firmware/arm/mali/arch11.8/mali_csffw.bin.xz \
#       --avb-key testkey_rsa4096.pem [--out DIR] [--debug] [--dropbear PATH] \
#       [--lz4-kernel]
#
# --firmware is the tree firmware.py extracts from Google's factory image; a
# release build must match devices/google/komodo/firmware.manifest exactly.
# --debug builds luma-komodo-debug-boot.img with USB CDC-NCM, a BusyBox
# telnet shell on 10.0.0.2:23, the early boot log on 10.0.0.2:8080, and a
# console. --dropbear may add SSH. In --debug, --firmware may be omitted so
# a RAM-only rootfs bring-up can run before the rooted /vendor/firmware
# extract is complete. Release images start none of these listeners.
#
# The result is an Android boot image v4 holding only the kernel (DTB,
# initramfs and command line are built in) with an AVB hash footer signed
# with the public AOSP test key, which komodo's ABL requires even when
# unlocked. The initramfs is uncompressed (CONFIG_INITRAMFS_COMPRESSION_NONE):
# komodo ABL unpacks that form. Start the image with `fastboot boot`.
#
# --lz4-kernel wraps the ARM64 Image in the legacy LZ4 frame Pixel 9 stock
# kernels use (`lz4 -l`). The default payload is the uncompressed Image, as
# on husky. Whether a given ABL accepts Image or only the legacy LZ4 wrapper
# is recorded here so either form can be built.
#
# The image carries Google's firmware when --firmware is given: it is for
# your own phone. Whether it may be published is a separate question; it is
# never committed.
#
# Needs: clang/LLVM, mkbootimg, avbtool, rpm2cpio, cpio, python3. --lz4-kernel
# also needs lz4.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
luma=$(cd "$here/../../.." && pwd)
device=$luma/devices/google/komodo
busybox_sha256=5149092cf1238d65959b76df72d981f9825d09760f7ace9f56f570ea4c73d4b8
busybox_rpm_sha256=713dc842b23ad0a123f7d9e65612755bf5cae51b0585586bf3cfc7907f1f9ae9
# linux-firmware 20261224 arm/mali/arch11.8/mali_csffw.bin (Mali-G715).
# The same firmware compressed as .bin.xz is also accepted.
mali_fw_sha256=98ef32f43f05d03711580fb78f44a5b24dcd1f8a2f3ab09a25410fb3d39d7e1d
mali_fw_xz_sha256=85ac358396b70c426dcffec9951fd51653186b5341ebcb03f83773c44e952a93
# Modular drivers, loaded after switch_root by the init's units. TCPCI_MAXIM
# is built in. cfg80211, cs_dsp and the CS40L50 drivers are modules so they
# load after the firmware directory is in /run. hci_uart depends on btqca.
modules="drivers/soc/google/aoc drivers/soc/google/aoc-channel
drivers/soc/google/aoc-usf drivers/iio/common/aoc_usf/aoc-usf-iio
drivers/firmware/cirrus/cs_dsp
sound/soc/codecs/snd-soc-wm-adsp
sound/soc/codecs/snd-soc-cs35l41-lib sound/soc/codecs/snd-soc-cs35l41
sound/soc/codecs/snd-soc-cs35l41-spi sound/soc/google/snd-soc-google-aoc
drivers/bluetooth/btqca drivers/bluetooth/hci_aoc
drivers/input/touchscreen/touch_bus_negotiator drivers/input/misc/aoc-gesture-wake
drivers/power/supply/max77759_charger
drivers/cpufreq/cpufreq-touch-boost
lib/crypto/libarc4 net/wireless/cfg80211 net/mac80211/mac80211
drivers/net/wireless/broadcom/brcm80211/brcmutil/brcmutil
drivers/net/wireless/broadcom/brcm80211/brcmfmac/brcmfmac
drivers/net/wireless/broadcom/brcm80211/brcmfmac/wcc/brcmfmac-wcc
drivers/bluetooth/btbcm drivers/bluetooth/hci_uart
net/bluetooth/bnep/bnep
drivers/mfd/cs40l50-core drivers/mfd/cs40l50-i2c drivers/input/misc/cs40l50-vibra
net/nfc/nfc net/nfc/nci/nci drivers/nfc/st-nci/st-nci drivers/nfc/st-nci/st-nci_i2c"

kernel="" firmware="" busybox_rpm="" mali_fw="" avb_key="" dropbear=""
out=$PWD/out-komodo debug=0 lz4_kernel=0
while [ $# -gt 0 ]; do
	case $1 in
		--kernel) kernel=$2; shift 2 ;;
		--firmware) firmware=$2; shift 2 ;;
		--busybox-rpm) busybox_rpm=$2; shift 2 ;;
		--mali-fw) mali_fw=$2; shift 2 ;;
		--avb-key) avb_key=$2; shift 2 ;;
		--dropbear) dropbear=$2; shift 2 ;;
		--out) out=$2; shift 2 ;;
		--debug) debug=1; shift ;;
		--lz4-kernel) lz4_kernel=1; shift ;;
		*) echo "unknown argument $1" >&2; exit 2 ;;
	esac
done
[ -n "$kernel" ] && [ -n "$busybox_rpm" ] && [ -n "$mali_fw" ] && [ -n "$avb_key" ] ||
	{ sed -n '5,12p' "$0" >&2; exit 2; }
if [ "$debug" -eq 0 ] && [ -z "$firmware" ]; then
	echo "release builds need --firmware (or pass --debug)" >&2
	exit 2
fi
mkdir -p "$out"
kernel=$(realpath "$kernel") out=$(realpath "$out")
busybox_rpm=$(realpath "$busybox_rpm") mali_fw=$(realpath "$mali_fw") avb_key=$(realpath "$avb_key")
[ -z "$firmware" ] || firmware=$(realpath "$firmware")
[ -z "$dropbear" ] || dropbear=$(realpath "$dropbear")

toml() {  # toml FILE KEY [KEY...]
	python3 -c 'import sys, tomllib
v = tomllib.load(open(sys.argv[1], "rb"))
for k in sys.argv[2:]:
    v = v[k]
print(v)' "$@"
}
release=$(toml "$device/device.toml" kernel release)
config=$kernel/$(toml "$device/device.toml" kernel config)
common_config=$kernel/luma/config/luma.fragment
os_version=$(toml "$device/boot.toml" os_version)
patch_level=$(toml "$device/boot.toml" os_patch_level | cut -c1-7)
partition_size=$(toml "$device/boot.toml" partition_size)
rollback_index=$(toml "$device/boot.toml" avb rollback_index)
[ -f "$config" ] || { echo "no zumapro config fragment at $config" >&2; exit 1; }
[ -f "$common_config" ] || { echo "no shared Luma config fragment at $common_config" >&2; exit 1; }
# The kernel forces its built-in command line: boot.toml's fixed arguments,
# then the generic phone userdata image's filesystems (the UUIDs the device
# kit builder checks for) and ostree=aboot. The config must carry exactly that.
cmdline=$(python3 - "$device/boot.toml" "$luma/scripts/devices/build-device-kit.py" <<'EOF'
import importlib.util, sys, tomllib
spec = importlib.util.spec_from_file_location("kit", sys.argv[2])
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
boot = tomllib.load(open(sys.argv[1], "rb"))["cmdline"]
values = {"pmos_root_uuid": kit.ROOT_UUID, "pmos_boot_uuid": kit.BOOT_UUID, "ostree": "aboot"}
print(" ".join(boot["args"] + [f"{k}={values[k]}" for k in boot["generated"]]))
EOF
)
echo "$busybox_rpm_sha256  $busybox_rpm" | sha256sum -c --quiet
mali_got=$(sha256sum "$mali_fw" | awk '{print $1}')
[ "$mali_got" = "$mali_fw_sha256" ] || [ "$mali_got" = "$mali_fw_xz_sha256" ] || {
	echo "mali firmware SHA-256 $mali_got is not the pinned CSF firmware" >&2
	exit 1
}
if [ -n "$firmware" ]; then
	python3 "$here/firmware.py" check "$firmware" "$device/firmware.manifest"
elif [ "$debug" -eq 1 ]; then
	echo "debug: building without Google firmware" >&2
fi

obj=$out/build
work=$out/initramfs
rm -rf "$work"
mkdir -p "$work/root"/{proc,sys,dev,tmp,run,sysroot,luma/bin,luma/lib,luma/modules,luma/handheld,luma/mesa} "$obj"

# --- initramfs ----------------------------------------------------------------
(cd "$work" && rpm2cpio "$busybox_rpm" >busybox.cpio && cpio -idm --quiet ./usr/bin/busybox <busybox.cpio && rm busybox.cpio)
echo "$busybox_sha256  $work/usr/bin/busybox" | sha256sum -c --quiet
install -m 0755 "$work/usr/bin/busybox" "$work/root/luma/bin/busybox"
install -m 0755 "$here/initramfs/init" "$work/root/init"
# Luma's shared OSTree resolver, unchanged. Never hardcode a deployment path.
install -m 0644 "$luma/scripts/mobile/common/initramfs/luma-ostree-boot.sh" \
	"$work/root/luma/lib/ostree-boot.sh"
mkdir -p "$work/root/lib/firmware"
if [ -n "$firmware" ]; then
	cp -r "$firmware/." "$work/root/lib/firmware/"
fi
case $mali_fw in
	*.xz) install -D -m 0644 "$mali_fw" "$work/root/lib/firmware/arm/mali/arch11.8/mali_csffw.bin.xz" ;;
	*) install -D -m 0644 "$mali_fw" "$work/root/lib/firmware/arm/mali/arch11.8/mali_csffw.bin" ;;
esac
install -m 0644 "$luma/config/mobile/luma-shell-handheld.dconf" \
	"$luma/config/mobile/luma-greeter-handheld.dconf" \
	"$luma/config/mobile/logind-handheld.conf" "$work/root/luma/handheld/"
install -m 0644 "$here/initramfs/luma-komodo-power.dconf" "$work/root/luma/handheld/"
install -m 0644 "$luma/config/mobile/display-geometry/google-komodo.json" \
	"$work/root/luma/handheld/display-geometry.json"
install -m 0755 "$here/mesa/90-luma-komodo-gpu" "$work/root/luma/mesa/"
install -m 0755 "$here/mesa/flatpak-gl-extension" "$work/root/luma/mesa/"
install -D -m 0755 "$here/initramfs/audio/speaker-calibrate" "$work/root/luma/audio/speaker-calibrate"
install -D -m 0755 "$here/initramfs/audio/speaker-ready" "$work/root/luma/audio/speaker-ready"
install -D -m 0644 "$here/initramfs/audio/aoc-audio.conf" "$work/root/luma/audio/aoc-audio.conf"
install -D -m 0644 "$here/initramfs/audio/HiFi.conf" "$work/root/luma/audio/HiFi.conf"
install -D -m 0644 "$here/initramfs/audio/wireplumber-aoc.conf" "$work/root/luma/audio/wireplumber-aoc.conf"
if [ "$debug" -eq 1 ]; then
	: > "$work/root/luma/debug"
	install -m 0755 "$here/initramfs/reboot" "$work/root/luma/bin/reboot"
	# restart2 helper so `reboot bootloader` reaches Pixel ABL.
	command -v aarch64-linux-gnu-gcc >/dev/null ||
		{ echo "aarch64-linux-gnu-gcc is required for --debug reboot" >&2; exit 1; }
	aarch64-linux-gnu-gcc -static -Os -o "$work/root/luma/bin/luma-reboot" \
		"$here/initramfs/luma-reboot.c"
	if [ -n "$dropbear" ]; then
		install -m 0755 "$dropbear" "$work/root/luma/bin/dropbear"
	fi
fi
cat > "$work/devnodes.list" <<'EOF'
dir /dev 0755 0 0
nod /dev/console 0600 0 0 c 5 1
nod /dev/null 0666 0 0 c 1 3
EOF

# --- kernel -------------------------------------------------------------------
# Luma kernels start with arm64 defconfig, then merge the shared and family
# fragments. Derive LOCALVERSION from device.toml.
base_release=$(make -s -C "$kernel" ARCH=arm64 kernelversion)
case $release in
	"$base_release"*) localversion=${release#"$base_release"} ;;
	*) echo "kernel release $release is not based on $base_release" >&2; exit 1 ;;
esac
k() { make -C "$kernel" O="$obj" ARCH=arm64 LLVM=1 LOCALVERSION= "$@"; }
k defconfig
"$kernel/scripts/kconfig/merge_config.sh" -m -O "$obj" \
	"$obj/.config" "$common_config" "$config"
"$kernel/scripts/config" --file "$obj/.config" --set-str CMDLINE "$cmdline"
"$kernel/scripts/config" --file "$obj/.config" --enable CMDLINE_FORCE
"$kernel/scripts/config" --file "$obj/.config" --set-str LOCALVERSION "$localversion"
"$kernel/scripts/config" --file "$obj/.config" --disable LOCALVERSION_AUTO
"$kernel/scripts/config" --file "$obj/.config" --set-str INITRAMFS_SOURCE \
	"$work/root $work/devnodes.list"
# komodo ABL unpacks an uncompressed built-in initramfs. Pixel ABL carries no
# initrd range, so the DTB and the initramfs are both built into the kernel
# (CONFIG_LUMA_EMBEDDED_DTB, CONFIG_INITRAMFS_SOURCE).
"$kernel/scripts/config" --file "$obj/.config" \
	--disable INITRAMFS_COMPRESSION_GZIP --disable INITRAMFS_COMPRESSION_XZ \
	--disable INITRAMFS_COMPRESSION_LZ4 --enable INITRAMFS_COMPRESSION_NONE
k olddefconfig
k include/config/auto.conf
[ "$(sed -n 's/^CONFIG_CMDLINE="\(.*\)"$/\1/p' "$obj/.config")" = "$cmdline" ] || {
	echo "configured kernel command line differs from boot.toml" >&2
	exit 1
}
grep -qx 'CONFIG_CMDLINE_FORCE=y' "$obj/.config" || {
	echo "configured kernel does not force its command line" >&2
	exit 1
}
grep -qx 'CONFIG_INITRAMFS_COMPRESSION_NONE=y' "$obj/.config" || {
	echo "configured kernel does not leave the initramfs uncompressed" >&2
	exit 1
}
[ "$(k -s kernelrelease)" = "$release" ] || { echo "kernel release is not $release" >&2; exit 1; }
# The embedded DTB first (vmlinux links it in, and no rule builds it), then
# vmlinux, which modpost needs; the Image link below repacks the initramfs once
# the modules are in it.
k -j"$(nproc)" exynos/google/zumapro-komodo.dtb
k -j"$(nproc)" vmlinux
k -j"$(nproc)" modules
rm -rf "$out/modules"
k INSTALL_MOD_PATH="$out/modules" INSTALL_MOD_STRIP=1 modules_install
for m in $modules; do
	ko=$out/modules/lib/modules/$release/kernel/$m.ko
	if [ ! -f "$ko" ]; then
		echo "warning: $m.ko was not built; skipping" >&2
		continue
	fi
	tail -c 28 "$ko" | grep -q '~Module signature appended~' ||
		{ echo "$m.ko is not signed" >&2; exit 1; }
	install -m 0644 "$ko" "$work/root/luma/modules/"
done
# Every packed module's modules.dep entries must themselves be packed.
# Built-in code does not appear in modules.dep.
depfile=$out/modules/lib/modules/$release/modules.dep
[ -f "$depfile" ] || { echo "no modules.dep at $depfile" >&2; exit 1; }
python3 - "$depfile" "$work/root/luma/modules" <<'EOF'
import pathlib, sys
depfile, packed_dir = sys.argv[1], pathlib.Path(sys.argv[2])
packed = {p.name for p in packed_dir.glob("*.ko")}
missing = []
for line in pathlib.Path(depfile).read_text().splitlines():
    if ":" not in line:
        continue
    left, right = line.split(":", 1)
    name = pathlib.Path(left.strip()).name
    if name not in packed:
        continue
    for dep in right.split():
        dep_name = pathlib.Path(dep).name
        if dep_name not in packed:
            missing.append(f"{name} needs {dep_name}")
if missing:
    raise SystemExit("unpacked module dependencies:\n" + "\n".join(missing))
print(f"modules.dep closure ok for {len(packed)} modules")
EOF
brcmfmac=$work/root/luma/modules/brcmfmac.ko
[ -f "$brcmfmac" ] || { echo "brcmfmac.ko was not packed" >&2; exit 1; }
modinfo -F alias "$brcmfmac" | grep -qx 'pci:v000014E4d00004438sv\*sd\*bc02sc80i\*' ||
	modinfo -F alias "$brcmfmac" | grep -q 'pci:v000014E4d00004438' ||
	{ echo "brcmfmac.ko does not list the BCM4390 PCIe alias" >&2; exit 1; }
k -j"$(nproc)" Image

payload=$obj/arch/arm64/boot/Image
if [ "$lz4_kernel" -eq 1 ]; then
	command -v lz4 >/dev/null || { echo "lz4 is required for --lz4-kernel" >&2; exit 1; }
	payload=$out/Image.lz4
	lz4 -q -f -l -12 -T1 "$obj/arch/arm64/boot/Image" "$payload"
	lz4 -q -f -d "$payload" "$out/Image.roundtrip"
	cmp -s "$obj/arch/arm64/boot/Image" "$out/Image.roundtrip" || {
		echo "legacy LZ4 kernel round trip differs" >&2
		exit 1
	}
fi

# --- boot image (devices/google/komodo/boot.toml) ------------------------------
if [ "$debug" -eq 1 ]; then
	img=$out/luma-komodo-debug-boot.img
	cmdline_out=$out/luma-komodo-debug-boot.cmdline
else
	img=$out/luma-komodo-boot.img
	cmdline_out=$out/luma-komodo-boot.cmdline
fi
mkbootimg --header_version 4 --kernel "$payload" \
	--os_version "$os_version" --os_patch_level "$patch_level" --cmdline "" -o "$img"
avbtool add_hash_footer --image "$img" --partition_name boot \
	--partition_size "$partition_size" --key "$avb_key" --algorithm SHA256_RSA4096 \
	--rollback_index "$rollback_index"
printf '%s\n' "$cmdline" > "$cmdline_out"
sha256sum "$img"
