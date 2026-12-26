# SPDX-License-Identifier: Apache-2.0
# Kernel modules of the Pixel 9 Pro XL (komodo) kernel: SimplyLuma/linux branch
# zumapro (devices/google/komodo/device.toml [kernel]), arm64 defconfig with
# luma/config/luma.fragment and luma/config/zumapro.fragment, built by
# scripts/mobile/komodo/build-boot.sh. Source0 is that build's stripped
# modules_install tree, /usr/lib/modules/<release> without build/source links
# (scripts/packages/build-kernel-modules-luma-komodo.sh). The modules are signed
# with that build's key, so the package and the boot image of the same build
# belong together.
#
# The package carries no boot image and no luma-device-boot declaration: the
# komodo boot image holds Google's firmware in its initramfs, which may not be
# redistributed, and komodo starts its boot image from RAM (fastboot boot),
# never from boot_a/boot_b. The boot image keeps its own copies of the modules
# it loads; this package is what device.toml [kernel] package names, so the
# Release below moves whenever the kernel inputs do
# (scripts/devices/device-kernels.py check). Komodo has no device repository,
# so nothing installs it yet.
%global kver 7.2.15-zumapro
%global debug_package %{nil}
%global __strip /bin/true
%global _build_id_links none

Name:           kernel-modules-luma-komodo
Version:        7.2.15
Release:        1.luma.1%{?dist}
Summary:        Kernel modules for the Pixel 9 Pro XL kernel
License:        GPL-2.0-only AND Apache-2.0
URL:            https://github.com/SimplyLuma/linux/tree/zumapro
Source0:        komodo-kernel-modules.tar
Source1:        79-luma-komodo-compass.rules
ExclusiveArch:  aarch64
AutoReqProv:    no

%description
Loadable modules (and their modules.* indexes) for the Google Pixel 9 Pro XL
(komodo) kernel %{kver}, which starts from RAM with its own boot image.

%prep
%setup -q -c -T
tar -xf %{SOURCE0}
test -f usr/lib/modules/%{kver}/modules.dep

%build

%install
install -d %{buildroot}/usr/lib/modules
cp -a usr/lib/modules/%{kver} %{buildroot}/usr/lib/modules/
install -D -m 0644 %{SOURCE1} %{buildroot}/usr/lib/udev/rules.d/79-luma-komodo-compass.rules
# cp -a and install -d keep the build host's setgid bits and ACL masks; ship 0755/0644
# (00755: GNU chmod keeps a directory's setgid bit for 0755).
find %{buildroot} -type d -exec chmod 00755 {} +
find %{buildroot} -type f -exec chmod u+rw,go-w,go+rX {} +

%check
test -z "$(find %{buildroot} -type d ! -perm 0755)"
test -z "$(find %{buildroot} -type f ! -perm -0444)"
m=%{buildroot}/usr/lib/modules/%{kver}
test ! -e $m/vmlinuz && test ! -e $m/build && test ! -e $m/source
# The modules the boot image loads after switch_root (build-boot.sh $modules).
for k in drivers/soc/google/aoc drivers/soc/google/aoc-channel \
    drivers/soc/google/aoc-usf drivers/iio/common/aoc_usf/aoc-usf-iio \
    drivers/firmware/cirrus/cs_dsp \
    sound/soc/codecs/snd-soc-wm-adsp \
    sound/soc/codecs/snd-soc-cs35l41-lib sound/soc/codecs/snd-soc-cs35l41 \
    sound/soc/codecs/snd-soc-cs35l41-spi sound/soc/google/snd-soc-google-aoc \
    drivers/bluetooth/btqca drivers/bluetooth/hci_aoc \
    drivers/input/touchscreen/touch_bus_negotiator drivers/input/misc/aoc-gesture-wake \
    drivers/power/supply/max77759_charger \
    drivers/cpufreq/cpufreq-touch-boost \
    lib/crypto/libarc4 net/wireless/cfg80211 net/mac80211/mac80211 \
    drivers/net/wireless/broadcom/brcm80211/brcmutil/brcmutil \
    drivers/net/wireless/broadcom/brcm80211/brcmfmac/brcmfmac \
    drivers/net/wireless/broadcom/brcm80211/brcmfmac/wcc/brcmfmac-wcc \
    drivers/bluetooth/btbcm drivers/bluetooth/hci_uart \
    net/bluetooth/bnep/bnep \
    drivers/mfd/cs40l50-core drivers/mfd/cs40l50-i2c drivers/input/misc/cs40l50-vibra \
    net/nfc/nfc net/nfc/nci/nci drivers/nfc/st-nci/st-nci drivers/nfc/st-nci/st-nci_i2c; do
  test -f $m/kernel/$k.ko
done
# Stripped (INSTALL_MOD_STRIP=1) and signed (CONFIG_MODULE_SIG_ALL).
! readelf -S $m/kernel/drivers/soc/google/aoc.ko | grep -q '\.debug_info'
tail -c 28 $m/kernel/drivers/soc/google/aoc.ko | grep -q 'Module signature appended'

%files
%dir /usr/lib/modules/%{kver}
/usr/lib/modules/%{kver}/kernel/
/usr/lib/modules/%{kver}/modules.*

/usr/lib/udev/rules.d/79-luma-komodo-compass.rules

%changelog
* Fri Dec 25 2026 Adam Holden <adamh1776@proton.me> - 7.2.15-1.luma.1
- Modules of the Pixel 9 Pro XL kernel 7.2.15-zumapro (SimplyLuma/linux
  zumapro), from the build that makes its boot image.
