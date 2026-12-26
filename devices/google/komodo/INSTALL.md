# Luma Mobile on the Pixel 9 Pro XL (experimental)

Support for the Google Pixel 9 Pro XL (`komodo`) is experimental. There is no
published release yet: this guide is for developers testing builds from
source.
Installing Luma **erases everything on the phone**.

## What works

This is bring-up. The kernel tree targets the KM4 panel (1344x2992),
touch, UFS, USB gadget and the Tensor G4. Treat every other function as
untested until a `--debug` RAM boot has been confirmed on the phone.

Wi-Fi, Bluetooth, audio, sensors and vibration need firmware that Google
does not allow others to redistribute. It is on the phone's vendor
partition; Luma does not ship it (see `device.toml`). Rooted
`/vendor/firmware` extraction from stock Android `DP21.261204.009` is
still pending, so a `--debug` image can start without that tree.

Graphics acceleration needs Mesa 26.3 or newer (the Mali-G715 is not in
older releases). Until Luma's Mesa is that new, build a private copy with
`scripts/mobile/komodo/mesa/build-mesa.sh`.

## Known issues

- Firmware hashes are not recorded yet: `firmware.manifest` is empty until
  the factory image is extracted locally.
- `--debug` images expose USB CDC-NCM at `10.0.0.2`, a BusyBox telnet
  shell on port 23, and the early boot log at
  `http://10.0.0.2:8080/luma-boot.log`. Release images start no debug
  listener.
- Calls, SMS, mobile data, cameras and fingerprint unlock are unsupported.

## Before you start

- A Google Pixel 9 Pro XL (`komodo`, not the Pixel 9, 9 Pro or 9 Pro Fold)
  that can be unlocked.
- A USB-C **data** cable and a computer with `fastboot` (Android platform
  tools, version 35 or newer).
- The generic Luma phone system image, built from the ARM nightly with
  `scripts/mobile/build-phone-userdata.sh`.
- A komodo boot image. A release image carries Google's firmware, which
  Luma may not redistribute, so you build it yourself (see below).
- A backup of everything on the phone.

## Build the boot image

1. Download Google's factory image for `komodo` at build `DP21.261204.009`
   from
   [Google's factory images page](https://developers.google.com/android/images#komodo).
   The page asks you to accept Google's terms. Record the published SHA-256
   of the zip you downloaded; it is not pinned here yet.
2. Extract the firmware. The script needs `unzip`, `simg2img`, `lpunpack`
   and `debugfs`. Target files (none of them enter git):

   - CS40L26 haptics: `cs40l26.wmfw` and the matching `.bin` blobs
   - BCM4390 Wi-Fi firmware, NVRAM, CLM and TX-cap blobs
   - BCM4390 Bluetooth patch RAM (`brcm/BCM.hcd` or the vendor name the
     driver requests)
   - AoC image for board `0x40802` / KM4, plus the USF sensor registry
     under `google/usf/komodo/`
   - CS35L41 speaker-protection firmware named for subsystem `komodo`
   - `mali_csffw.bin` (from Luma's `linux-firmware`, not from Google)

   ```
   scripts/mobile/komodo/firmware.py extract \
       --factory komodo-dp21.261204.009-factory-XXXXXXXX.zip \
       --sha256 <checksum Google publishes> \
       --out komodo-firmware
   scripts/mobile/komodo/firmware.py manifest komodo-firmware
   ```

   After the first successful extract, replace `firmware.manifest` and
   `device.toml` `firmware.manifest_sha256` / `firmware.files` with the
   printed manifest. Until then, `firmware.py check` accepts only an empty
   tree, matching the committed empty manifest.

3. Build the boot image from the kernel branch named in
   `socs/google/zumapro/soc.toml` with `scripts/mobile/komodo/build-boot.sh`
   (its header lists the inputs). Release builds refuse firmware that
   differs from `firmware.manifest`. `--debug` may omit `--firmware` for
   RAM-only rootfs bring-up.

Keep a release boot image to yourself: it contains Google's firmware.

## Install

### Step 1. Unlock the bootloader

In Android, turn on Developer options, then **OEM unlocking**. Turn the phone
off, hold **Volume Down** and press **Power** until the Fastboot screen
appears, connect it and run:

```
fastboot flashing unlock
```

Confirm on the phone. Unlocking erases the phone.

### Step 2. Check that it's the right phone

```
fastboot devices
fastboot getvar product
```

Exactly one phone must be listed, and `product` must say `komodo`.

### Step 3. Install the system and start Luma

```
fastboot flash userdata luma-phone-userdata.sparse
fastboot boot luma-komodo-boot.img
```

For early bring-up without userdata, start a debug image from RAM:

```
fastboot boot luma-komodo-debug-boot.img
```

On the USB network the phone is `10.0.0.2`. While the initramfs is
running, from the host:

```
telnet 10.0.0.2 23
curl http://10.0.0.2:8080/luma-boot.log
curl http://10.0.0.2:8080/luma-dmesg.log
```

From that shell, `reboot` restarts the phone and `reboot bootloader`
returns it to the Fastboot screen.

After the debug image switches to the installed system, those
initramfs listeners stop. The same `--debug` boot then starts
`sshd.service` for that boot only and leaves `usb0` unmanaged, so
`10.0.0.2` stays reachable:

```
ssh luma@10.0.0.2
```

The boot image runs from memory and is never written to the phone, so a
restart returns to Google's bootloader and Android's boot partition. Run
`fastboot boot` again to start Luma.

Sign in as **luma** with the password **1234**, then change the password in
Settings right away.

Luma writes only `userdata`. The modem, radio calibration and identity
partitions (`efs`, `efs_backup`, `persist`, `modem_userdata`, `devinfo`), the
bootloader, `boot`, `vbmeta`, `dtbo`, `vendor_boot`, `vendor_kernel_boot`,
`init_boot` and `super` are never written, so Google's factory image
restores the phone fully.

## If something goes wrong

- Hold **Power** and **Volume Down** to return to the Fastboot screen.
- If the phone starts Android recovery and offers to wipe data, choose no
  and return to the Fastboot screen.
- If Luma stops responding, the phone's watchdog restarts it after a short
  while, usually into Android recovery. With the phone still on USB,
  `adb reboot bootloader` returns it to the Fastboot screen without
  touching the buttons; then run `fastboot boot` again.
- To go back to Android, flash
  [Google's factory image for the Pixel 9 Pro XL](https://developers.google.com/android/images#komodo)
  with its `flash-all` script.
- Never flash partition tables, relock the bootloader while Luma is installed,
  erase partitions other than `userdata`, or change `vbmeta`.
