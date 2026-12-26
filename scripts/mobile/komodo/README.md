<!-- SPDX-License-Identifier: Apache-2.0 -->
# Pixel 9 Pro XL (komodo) boot image

- `firmware.py`: extracts Google's firmware from the komodo factory image
  named in `devices/google/komodo/INSTALL.md` and checks a firmware tree
  against `firmware.manifest`. Wi-Fi blobs are stored as the `brcm/` names
  bcmdhd requests; Bluetooth patch RAM is stored as `brcm/BCM.hcd` and
  `brcm/BCM.google,komodo.hcd`. The firmware is not redistributable; it never
  enters git and stays on the machine that builds the image. The initramfs
  also loads firmware unpacked on the phone under
  `/var/lib/luma-komodo/firmware`. The committed
  manifest is empty until the rooted `/vendor/firmware` extract from
  `DP21.261204.009` is done.
- `build-boot.sh`: builds `luma-komodo-boot.img` (or
  `luma-komodo-debug-boot.img` with `--debug`) from the kernel
  (SimplyLuma/linux branch `zumapro`, config from `device.toml`), the
  firmware tree and the files below, with the AVB footer komodo's ABL
  requires. The kernel's built-in command line must be `boot.toml`'s; the
  build refuses any other. The DTB and initramfs are built into the kernel
  because Pixel ABL carries no initrd range. The initramfs is uncompressed
  (`CONFIG_INITRAMFS_COMPRESSION_NONE`). `--lz4-kernel` wraps the Image in
  the legacy LZ4 frame Pixel 9 stock kernels use. `--debug` may omit
  `--firmware`. The device kit is then
  `scripts/devices/build-device-kit.py --device google/komodo --boot-image
  luma-komodo-boot.img ...`.
- `initramfs/init`: mounts LumaRoot from `userdata`, picks the OSTree
  deployment with Luma's shared resolver
  (`scripts/mobile/common/initramfs/luma-ostree-boot.sh`, unchanged), grows
  the root on first boot and sets up what a device package would otherwise
  ship. Debug images bring up USB CDC-NCM at `10.0.0.2`, a BusyBox telnet
  shell on port 23, and the early boot log on port 8080. Before
  `switch_root` a debug image enables `sshd.service` for that boot,
  leaves `usb0` unmanaged, and stops the initramfs listeners. Release
  images start none of those listeners. On failure a release image shows
  the reason and powers off; a debug image stays on the console.
- `initramfs/audio/`: the AoC card's UCM profile and the speaker protection
  steps (calibration from the phone's own persist partition, read-only).
- `mesa/`: a private Mesa 26.3 until Luma's Mesa drives the Mali-G715.

The firmware travels in the boot image's initramfs, never in the repository.
