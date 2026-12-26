# SPDX-License-Identifier: Apache-2.0
import hashlib
from pathlib import Path
import re
import tomllib
import unittest

DEVICE = Path(__file__).resolve().parents[1]
ROOT = DEVICE.parents[2]

IDENTITY = {"efs", "efs_backup", "modem_userdata", "persist", "devinfo"}

# The phone's GPT partition names, matching the Tensor layout husky records
# and the Pixel 9 boot partition size of 64 MiB.
PARTITIONS = set("""
abl_a abl_b bl1_a bl1_b bl2_a bl2_b bl31_a bl31_b blenv boot_a boot_b devinfo
dpm_a dpm_b dram_train_a dram_train_b dtbo_a dtbo_b efs efs_backup fips frp
gcf_a gcf_b gsa_a gsa_b gsa_bl1_a gsa_bl1_b init_boot_a init_boot_b klog
ldfw_a ldfw_b metadata mfg_data misc modem_a modem_b modem_userdata pbl_a pbl_b
persist pinfo pvmfw_a pvmfw_b super trusty_persist trusty_userdata tzsw_a
tzsw_b ufs_internal userdata vbmeta_a vbmeta_b vbmeta_system_a vbmeta_system_b
vbmeta_vendor_a vbmeta_vendor_b vendor_boot_a vendor_boot_b
vendor_kernel_boot_a vendor_kernel_boot_b
""".split())


def load(name):
    return tomllib.loads((DEVICE / name).read_text())


class KomodoProfile(unittest.TestCase):
    def test_experimental_tier_and_soc(self):
        device = load("device.toml")
        soc = tomllib.loads((ROOT / "socs/google/zumapro/soc.toml").read_text())
        self.assertEqual(device["tier"], "experimental")
        self.assertEqual(device["soc"], "google/zumapro")
        self.assertEqual(device["fastboot_product"], "komodo")
        self.assertEqual(device["year"], 2024)
        self.assertEqual(device["maintainers"], ["@androidfilesharing"])
        self.assertEqual(soc["boot"]["format"], "android-boot-v4")
        self.assertEqual(soc["kernel"]["branch"], "zumapro")
        self.assertIn("google,komodo", device["kit"]["compatible"])

    def test_no_published_release_is_invented(self):
        device = load("device.toml")
        self.assertNotIn("releases", device)
        self.assertNotIn("device_repo", device)
        self.assertEqual(device["updates"]["ostree_ref"], "luma/1/aarch64/nightly")

    def test_kernel_uses_the_luma_zumapro_branch_layout(self):
        kernel = load("device.toml")["kernel"]
        self.assertEqual(kernel["tag"], "luma-kernel-7.2.15-zumapro")
        self.assertEqual(kernel["release"], "7.2.15-zumapro")
        self.assertEqual(kernel["config"], "luma/config/zumapro.fragment")
        self.assertEqual(kernel["dtb"], "google/zumapro-komodo.dtb")
        build = (ROOT / "scripts/mobile/komodo/build-boot.sh").read_text()
        self.assertIn("luma/config/luma.fragment", build)
        self.assertIn("scripts/kconfig/merge_config.sh", build)
        self.assertIn("exynos/google/zumapro-komodo.dtb", build)

    def test_kernel_package_carries_this_kernels_modules_only(self):
        kernel = load("device.toml")["kernel"]
        self.assertEqual(kernel["package"], "kernel-modules-luma-komodo")
        self.assertNotIn("build", kernel)
        spec = (ROOT / "packaging/rpm/kernel-modules-luma-komodo.spec").read_text()
        self.assertIn(f"%global kver {kernel['release']}\n", spec)
        self.assertIn(f"Version:        {kernel['release'].split('-')[0]}\n", spec)
        self.assertNotIn("device-boot", spec.split("%files", 1)[1])
        self.assertNotIn("Requires:", spec.replace("BuildRequires:", ""))
        build = (ROOT / "scripts/mobile/komodo/build-boot.sh").read_text()
        loaded = re.search(r'^modules="(.*?)"', build, re.S | re.M).group(1).split()
        checked = re.search(r"for k in (.*?); do", spec, re.S).group(1).replace("\\", " ").split()
        self.assertEqual(checked, loaded)
        self.assertIn('INSTALL_MOD_PATH="$out/modules" INSTALL_MOD_STRIP=1 modules_install', build)
        self.assertNotIn("llvm-strip", build)
        self.assertIn("Module signature appended", build)

    def test_identity_partitions_are_preserved(self):
        preserve = set(load("device.toml")["install"]["preserve"])
        self.assertTrue(IDENTITY <= preserve)

    def test_every_partition_but_userdata_is_preserved(self):
        preserve = load("device.toml")["install"]["preserve"]
        self.assertEqual(len(preserve), len(set(preserve)))
        self.assertEqual(set(preserve), PARTITIONS - {"userdata"})

    def test_only_userdata_is_written(self):
        device = load("device.toml")
        flashed = [step.split()[1] for step in device["kit"]["flash"] if step.startswith("flash ")]
        self.assertEqual(flashed, ["userdata"])
        self.assertEqual(device["kit"]["flash"],
                         ["flash userdata {userdata}", "boot {boot}"])
        guide = (DEVICE / "INSTALL.md").read_text()
        written = re.findall(r"fastboot\s+(?:flash|erase|format)(?::\S+)?\s+(\S+)", guide)
        self.assertEqual(written, ["userdata"])
        self.assertNotIn("--set-active", guide)
        self.assertNotIn("flashing lock", guide)

    def test_storage_other_than_userdata_is_read_only(self):
        init = (ROOT / "scripts/mobile/komodo/initramfs/init").read_text()
        protect = init.index("# --- 1b.")
        root = init.index("# --- 2. LumaRoot")
        self.assertLess(protect, root)
        block = init[protect:root]
        self.assertIn('case "$(readlink -f "$b")" in */*.ufs/*) ;; *) continue ;; esac', block)
        self.assertIn('ufs_ro "$disk"', block)
        self.assertIn('[ "/dev/${p##*/}" != "$userdata" ] || continue', block)
        self.assertIn('blockdev --setro "/dev/$1"', block)
        self.assertIn('fallback "userdata is read-only"', block)
        preserved = set(load("device.toml")["install"]["preserve"])
        checked = set(re.search(r"for name in ([a-z_ ]+); do", block).group(1).split())
        self.assertTrue(IDENTITY <= checked)
        self.assertTrue(IDENTITY <= preserved)
        self.assertIn('ENV{ID_PATH}=="platform-*.ufs-*", ENV{UDISKS_IGNORE}="1"', block)

    def test_avb_footer_matches_komodo_abl(self):
        boot = load("boot.toml")
        self.assertEqual(boot["partition_size"], 64 * 1024 * 1024)
        self.assertEqual(boot["avb"]["footer"], "hash")
        self.assertEqual(boot["avb"]["algorithm"], "SHA256_RSA4096")
        self.assertEqual(boot["avb"]["vbmeta"], "untouched")
        self.assertEqual(boot["dtbo"]["policy"], "stock")
        self.assertIn("arm64.nomte", boot["cmdline"]["args"])
        self.assertNotIn("earlycon", " ".join(boot["cmdline"]["args"]))

    def test_command_line_names_the_phone_image(self):
        cmdline = load("boot.toml")["cmdline"]
        self.assertEqual(cmdline["generated"], ["pmos_root_uuid", "pmos_boot_uuid", "ostree"])
        for arg in cmdline["args"]:
            self.assertFalse(arg.startswith(("pmos_", "ostree=")), arg)
        init = (ROOT / "scripts/mobile/komodo/initramfs/init").read_text()
        self.assertIn("pmos_root_uuid=", init)
        self.assertNotIn("03797c05-cf87-4eda-adc4-6ce111baf2d3", init)
        self.assertIn(". /luma/lib/ostree-boot.sh", init)
        self.assertIn("luma_ostree_resolve", init)
        # The firmware overlay reads the stateroot var under ostree/deploy.
        # Boot selection itself still goes through the shared resolver.
        boot = init.split("# --- 6. firmware and modules", 1)[0]
        self.assertNotIn("ostree/deploy/", boot)

    def test_boot_builder_embeds_dtb_and_uncompressed_initramfs(self):
        build = (ROOT / "scripts/mobile/komodo/build-boot.sh").read_text()
        self.assertIn("INITRAMFS_COMPRESSION_NONE", build)
        self.assertIn("CONFIG_CMDLINE_FORCE", build)
        self.assertIn("luma-ostree-boot.sh", build)
        self.assertIn("--debug", build)
        self.assertIn("release builds need --firmware", build)
        self.assertIn("--lz4-kernel", build)
        self.assertIn("luma-komodo-debug-boot.img", build)
        init = (ROOT / "scripts/mobile/komodo/initramfs/init").read_text()
        self.assertIn(
            "ConditionPathExists=/run/luma-komodo-modules/cpufreq-touch-boost.ko",
            init)
        self.assertIn("drivers/cpufreq/cpufreq-touch-boost", build)
        self.assertIn("brcmfmac", build)
        self.assertIn("hci_uart", build)
        self.assertIn(
            'cp -a "$fw_dir/." /run/luma-komodo-firmware/',
            init)
        overlay = init.split(
            "echo -n /run/luma-komodo-firmware > /sys/module/firmware_class/parameters/path",
            1)[0]
        self.assertIn("/sysroot/ostree/deploy/luma/var/lib/luma-komodo/firmware", overlay)
        self.assertIn("/sysroot/ostree/deploy/*/var/lib/luma-komodo/firmware", overlay)
        self.assertIn("/sysroot/var/lib/luma-komodo/firmware", overlay)
        self.assertIn("overlaid local firmware from", overlay)
        self.assertIn("freqs=1704000,0,0,0,1572000,0,0,1885000", init)
        self.assertNotIn("freqs=1704000,0,0,0,1572000,0,0,0,1885000", init)
        self.assertIn("luma-komodo-wifi.service", init)
        self.assertIn("Before=NetworkManager.service", init)
        self.assertIn("bnep", build)
        self.assertIn("luma-komodo-bluetooth.service", init)
        self.assertIn("cfg80211", build)
        self.assertIn("cs40l50-core", build)
        self.assertIn("modules.dep closure", build)
        self.assertIn("insmod cfg80211.ko", init)
        self.assertIn("brcmfmac-wcc", build)
        self.assertIn("insmod brcmfmac-wcc.ko", init)
        wifi = init.split("luma-komodo-wifi.service", 1)[1]
        self.assertLess(wifi.find("insmod brcmfmac.ko"), wifi.find("insmod brcmfmac-wcc.ko"))
        self.assertIn("luma-komodo-haptics.service", init)
        self.assertIn("cs40l50-vibra", init)
        self.assertIn("ALSA_CONFIG_UCM2=/run/luma-komodo-ucm2", init)
        self.assertIn("51-luma-komodo-aoc.conf", init)
        self.assertIn("speaker-calibrate", init)
        self.assertIn("luma-device-class", init)
        self.assertIn("luma-komodo-display-scale.service", init)
        self.assertIn("<connector>DSI-1</connector>", init)
        self.assertIn("<scale>2.6666666666666665</scale>", init)
        self.assertIn("<vendor>unknown</vendor>", init)
        self.assertIn("Before=display-manager.service", init)

    def test_debug_init_offers_usb_ncm_without_release_access(self):
        init = (ROOT / "scripts/mobile/komodo/initramfs/init").read_text()
        build = (ROOT / "scripts/mobile/komodo/build-boot.sh").read_text()
        self.assertIn("/luma/debug", init)
        self.assertIn("usb_gadget/luma", init)
        self.assertIn("ncm.usb0", init)
        self.assertIn("dropbear", init)
        self.assertIn("telnetd -F -b 10.0.0.2:23", init)
        self.assertIn("mountpoint -q /dev/pts", init)
        self.assertIn("devpts", init)
        self.assertIn("/run/luma-boot.log", init)
        self.assertIn("httpd -p 10.0.0.2:8080", init)
        self.assertIn("[ -f /luma/debug ] || return 0", init)
        self.assertIn("luma-reboot.c", build)
        reboot = (ROOT / "scripts/mobile/komodo/initramfs/reboot").read_text()
        self.assertIn("bootloader", reboot)
        helper = (ROOT / "scripts/mobile/komodo/initramfs/luma-reboot.c").read_text()
        self.assertIn("LINUX_REBOOT_CMD_RESTART2", helper)

    def test_debug_switch_root_enables_sshd_and_keeps_usb0(self):
        init = (ROOT / "scripts/mobile/komodo/initramfs/init").read_text()
        marker = 'say "switching to systemd"'
        self.assertIn(marker, init)
        before, after = init.split(marker, 1)
        self.assertIn("switch_root", after)
        gate = "if [ -f /luma/debug ]; then"
        self.assertIn(gate, before)
        release, debug = before.rsplit(gate, 1)
        self.assertIn(
            "/run/systemd/system/multi-user.target.wants/sshd.service", debug)
        self.assertIn("/usr/lib/systemd/system/sshd.service", debug)
        self.assertIn("90-luma-komodo-debug-usb.conf", debug)
        self.assertIn("interface-name:usb0", debug)
        self.assertIn("killall httpd", debug)
        self.assertIn("killall telnetd", debug)
        self.assertNotIn("/sysroot/etc", debug)
        # Release boots never take this gate, so sshd stays at the image
        # default and usb0 is not marked unmanaged.
        self.assertNotIn("sshd.service", release)
        self.assertNotIn("90-luma-komodo-debug-usb.conf", release)
        self.assertNotIn("interface-name:usb0", release)

    def test_firmware_manifest_is_exact(self):
        device = load("device.toml")
        manifest = (DEVICE / "firmware.manifest").read_bytes()
        self.assertEqual(hashlib.sha256(manifest).hexdigest(),
                         device["firmware"]["manifest_sha256"])
        self.assertEqual(device["firmware"]["files"], 0)
        self.assertEqual(manifest, b"H\t0\t-\t-\t-\n")

    def test_firmware_extractor_never_commits_blobs(self):
        firmware = (ROOT / "scripts/mobile/komodo/firmware.py").read_text()
        self.assertIn("never committed", firmware)
        self.assertIn("cs40l26.wmfw", firmware)
        self.assertIn("BCM4390", firmware)
        self.assertIn("brcmfmac4390b1-pcie.bin", firmware)
        self.assertIn("brcmfmac4390b1-pcie.txt_USI_G6BB_6327_V27", firmware)
        self.assertIn("BCM.google,komodo.hcd", firmware)
        self.assertIn("BCM_200.hcd", firmware)
        self.assertIn("0x40802", firmware)
        self.assertIn("KM4", firmware)
        self.assertIn("cs35l41", firmware)
        self.assertIn("mali_csffw.bin", firmware)
        guide = (DEVICE / "INSTALL.md").read_text()
        self.assertIn("DP21.261204.009", guide)
        self.assertIn("mali_csffw.bin", guide)

    def test_display_geometry_matches_the_km4_panel(self):
        import json
        geometry = json.loads((ROOT / "config/mobile/display-geometry/google-komodo.json").read_text())
        self.assertEqual(geometry["schema"], 1)
        self.assertEqual(geometry["connector"], "DSI-1")
        self.assertEqual(geometry["nativeWidth"], 1344)
        self.assertEqual(geometry["nativeHeight"], 2992)
        self.assertIn("KM4", geometry["provenance"])
        self.assertIn("1008x2244", geometry["provenance"])
        self.assertIn("exynosdrmfb", geometry["provenance"])
        self.assertIn("19440000.dsi.0", geometry["provenance"])


if __name__ == "__main__":
    unittest.main()
