#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pixel 9 Pro XL (komodo) firmware: extract it from Google's factory image
and check it against devices/google/komodo/firmware.manifest.

  firmware.py extract --factory komodo-<build>-factory-<id>.zip \\
                      --sha256 <checksum Google publishes> --out DIR [--work DIR]
  firmware.py manifest DIR        print the manifest for a firmware tree
  firmware.py check DIR [MANIFEST] the tree must match the manifest exactly

The firmware is Google's and not redistributable: it is never committed, and
DIR stays on the build host. Download the factory image yourself from
https://developers.google.com/android/images#komodo (the page asks you to
accept Google's terms). The rooted /vendor/firmware extract from stock
Android DP21.261204.009 is still pending, so the committed manifest lists no
files. After the first successful extract, replace firmware.manifest and the
hashes in device.toml with `firmware.py manifest`.

Target set (none of these enter git):

  cs40l26.wmfw and the matching CS40L26 .bin blobs
  BCM4390 Wi-Fi firmware, NVRAM, CLM and TX-cap blobs, stored as the names
  bcmdhd requests under brcm/ (brcmfmac4390b1-pcie.bin and its board files)
  BCM4390 Bluetooth patch RAM (brcm/BCM.google,komodo.hcd and brcm/BCM.hcd,
  from the stock brcm/BCM_200.hcd)
  AoC image for board 0x40802 / KM4, stored as google/zumapro/aoc.bin
  USF sensor registry under google/usf/komodo/
  CS35L41 speaker-protection firmware named for subsystem komodo
  mali_csffw.bin from Luma's linux-firmware (not from Google; packed by
  build-boot.sh, not by this extractor)

Extraction reads vendor.img (or vendor_a from super.img) and needs unzip,
simg2img, lpunpack and debugfs (vendor is ext4). The tree is laid out as the
kernel requests the files (the boot image puts it in the initramfs as
/lib/firmware). The speakers' factory calibration is not here: it is per
phone and is read on the phone, read-only, from persist.
"""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "devices/google/komodo/firmware.manifest"

# (vendor path or directory, store path, required). A directory copies its tree.
# Required flags stay False until the DP21.261204.009 vendor tree is extracted
# and the real names are recorded; extract still copies every match it finds.
FILES = [
    ("firmware/cs40l26.wmfw", "cs40l26.wmfw", False),
    ("firmware/cs40l26.bin", "cs40l26.bin", False),
    ("firmware/cs40l26-svc.bin", "cs40l26-svc.bin", False),
    ("firmware/cs40l26-dvl.bin", "cs40l26-dvl.bin", False),
    ("firmware/cs40l26-dbc.bin", "cs40l26-dbc.bin", False),
    ("firmware/cs40l26-calib.wmfw", "cs40l26-calib.wmfw", False),
    ("firmware/brcm/BCM_200.hcd", "brcm/BCM.hcd", False),
    ("firmware/aoc.bin", "google/zumapro/aoc.bin", False),
    ("etc/sensors/registry", "google/usf/komodo", False),
    ("firmware/cs35l41-dsp1-spk-prot.wmfw",
     "cirrus/cs35l41-dsp1-spk-prot-komodo.wmfw", False),
    ("firmware/cs35l41-dsp1-spk-prot.bin",
     "cirrus/cs35l41-dsp1-spk-prot-komodo.bin", False),
    ("firmware/R-cs35l41-dsp1-spk-prot.bin",
     "cirrus/cs35l41-dsp1-spk-prot-komodo-r.bin", False),
]
# BCM4390 Wi-Fi names bcmdhd requests under brcm/. Stock vendor images may
# ship these names already, or the older bcmdhd names with the same suffixes.
WIFI_DESTS = (
    "brcmfmac4390b1-pcie.bin",
    "brcmfmac4390b1-pcie.txt",
    "brcmfmac4390b1-pcie.clm_blob",
    "brcmfmac4390b1-pcie.txcap_blob",
    "brcmfmac4390b1-pcie.bin_4390_b1",
    "brcmfmac4390b1-pcie.txt_4390_b1",
    "brcmfmac4390b1-pcie.clm_blob_4390_b1",
    "brcmfmac4390b1-pcie.txcap_blob_4390_b1",
    "brcmfmac4390b1-pcie.txt_USI_G6BB_6313_V13",
    "brcmfmac4390b1-pcie.txt_USI_G6BB_6321_V21",
    "brcmfmac4390b1-pcie.txt_USI_G6BB_6325_V25",
    "brcmfmac4390b1-pcie.txt_USI_G6BB_6327_V27",
)
WIFI_FROM_BCMDHD = {
    "fw_bcmdhd.bin": "brcmfmac4390b1-pcie.bin",
    "bcmdhd.cal": "brcmfmac4390b1-pcie.txt",
    "bcmdhd_clm.blob": "brcmfmac4390b1-pcie.clm_blob",
    "bcmdhd_txcap.blob": "brcmfmac4390b1-pcie.txcap_blob",
}
BT_DESTS = ("brcm/BCM.google,komodo.hcd", "brcm/BCM.hcd")


def wifi_store_name(name):
    """Destination basename under brcm/ for a vendor Wi-Fi firmware file."""
    if name in WIFI_DESTS:
        return name
    for src, dest in WIFI_FROM_BCMDHD.items():
        if name == src:
            return dest
        if name.startswith(src + "_"):
            return dest + name[len(src):]
    return None


def run(*cmd, **kw):
    subprocess.run(cmd, check=True, **kw)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def debugfs(image, request):
    return subprocess.run(["debugfs", "-R", request, str(image)], check=True,
                          capture_output=True, text=True).stdout


def dump(image, src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    run("debugfs", "-R", f"dump -p {src} {dest}", str(image), capture_output=True)
    if not dest.is_file() or dest.stat().st_size == 0:
        raise SystemExit(f"error: {src} not found in vendor")
    os.chmod(dest, 0o644)


def listing(image, directory):
    """Names in a vendor directory (debugfs ls -p: /inode/mode/uid/gid/name/size/)."""
    out = []
    for line in debugfs(image, f"ls -p {directory}").splitlines():
        parts = line.strip().split("/")
        if len(parts) >= 7 and parts[5] not in (".", ".."):
            out.append((parts[5], parts[2].startswith("04")))
    return out


def dump_tree(image, src, dest):
    entries = listing(image, src)
    if not entries:
        raise SystemExit(f"error: {src} is empty or missing in vendor")
    for name, is_dir in entries:
        if is_dir:
            dump_tree(image, f"{src}/{name}", dest / name)
        else:
            dump(image, f"{src}/{name}", dest / name)


def unsparse(path):
    """A raw copy of an Android sparse image (or the image itself if raw)."""
    with open(path, "rb") as f:
        magic = f.read(4)
    if magic != b"\x3a\xff\x26\xed":
        return path
    raw = path.with_suffix(".raw")
    run("simg2img", str(path), str(raw))
    path.unlink()
    return raw


def extract(args):
    factory = Path(args.factory).resolve()
    out = Path(args.out).resolve()
    if sha256(factory) != args.sha256.lower():
        raise SystemExit(f"error: {factory.name} does not match the published SHA-256")
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"error: {out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.work) as tmp:
        tmp = Path(tmp)
        inner = [n for n in subprocess.run(["unzip", "-Z1", str(factory)], check=True,
                                           capture_output=True, text=True).stdout.split()
                 if PurePosixPath(n).name.startswith("image-komodo-") and n.endswith(".zip")]
        if len(inner) != 1:
            raise SystemExit("error: expected one image-komodo-*.zip in the factory image")
        run("unzip", "-q", "-o", str(factory), inner[0], "-d", str(tmp))
        image = tmp / inner[0]
        members = subprocess.run(["unzip", "-Z1", str(image)], check=True,
                                 capture_output=True, text=True).stdout.split()
        member = "vendor.img" if "vendor.img" in members else "super.img"
        if member not in members:
            raise SystemExit("error: neither vendor.img nor super.img in the image zip")
        run("unzip", "-q", "-o", str(image), member, "-d", str(tmp))
        image.unlink()
        vendor = unsparse(tmp / member)
        if member == "super.img":
            parts = tmp / "parts"
            parts.mkdir()
            for name in ("vendor_a", "vendor"):
                if subprocess.run(["lpunpack", f"--partition={name}", str(vendor), str(parts)],
                                  capture_output=True).returncode == 0 and (parts / f"{name}.img").exists():
                    found = parts / f"{name}.img"
                    break
            else:
                raise SystemExit("error: no vendor partition in super.img")
            vendor.unlink()
            vendor = found
        with open(vendor, "rb") as f:
            f.seek(0x438)
            if f.read(2) != b"\x53\xef":
                raise SystemExit("error: vendor is not ext4 (an EROFS vendor needs another extractor)")
        copied = 0
        for src, dest, required in FILES:
            parent = str(PurePosixPath(src).parent)
            try:
                names = [n for n, _ in listing(vendor, parent)]
            except subprocess.CalledProcessError:
                names = []
            if PurePosixPath(src).name not in names:
                if required:
                    raise SystemExit(f"error: {src} not in vendor")
                print(f"missing (pending extract): {src}", file=sys.stderr)
                continue
            if src == "etc/sensors/registry":
                dump_tree(vendor, src, out / dest)
            else:
                dump(vendor, src, out / dest)
            copied += 1
            if dest == "brcm/BCM.hcd":
                for extra in BT_DESTS:
                    if extra != dest:
                        target = out / extra
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes((out / dest).read_bytes())
                        os.chmod(target, 0o644)
        if not (out / "brcm/BCM.hcd").is_file():
            try:
                names = [n for n, _ in listing(vendor, "firmware/brcm")]
            except subprocess.CalledProcessError:
                names = []
            if "BCM.hcd" in names:
                dump(vendor, "firmware/brcm/BCM.hcd", out / "brcm/BCM.hcd")
                copied += 1
                for extra in BT_DESTS:
                    if extra != "brcm/BCM.hcd":
                        target = out / extra
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes((out / "brcm/BCM.hcd").read_bytes())
                        os.chmod(target, 0o644)
        wifi = []
        for directory in ("firmware", "firmware/brcm"):
            try:
                wifi.extend((directory, n) for n, d in listing(vendor, directory)
                            if not d and wifi_store_name(n))
            except subprocess.CalledProcessError:
                pass
        for directory, name in sorted(wifi):
            dump(vendor, f"{directory}/{name}", out / "brcm" / wifi_store_name(name))
            copied += 1
        build = debugfs(vendor, "cat build.prop")
    for line in build.splitlines():
        if line.startswith("ro.vendor.build.fingerprint="):
            print(line.split("=", 1)[1])
    print(f"{sum(1 for p in out.rglob('*') if p.is_file())} files in {out}")
    if copied == 0:
        print("no target firmware files were found; inspect the vendor tree",
              file=sys.stderr)


def manifest_rows(tree):
    tree = Path(tree)
    rows = []
    for path in sorted(tree.rglob("*"), key=lambda p: p.relative_to(tree).as_posix()):
        rel = path.relative_to(tree).as_posix()
        if path.is_symlink():
            rows.append(("L", "777", "-", rel, os.readlink(path)))
        elif path.is_dir():
            rows.append(("D", "755", "-", rel, "-"))
        else:
            rows.append(("F", "644", sha256(path), rel, "-"))
    files = sum(1 for r in rows if r[0] == "F")
    header = [("H", str(files), "-", "-", "-")]
    body = header + rows
    return "\n".join("\t".join(r) for r in body) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--factory", required=True)
    e.add_argument("--sha256", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--work", default=None, help="scratch directory (needs ~20 GB)")
    m = sub.add_parser("manifest")
    m.add_argument("tree")
    c = sub.add_parser("check")
    c.add_argument("tree")
    c.add_argument("manifest", nargs="?", default=str(MANIFEST))
    args = p.parse_args()
    if args.cmd == "extract":
        extract(args)
    elif args.cmd == "manifest":
        sys.stdout.write(manifest_rows(args.tree))
    else:
        want = Path(args.manifest).read_text()
        if manifest_rows(args.tree) != want:
            raise SystemExit(f"error: {args.tree} does not match {args.manifest}")
        print("firmware matches the manifest")


if __name__ == "__main__":
    main()
