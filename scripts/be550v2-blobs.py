#!/usr/bin/env python3
"""Get the TP-Link firmware files that the full Archer BE550 v2 build needs.

The 2.4 GHz radio of the IPQ5332 and the 5 and 6 GHz radios in a three-band
MLO setup only start with firmware from TP-Link's own stock images. These files
are proprietary, so they are never part of this repository. This script fetches
a stock release from TP-Link and puts the needed files into the git-ignored
files/ overlay, which the OpenWrt build then copies into the image.

  be550v2-blobs.py prepare                        download the pinned default (1.3.3) and build the overlay
  be550v2-blobs.py prepare ZIP_OR_BIN             manual mode: use a file you downloaded yourself
  be550v2-blobs.py fetch                          only download the pinned default into dl/be550v2-blobs/
  be550v2-blobs.py fetch   --version 1.3.3        download another pinned release
  be550v2-blobs.py list    [-r REGION]            firmware versions on a TP-Link site (scrapes the page)
  be550v2-blobs.py fetch   [-r REGION] --latest   newest release of a site (not pinned, not tested)

Without a version the script uses the pinned release 1.3.3. Its URL and sha256 are in
RELEASES below, so nothing is scraped and nothing has to be updated for it to keep
working. In manual mode the file is hashed and compared with the pin of the chosen
version (default 1.3.3). A difference only prints a warning, the run goes on. The
written overlay is compared with the pinned result in the same way.

What 'prepare' writes below files/lib/firmware/ath12k/:
  IPQ5332/hw1.0/                the Q6 firmware set (q6_fw0, q6_fw1, iu_fw, Data.msc)
  QCN9274/hw2.0/firmware-2.bin  the stock QCN9224 images in the ath12k container

Which releases work: 1.3.1 and 1.3.3 (Wi-Fi build WLAN.WBE.1.4-01734). The
firmware of older releases and of 1.4.1 does not start with this port, although
1.4.1 carries the same build name. The TrustZone of this device rejects the generic
OpenWrt firmware for the IPQ5332. Newer releases are untested.

The vendor images are RSA-signed and encrypted. 'prepare' needs the tplink_decrypt
tool (https://github.com/sidhantgoel/tplink_decrypt), built by you and given with
--decrypt or $TPLINK_DECRYPT. Other tools: ubireader_extract_images (ubi_reader),
unsquashfs and unzip. The QCN9224 container takes two small entries (timestamp and
feature flags) from constants in this script. They equal the ones in the generic
ath12k-firmware-qcn9274 firmware-2.bin. --template FILE takes them from another
container instead.

Only the Python standard library is used. Do not distribute the resulting images.
"""
import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DL = ROOT / "dl" / "be550v2-blobs"
SITE = "https://www.tp-link.com"
PAGE = SITE + "/{region}/support/download/archer-be550/v2/"
# TP-Link serves a bare page to the default urllib agent on some sites
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"
DEFAULT_REGION = "uk"
UBI_MAGIC = b"UBI#"
FW_DIR = "lib/firmware/IPQ5332/WIFI_FW"
Q6_FILES = ("q6_fw0.", "q6_fw1.", "iu_fw.", "Data.msc")
KNOWN_GOOD_BUILD = "WLAN.WBE.1.4-01734"
DEFAULT_VERSION = "1.3.3"
# Pinned stock releases. 'zip' is the sha256 of the download, 'overlay' the sha256 over the files
# that 'prepare' writes (see overlay_hash). The firmware of older releases and of 1.4.1
# does not start with this port. A mismatch only warns.
RELEASES = {
    "1.3.1": {
        "url": "https://static.tp-link.com/upload/firmware/2026/202605/20260518/Archer BE550v2_260403.zip",
        "zip": "a6106666c612851736f9574d0e8c810f78c1e1834ca9b4601d02814426c6bf6a",
        "overlay": "5db63ff6bf6611184138926715d3d33c1df43ac373381ed210117a70e5c2e94b",
    },
    "1.3.3": {
        "url": "https://static.tp-link.com/upload/firmware/2026/202607/20260729/Archer BE550_V2_260623.zip",
        "zip": "54d389c262972ea2ecce27831563027814bf3b9f23fc172f0715ced8607522e2",
        "overlay": "e092e90681e0e047ac133f7c19318c4add049c5831f248ea9b227503336ba83a",
    },
}

MAGIC = b"QCOM-ATH12K-FW\0"
IE_TIMESTAMP, IE_FEATURES, IE_AMSS, IE_M3, IE_AMSS_DUALMAC = range(5)
# The two entries of the container that do not come from the stock image. Both are the same in
# the generic firmware-2.bin of linux-firmware 20260622 and 20261124.
CONTAINER_HEADER = {IE_TIMESTAMP: bytes.fromhex("7d863869"), IE_FEATURES: b"\x03"}


def die(msg):
    sys.exit("error: " + msg)


def warn(msg):
    print("warning: " + msg, file=sys.stderr)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def overlay_hash(files):
    """sha256 over the firmware files that prepare writes: sorted 'path sha256' lines."""
    base = files / "lib/firmware/ath12k"
    lines = []
    for sub in ("IPQ5332/hw1.0", "QCN9274/hw2.0"):
        for p in sorted((base / sub).rglob("*")):
            if p.is_file():
                lines.append(f"{p.relative_to(base)} {sha256_file(p)}\n")
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def check_zip(path, version):
    """Compare a firmware file with the pin of a release. Only warns."""
    digest = sha256_file(path)
    pin = RELEASES[version]["zip"]
    if digest == pin:
        print(f"sha256 matches the pinned {version} release")
        return version
    for v, r in RELEASES.items():
        if digest == r["zip"]:
            warn(f"{Path(path).name} is the pinned {v} release, not {version}. Going on.")
            return v
    warn(f"{Path(path).name} does not match the pinned {version} release (sha256 {digest})."
         f" Going on, but the result is not what was tested.")
    return None


# TP-Link download pages

def quote(url):
    # Some file names hold spaces and brackets.
    return urllib.parse.quote(url, safe=":/?=&%")


def fetch(url):
    req = urllib.request.Request(quote(url), headers={"User-Agent": UA, "Accept-Language": "en"})
    try:
        return urllib.request.urlopen(req, timeout=60)
    except OSError as e:
        die(f"cannot fetch {url}: {e}")


def get_page(region):
    req = urllib.request.Request(PAGE.format(region=region), headers={"User-Agent": UA, "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode("utf-8", "replace")
    except OSError as e:
        die(f"cannot read the {region} page: {e}")


def text_of(html):
    t = re.sub(r"<[^>]+>", "|", html)
    t = re.sub(r"&nbsp;", " ", t)
    return re.sub(r"(\|\s*)+", "|", re.sub(r"\s+", " ", t))


def parse_firmware(html):
    """Return the firmware entries of the Firmware tab."""
    start = html.find('id="tabpanel-Firmware"')
    if start < 0:
        return []
    end = html.find('id="tabpanel-', start + 50)
    seg = html[start:end if end > 0 else len(html)]
    out = []
    for tab in re.findall(r"<table class=\"download-resource-table[^>]*>.*?</table>", seg, re.S):
        urls = re.findall(r'href="(https://static\.tp-link\.com/upload/firmware/[^"]+\.zip)"', tab)
        if not urls:
            continue
        txt = text_of(tab)
        name = txt.lstrip("|").split("|", 1)[0].strip()
        date = re.search(r"Published Date:\s*\|?\s*(\d{4}-\d{2}-\d{2})", txt)
        size = re.search(r"File Size:\s*\|?\s*([\d.]+\s*[KMG]B)", txt)
        out.append({"name": name, "url": urls[0], "date": date.group(1) if date else "?",
                    "size": size.group(1) if size else "?"})
    return out


def entries_for(region):
    fw = [e for e in parse_firmware(get_page(region)) if re.search(r"(?i)v2", e["name"] + e["url"])]
    if not fw:
        print(f"note: the {region} site lists no V2 firmware. Try another code, for example"
              f" uk, de, fr, bg, au or ca.", file=sys.stderr)
    return sorted(fw, key=lambda e: e["date"], reverse=True)


def cmd_list(args):
    for i, e in enumerate(entries_for(args.region), 1):
        print(f"{i:2}  {e['date']}  {e['size']:>9}  {e['name']}")
        print(f"      {e['url']}")


def pick(fw, args):
    if not fw:
        die("nothing to pick")
    if args.match:
        hit = [e for e in fw if args.match.lower() in (e["name"] + e["url"]).lower()]
        if len(hit) != 1:
            die(f"--match {args.match!r} fits {len(hit)} entries, need exactly one")
        return hit[0]
    if args.number:
        if not 1 <= args.number <= len(fw):
            die(f"--number must be 1..{len(fw)}")
        return fw[args.number - 1]
    return fw[0]


def download(url, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    with fetch(url) as r, open(part, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    part.rename(dest)


def pinned_zip(version):
    """Path of a pinned release in dl/, downloaded when it is missing."""
    rel = RELEASES.get(version)
    if not rel:
        die(f"unknown version {version!r}, pinned: {', '.join(RELEASES)}")
    dest = DL / Path(urllib.parse.unquote(rel["url"])).name
    if dest.exists():
        print(f"already there: {dest}")
    else:
        print(f"downloading the pinned {version} release -> {dest}")
        download(rel["url"], dest)
    check_zip(dest, version)
    return dest


def cmd_fetch(args):
    if args.latest or args.number or args.match:
        e = pick(entries_for(args.region), args)
        dest = DL / Path(urllib.parse.unquote(e["url"])).name
        if dest.exists():
            print(f"already there: {dest}")
        else:
            print(f"{e['name']} ({e['size']}) -> {dest}")
            download(e["url"], dest)
        warn("this release is not pinned, use 1.3.1 or 1.3.3. Older releases and 1.4.1 do not work")
        print("sha256", sha256_file(dest), dest.name)
    else:
        dest = pinned_zip(args.version or DEFAULT_VERSION)
    print(f"next: {Path(sys.argv[0]).name} prepare '{dest}'")


# unpacking the vendor image

def need(tool, hint):
    p = shutil.which(tool)
    if not p:
        die(f"{tool} not found. {hint}")
    return p


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode:
        die(f"{cmd[0]} failed ({r.returncode}): {(r.stderr or r.stdout).strip()[-400:]}")
    return r


def find_decrypt(args):
    for c in (args.decrypt, os.environ.get("TPLINK_DECRYPT")):
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return str(Path(c).resolve())
    die("tplink_decrypt not found. Build it from https://github.com/sidhantgoel/tplink_decrypt"
        " and pass --decrypt PATH or set TPLINK_DECRYPT.")


def ubi_from_bin(binfile, args, work):
    """Decrypt a vendor .bin and cut the UBI image out of the payload."""
    dec = find_decrypt(args)
    shutil.copy(binfile, work / "fw.bin")
    run([dec, "fw.bin", "fw.bin.dec"], cwd=work)
    data = (work / "fw.bin.dec").read_bytes()
    off = data.find(UBI_MAGIC)
    if off < 0:
        die("no UBI image found in the decrypted payload")
    ubi = work / "ubi.img"
    ubi.write_bytes(data[off:])
    return ubi


def unpack_firmware(ubi, outdir, work):
    """UBI image to squashfs volume to lib/firmware under outdir."""
    need("ubireader_extract_images", "Install it with: uv tool install ubi_reader")
    need("unsquashfs", "Install squashfs-tools.")
    imgs = work / "img"
    run(["ubireader_extract_images", "-o", str(imgs), str(ubi)])
    vols = sorted(imgs.rglob("*vol-ubi_rootfs*"))
    if len(vols) != 1:
        die(f"expected one ubi_rootfs volume, found {len(vols)}")
    run(["unsquashfs", "-n", "-d", str(outdir), str(vols[0]), "lib/firmware"])


# ath12k container

def pad4(n):
    return (n + 3) & ~3


def parse_container(path):
    data = Path(path).read_bytes()
    if not data.startswith(MAGIC):
        die(f"{path}: not an ath12k firmware container")
    off = pad4(len(MAGIC))
    ies = {}
    while off + 8 <= len(data):
        ie_id, ie_len = struct.unpack_from("<II", data, off)
        off += 8
        ies[ie_id] = data[off:off + ie_len]
        off += pad4(ie_len)
    return ies


def build_container(items):
    out = bytearray(MAGIC)
    out += b"\0" * (pad4(len(MAGIC)) - len(MAGIC))
    for ie_id, blob in items:
        out += struct.pack("<II", ie_id, len(blob))
        out += blob
        out += b"\0" * (pad4(len(blob)) - len(blob))
    return bytes(out)


# prepare

def cmd_prepare(args):
    version = args.version or DEFAULT_VERSION
    if args.source:
        src = Path(args.source)
        if not src.is_file():
            die(f"{src} is not a file")
        print(f"manual mode: {src}")
        if src.suffix.lower() == ".zip":
            known = check_zip(src, version)
        else:
            known = None
            warn(f"{src.name} is not a zip, so its hash cannot be compared with the pinned releases")
    else:
        src = pinned_zip(version)
        known = version
    files = Path(args.files) if args.files else ROOT / "files"
    with tempfile.TemporaryDirectory(prefix="be550v2-blobs-") as w:
        work = Path(w)
        binfile = src
        if src.suffix.lower() == ".zip":
            need("unzip", "Install unzip.")
            run(["unzip", "-o", "-q", str(src), "*.bin", "-d", str(work / "zip")])
            bins = sorted((work / "zip").rglob("*.bin"))
            if len(bins) != 1:
                die(f"expected one .bin in the zip, found {len(bins)}")
            binfile = bins[0]
        ubi = ubi_from_bin(binfile, args, work)
        root = work / "rootfs"
        unpack_firmware(ubi, root, work)

        wifi = root / FW_DIR
        version = (wifi / "fw_version.txt")
        build = version.read_text(errors="replace") if version.is_file() else ""
        if KNOWN_GOOD_BUILD not in build:
            print(f"warning: this release does not carry {KNOWN_GOOD_BUILD}. Only stock 1.3.1 and 1.3.3"
                  f" are known to work on this device.", file=sys.stderr)
        # 1.4.1 has the same build name as 1.3.3, but only 1.4.1 ships this file
        if (wifi / "license.pfm").is_file():
            warn("this release ships license.pfm, like stock 1.4.1. The Wi-Fi firmware of 1.4.1 does"
                 " not start with this port, so the image would have no Wi-Fi. Use 1.3.3.")

        q6dir = files / "lib/firmware/ath12k/IPQ5332/hw1.0"
        qdir = files / "lib/firmware/ath12k/QCN9274/hw2.0"
        # the two directories belong to this script, so a rerun never leaves stale files behind
        shutil.rmtree(q6dir, ignore_errors=True)
        shutil.rmtree(qdir, ignore_errors=True)
        q6dir.mkdir(parents=True, exist_ok=True)
        n = 0
        for p in sorted(wifi.iterdir()):
            if p.is_file() and p.name.startswith(Q6_FILES):
                shutil.copy(p, q6dir / p.name)
                n += 1
        if not n:
            die(f"no Q6 files found in {FW_DIR}")

        amss = wifi / "qcn9224" / "amss_dualmac.bin"
        m3 = wifi / "qcn9224" / "m3.bin"
        if not (amss.is_file() and m3.is_file()):
            die("amss_dualmac.bin or m3.bin is missing in qcn9224/")
        head = CONTAINER_HEADER
        if args.template:
            tpl = parse_container(args.template)
            head = {i: tpl[i] for i in (IE_TIMESTAMP, IE_FEATURES) if i in tpl}
        items = sorted(head.items())
        items += [(IE_M3, m3.read_bytes()), (IE_AMSS_DUALMAC, amss.read_bytes())]
        qdir.mkdir(parents=True, exist_ok=True)
        (qdir / "firmware-2.bin").write_bytes(build_container(items))

    print(f"{n} Q6 files -> {q6dir}")
    print(f"QCN9224 container -> {qdir / 'firmware-2.bin'}")
    got = overlay_hash(files)
    print(f"overlay sha256 {got}")
    want = RELEASES[known]["overlay"] if known else None
    if want and got != want:
        warn(f"the overlay differs from the pinned result of {known}. A tool changed or a --template was used.")
    elif want:
        print(f"overlay matches the pinned {known} result")
    print("The files/ overlay is ignored by git. Build as usual, the full image gets these files.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def region(p):
        p.add_argument("-r", "--region", default=DEFAULT_REGION,
                       help="TP-Link site code (default %(default)s)")

    p = sub.add_parser("list", help="list the firmware versions of a site")
    region(p)
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("fetch", help="download a firmware zip into dl/be550v2-blobs/")
    region(p)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--latest", action="store_true", help="newest version of the site (not pinned)")
    g.add_argument("-n", "--number", type=int, help="number from 'list'")
    g.add_argument("-m", "--match", help="text that fits exactly one entry, for example 1.3.3")
    p.add_argument("--version", choices=sorted(RELEASES),
                   help="pinned release to download (default %s, no scraping)" % DEFAULT_VERSION)
    p.set_defaults(fn=cmd_fetch)

    p = sub.add_parser("prepare", help="build the files/ overlay (default: the pinned 1.3.3 release)")
    p.add_argument("source", nargs="?", help="manual mode: a firmware zip or .bin you downloaded yourself")
    p.add_argument("--version", choices=sorted(RELEASES),
                   help="pinned release to use or to compare a manual file with (default %s)" % DEFAULT_VERSION)
    p.add_argument("--decrypt", help="path of tplink_decrypt")
    p.add_argument("--template", help="ath12k firmware-2.bin to take the timestamp and feature entries from (default: built-in constants)")
    p.add_argument("--files", help="overlay directory (default: files/ in the tree)")
    p.set_defaults(fn=cmd_prepare)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
