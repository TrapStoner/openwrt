# OpenWrt for the TP-Link Archer BE550 v2

<a href="https://ko-fi.com/astrodxni"><img src="https://storage.ko-fi.com/cdn/kofi6.png?v=6" height="36" alt="Buy Me a Coffee at ko-fi.com"></a>

**Tri-band Wi-Fi 7 with MLO on all three bands, 2.5G on every port, a working LED bar,
and no TP-Link cloud.** This is a full OpenWrt port for the **Archer BE550 v2**, and you
can install it from the stock web UI.

> **This branch (`be550-v2-full`) is a complete, buildable OpenWrt tree.**
> Clone it, fetch the Wi-Fi firmware with one script, build, flash.
> There are no pre-built images, because they would contain TP-Link's proprietary firmware.

<sub>**Target** `qualcommbe/ipq53xx` · **Kernel** 6.18 · **Base** OpenWrt `main` [`f5545b5f38`](https://github.com/openwrt/openwrt/commit/f5545b5f381cb9498fc3da8f0a44c3f43e33e0c0) (2026-12-24)</sub>

> [!WARNING]
> **Unofficial community port, not affiliated with or supported by TP-Link or the OpenWrt
> project. Provided as-is, with no warranty of any kind.** Flashing can brick the router and
> may void its warranty. Everything here was tested on **one EU unit**. **Back up your flash**:
> `0:ART` holds the radio calibration and `tp_data` the factory MAC address of your unit, and
> nobody else has a copy.

> [!IMPORTANT]
> **Hardware v2 only.** Check the label. The v1 is a different router with a different SoC,
> see [#25470](https://github.com/openwrt/openwrt/pull/25470) for that one.

**Contents:** [Hardware](#hardware) · [Status](#status) · [Building](#building) ·
[Flashing](#flashing) · [First steps](#first-steps) · [Upgrading](#upgrading) ·
[Back to stock](#back-to-stock) · [Recovery](#recovery)

## Hardware

| Block | Detail |
|---|---|
| SoC | Qualcomm IPQ5322 (IPQ5332 family), 4× Cortex-A53 |
| Memory | 1 GiB RAM, 128 MiB SPI-NAND with two firmware slots |
| Wi-Fi 2.4 GHz | on-SoC radio, ath12k over AHB |
| Wi-Fi 5 / 6 GHz | QCN9224, ath12k over PCIe |
| LAN | Realtek RTL8372, 4× 2.5G, 10G link to the SoC, out-of-tree DSA driver |
| WAN | Realtek RTL8221B, 2.5G |
| USB | 1× USB 3.0 |
| Extras | 36-LED bar, buttons for reset, WPS, Wi-Fi and LEDs |

## Status

| Subsystem | State |
|---|---|
| Install from the stock web UI | working, tested on stock 1.2.2 |
| `sysupgrade` between the two slots, also from LuCI | working in both directions |
| 2.5G WAN and four 2.5G LAN ports | working |
| Wi-Fi on 2.4, 5 and 6 GHz | working with the [TP-Link firmware](#2-get-the-wi-fi-firmware) |
| MLO across 2.4, 5 and 6 GHz | working |
| USB 3.0 and USB 2.0 | working, writing to a disk is untested |
| LED bar and all four buttons | working |
| WPS | the button starts a session, pairing a client is untested |
| Factory MAC address and Wi-Fi country | read from `tp_data` |

### Known issues

- **5 and 6 GHz use different MAC addresses than stock.** They are derived from the 2.4 GHz one.
- **`No reg rules available` and a kernel warning at boot.** Harmless, the radios come up.
- **802.11r does not work together with MLO.** Leave it off on an MLO network.
- The Wi-Fi, switch and Ethernet code comes from the Flint 3 port. Its
  [known issues](https://github.com/perceival/openwrt-flint3#known-issues) are worth a read too.

## Building

You need a Linux environment with the usual
[OpenWrt build dependencies](https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem),
plus `cmake`, `unzip`, `squashfs-tools` and
[`ubi_reader`](https://github.com/onekey-sec/ubi_reader) (`uv tool install ubi_reader`).

### 1. Get the source

```sh
git clone -b be550-v2-full https://github.com/TrapStoner/openwrt.git openwrt-be550-v2
cd openwrt-be550-v2
./scripts/feeds update -a
./scripts/feeds install -a
```

Run all further build commands from this directory.

### 2. Get the Wi-Fi firmware

> [!IMPORTANT]
> **Do not skip this step. Without these files the image has no Wi-Fi at all.**

The TrustZone of this router rejects the generic 2.4 GHz firmware, and MLO needs the same firmware
build on both Wi-Fi chips. Both therefore run TP-Link's own files. The script downloads a stock
release from TP-Link, checks its hash, unpacks it and puts the files into the git-ignored `files/`
directory, which the build copies into the image.

```sh
# the decryption tool, needed once
git clone https://github.com/sidhantgoel/tplink_decrypt.git ../tplink_decrypt
cmake -S ../tplink_decrypt -B ../tplink_decrypt/build
cmake --build ../tplink_decrypt/build

# download stock 1.3.3 and fill files/
./scripts/be550v2-blobs.py prepare --decrypt ../tplink_decrypt/build/tplink_decrypt
```

It worked if the output contains `overlay matches the pinned 1.3.3 result`.

<details>
<summary><b>All commands and options of <code>be550v2-blobs.py</code></b></summary>

| Command | What it does |
|---|---|
| `prepare` | downloads stock 1.3.3 if it is not there yet, and fills `files/` |
| `prepare FILE` | does the same with a stock `.zip` or `.bin` that you downloaded yourself |
| `fetch` | only downloads a stock release, to `dl/be550v2-blobs/` |
| `list` | lists the v2 firmware on a TP-Link site |

| Option | Used with | Description |
|---|---|---|
| `--decrypt PATH` | `prepare` | path of the `tplink_decrypt` program. You can set `TPLINK_DECRYPT` in the environment instead |
| `--version VERSION` | `prepare`, `fetch` | release with a known hash, `1.3.1` or `1.3.3` (default). With `prepare FILE` it is the release your file is compared with |
| `--files DIR` | `prepare` | write to another directory than `files/` |
| `--template FILE` | `prepare` | take two header fields of the QCN9224 firmware from another `firmware-2.bin`. Not needed normally |
| `-r`, `--region CODE` | `list`, `fetch` | TP-Link site to look at, for example `uk` (default), `de` or `ca`. `fetch` uses it only with the three options below |
| `--latest` | `fetch` | newest release on the site |
| `-n`, `--number N` | `fetch` | entry number from `list` |
| `-m`, `--match TEXT` | `fetch` | the one entry that contains this text, for example `1.3.3` |
| `-h`, `--help` | all | built-in help |

Releases picked with `--latest`, `--number` or `--match` are not checked against a known hash. To use
one, run `prepare` with the downloaded file. A hash that does not match only prints a warning.

```sh
# example: pick stock 1.3.3 from the list of the UK site
./scripts/be550v2-blobs.py list -r uk
./scripts/be550v2-blobs.py fetch -r uk -m 1.3.3
./scripts/be550v2-blobs.py prepare "dl/be550v2-blobs/Archer BE550_V2_260623.zip" \
    --decrypt ../tplink_decrypt/build/tplink_decrypt
```

</details>

- **Other releases:** `--version 1.3.1` also works. If the download fails, get the zip from TP-Link
  yourself and run `prepare <file.zip> --decrypt ...`.
- **Do not use anything older than 1.3.1.** That firmware does not start with this port, and some of
  those releases crash the kernel at boot.
- **Do not use 1.4.1 either.** Its firmware does not start on either Wi-Fi chip with this port, so the
  image has no Wi-Fi at all. Newer releases are untested.
- **The version your router runs now does not matter here.** The files go into the OpenWrt image.
- **Do not share the images you build.** They contain TP-Link's proprietary files.

### 3. Build

```sh
# also build the UBI image that the web UI install needs
sed -i '/tplink_archer-be550-v2$/,/^endef/ s/^\tIMAGES := .*/& factory.ubi/' \
    target/linux/qualcommbe/image/ipq53xx.mk

cat > .config <<'EOF'
CONFIG_TARGET_qualcommbe=y
CONFIG_TARGET_qualcommbe_ipq53xx=y
CONFIG_TARGET_qualcommbe_ipq53xx_DEVICE_tplink_archer-be550-v2=y
CONFIG_PACKAGE_luci=y
EOF
make defconfig
make menuconfig          # optional, to add your own packages
make -j"$(nproc)"
```

Run the `sed` line only once. `CONFIG_PACKAGE_luci=y` adds the web interface. Without it you only
get SSH.

The images are in `bin/targets/qualcommbe/ipq53xx/`, and their names start with
`openwrt-qualcommbe-ipq53xx-tplink_archer-be550-v2-`:

| File | Use |
|---|---|
| `squashfs-factory.ubi` | input for the stock web UI image, see [Option A](#option-a-stock-web-ui) |
| `squashfs-sysupgrade.bin` | upgrades, and the install over serial |
| `initramfs-uImage.itb` | runs from RAM and writes nothing, for the serial install and recovery |

## Flashing

The router has two firmware slots, `rootfs` (slot 0) and `rootfs_1` (slot 1). An install goes into
one slot, and the U-Boot variable `tp_boot_idx` selects which slot boots.

| | Option A: stock web UI | Option B: serial console |
|---|---|---|
| Open the case | no | yes |
| Extra hardware | none | 1.8 V UART adapter |
| Full backup before the first write | no, only afterwards | yes |

### Option A: stock web UI

**1. Wrap the image.** Stock accepts an unsigned image in TP-Link's `tplink2023` container. The
script for that comes from the BE550 v1 port. Copy the whole block. Its last line is only a `"`:

```sh
curl -fLo mkimage-2023.py https://raw.githubusercontent.com/openwrt/openwrt/d4b01739a3b8e01d94d577b10339b138013978b1/scripts/tplink-mkimage-2023.py

python3 mkimage-2023.py --create be550v2-web-ui.bin \
    --rootfs bin/targets/qualcommbe/ipq53xx/openwrt-qualcommbe-ipq53xx-tplink_archer-be550-v2-squashfs-factory.ubi \
    --support "SupportList:
{product_name:Archer BE550,product_ver:2.0.0,special_id:55530000}
{product_name:Archer BE550,product_ver:2.6.0,special_id:55530000}
{product_name:Archer BE550,product_ver:2.0.0,special_id:41530000}
{product_name:Archer BE550,product_ver:2.0.0,special_id:41550000}
{product_name:Archer BE550,product_ver:2.0.0,special_id:43410000}
{product_name:Archer BE550,product_ver:2.0.0,special_id:45550000}
{product_name:Archer BE550,product_ver:2.0.0,special_id:4A500000}
{product_name:Archer BE550,product_ver:2.0.0,special_id:4B520000}
{product_name:Archer BE550,product_ver:2.0.0,special_id:53470000}
{product_name:Archer BE9300,product_ver:2.0.0,special_id:55530000}
"
```

**2. Upload it.** Connect the PC to a LAN port, open the stock web UI, go to the firmware upgrade
page and choose `be550v2-web-ui.bin` as a local file. Stock writes it to the slot it is not running
from, selects that slot and reboots.

**3. Log in.** Let the PC get a new address over DHCP, then open `http://192.168.1.1`.
User `root`, no password.

**4. Make a backup now.** Stock is still in the other slot, and **the next `sysupgrade` overwrites
it**. See [Backup](#backup).

> [!NOTE]
> This was tested three times on stock **1.2.2**. Stock 1.3.3 and 1.4.1 are untested. If OpenWrt
> does not boot after the install, you need the serial console to get back.

### Option B: serial console

The UART header is **JP1**, 115200 8N1:

| Pin 1 | Pin 2 | Pin 3 | Pin 4 |
|---|---|---|---|
| TX (from the router) | RX (to the router) | GND | VCC, **do not connect** |

> [!CAUTION]
> - The UART is **1.8 V**. Use a 1.8 V adapter or a level shifter. 3.3 V can damage the SoC.
> - **Never run these U-Boot commands:** `fuseipq`, `list_ipq5332_fuse`, `fuse_qcn9224`,
>   `secure_authenticate`, `exectzt`, `tzt`, `dpr_execute`, `test_mode`. They deal with fuses and
>   the TrustZone, and a blown fuse is permanent.
> - You shouldn't use `saveenv` or `nand scrub` either.

1. Give the PC the address `192.168.0.66/24`, connect it to a LAN port and run a TFTP server that
   serves `initramfs-uImage.itb`, renamed to `initramfs.itb`.
2. Power on, press a key to stop the autoboot, and start OpenWrt from RAM:

   ```
   setenv ipaddr 192.168.0.86
   setenv serverip 192.168.0.66
   tftpboot 0x46000000 initramfs.itb
   bootm 0x46000000
   ```

3. Set the PC back to DHCP. OpenWrt answers at `192.168.1.1`. Make a [backup](#backup).
   OpenWrt has not written anything to the flash so far.
4. On the PC, copy the image to the router and log in:

   ```sh
   scp -O bin/targets/qualcommbe/ipq53xx/openwrt-qualcommbe-ipq53xx-tplink_archer-be550-v2-squashfs-sysupgrade.bin \
       root@192.168.1.1:/tmp/sysupgrade.bin
   ssh root@192.168.1.1
   ```

   Then check the image and install it:

   ```console
   root@OpenWrt:~# sysupgrade -T /tmp/sysupgrade.bin && sysupgrade -n /tmp/sysupgrade.bin
   ```

   An install from RAM always writes `rootfs_1`, whichever slot stock runs from. If you have
   updated stock before, your current stock may be in `rootfs_1` and an older one in `rootfs`. The
   install then replaces the current one. `fw_printenv tp_boot_idx` prints `tp_boot_idx=1` in that
   case, so make the [backup](#backup) first.

### Backup

Save a copy of the whole flash (17 partitions, about 128 MiB) with these commands **on the PC**.
Nothing on the router is changed.

```sh
mkdir be550v2-backup && cd be550v2-backup
ssh root@192.168.1.1 'cat /proc/mtd' > mtd.txt
for i in $(seq 0 16); do
    ssh root@192.168.1.1 "cat /dev/mtd${i}ro" > "mtd$i.bin"
done
sha256sum mtd*.bin > SHA256SUMS
```

Compare the file sizes with `mtd.txt` and keep a copy on a second machine. **`mtd10` (`0:ART`) and
`mtd14` (`tp_data`) are the ones you can never download again.** They hold data that
identifies your unit.

## First steps

Log in with `ssh root@192.168.1.1` and set a password with `passwd`. Wi-Fi is off until you turn it
on. You can set up each band in LuCI as usual, or create one MLO network over all three bands in the
router's shell (`root@OpenWrt:~#`):

```sh
uci set wireless.radio0.disabled=0      # 2.4 GHz
uci set wireless.radio1.disabled=0      # 5 GHz
uci set wireless.radio2.disabled=0      # 6 GHz

uci set wireless.mld0=wifi-iface
uci add_list wireless.mld0.device=radio0
uci add_list wireless.mld0.device=radio1
uci add_list wireless.mld0.device=radio2
uci set wireless.mld0.mode=ap
uci set wireless.mld0.network=lan
uci set wireless.mld0.ssid='MyNetwork'
uci set wireless.mld0.encryption=sae
uci set wireless.mld0.key='change-this-password'
uci set wireless.mld0.mlo=1
uci commit wireless
wifi reload
```

`iw dev` should then show `ap-mld0` with three links. Clients pick their own links, so two of three
is normal. The country comes from the factory data. If you change it, set the same one on **all
three** radios, or the access points may not start.

**The LED bar:**

| Bar | Meaning |
|---|---|
| all on | internet and Wi-Fi are up |
| breathing | internet is up, Wi-Fi is off |
| exclamation mark | Wi-Fi is up, no internet |
| breathing exclamation mark | no internet, no Wi-Fi |
| 10 LEDs at the top blink | WPS is active |

Too bright at night? Press the LED button to turn them off **OR** run:

```sh
uci set ledbar.main.enabled=0      # 1 turns it on again
uci commit ledbar
/etc/init.d/ledbar reload
```

## Upgrading

Update the tree, build again and install `squashfs-sysupgrade.bin` in LuCI or with
`sysupgrade /tmp/sysupgrade.bin`. The files in `files/` stay in place, so the firmware step is not
needed again.

Every upgrade goes to the slot that is **not** running, and `tp_boot_idx` changes only after the
write is complete. The previous version stays in the other slot until the next upgrade.

> [!WARNING]
> After an initial web UI install, the other slot is stock. **Your first `sysupgrade` replaces it.**

## Back to stock

First look up which slot is running, in the router's shell:

```sh
grep -o 'ubi.mtd=[^ ]*' /proc/cmdline
```

<details>
<summary><b>The other slot still has stock</b></summary>

This is the case after the first install, as long as you have not run `sysupgrade` since. Select the
other slot:

```sh
# if it printed ubi.mtd=rootfs_1
fw_setenv tp_boot_idx 0 && reboot

# if it printed ubi.mtd=rootfs
fw_setenv tp_boot_idx 1 && reboot
```

The same commands switch between two OpenWrt versions.

</details>

<details>
<summary><b>No slot has stock anymore</b></summary>

Write a stock image to the slot that is not running, then select it. OpenWrt stays in the running
slot.

> [!WARNING]
> **Nobody has tried this on a router yet.** The image was only checked on a PC. Have a serial
> console ready, so that you can switch back to OpenWrt if stock does not boot.

**1. Get the stock image, on the PC.** Run this in the build directory. It uses the stock 1.3.3
download and `tplink_decrypt` from [step 2 of the build](#2-get-the-wi-fi-firmware):

```sh
./scripts/be550v2-blobs.py fetch
unzip -p "dl/be550v2-blobs/Archer BE550_V2_260623.zip" '*.bin' > stock.bin
../tplink_decrypt/build/tplink_decrypt stock.bin stock.dec
python3 -c "d = open('stock.dec', 'rb').read(); open('stock.ubi', 'wb').write(d[d.index(b'UBI#'):])"
scp -O stock.ubi root@192.168.1.1:/tmp/stock.ubi
```

You can also use your own [backup](#backup) as `stock.ubi`. Take `mtd12.bin` if stock was in `rootfs`
at that time, or `mtd13.bin` if it was in `rootfs_1`.

**2. Check the slot numbers, on the router.** `mtd12` must be `rootfs` and `mtd13` must be
`rootfs_1`. Stop if they are not:

```sh
grep rootfs /proc/mtd
```

**3. Write the image and reboot, on the router.** This erases the slot that is not running. Run only
the line that fits your running slot:

```sh
# if ubi.mtd=rootfs_1 is running
ubiformat /dev/mtd12 -y -f /tmp/stock.ubi && fw_setenv tp_boot_idx 0 && reboot

# if ubi.mtd=rootfs is running
ubiformat /dev/mtd13 -y -f /tmp/stock.ubi && fw_setenv tp_boot_idx 1 && reboot
```

</details>

## Recovery

From least to most invasive:

1. **Wrong settings, but it boots:** `firstboot -y && reboot` over SSH resets everything.
2. **It does not boot, but the other slot is good:** connect the serial console, stop the autoboot
   and select the other slot (`0` or `1`) for one boot. This saves nothing:

   ```
   setenv tp_boot_idx 0
   bootipq
   ```

   If the other slot holds OpenWrt, make it permanent there with `fw_setenv tp_boot_idx 0`.
3. **Neither slot boots:** start the initramfs from RAM as in
   [Option B](#option-b-serial-console) and run `sysupgrade -n` again.

OpenWrt can write only the two firmware slots and the small partition that holds `tp_boot_idx`.
The bootloader, the calibration and the factory data are read-only, so U-Boot and the serial console
should always be there to help. U-Boot also has a TP-Link recovery web server, which is untested.

## Upstream

A reduced version of this port is submitted to OpenWrt as
[#28115](https://github.com/openwrt/openwrt/pull/28115), on top of the IPQ53xx subtarget in
[#23161](https://github.com/openwrt/openwrt/pull/23161).

It is not reduced by choice. The missing parts depend on things that are not mine to decide:

- **The switch driver and some ath12k patches** are other people's work and are not in OpenWrt yet.
  Whether and in what form they get in is up to their authors and the OpenWrt maintainers.
- **The Wi-Fi firmware** belongs to TP-Link and Qualcomm, so it is a question of licensing.

I would love to archive this fork one day and see full support for the device upstream. Until then,
this is the place to get everything working.

Reports are welcome, especially from other regions and stock versions. Please include the stock
version, the region and the output of `dmesg`, and remove MAC addresses first.

## Credits

- [perceival's Flint 3 port](https://github.com/perceival/openwrt-flint3) and its contributors, the
  tree this branch builds on.
- [JiaY-shi](https://github.com/JiaY-shi/openwrt) for the IPQ5332 Wi-Fi and RTL837x foundation.
- Patrick Lawler for the LED bar driver and service, from the
  [BE550 v1 port](https://github.com/openwrt/openwrt/pull/25470).
- Sidhant Goel for [`tplink_decrypt`](https://github.com/sidhantgoel/tplink_decrypt) and the
  `tplink2023` image script.

## License

OpenWrt is licensed under GPL-2.0.
