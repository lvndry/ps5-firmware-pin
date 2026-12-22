# ps5-firmware-pin

Keep a jailbroken PS5 on the firmware you want. A retail PS5 can't be
downgraded, so stopping the update before it installs is the only protection.

Tested on **firmware 13.60.007** with the **Relapse** jailbreak, etaHEN and kstuff.

## Why

A PS5 jailbreak only works on specific firmware versions. When Sony ships a new
one, the console downloads it in the background and eventually shows an update
screen. Install it and the jailbreak is gone until someone ports the exploit.

This repo has small Python scripts for that situation:

| You want to | Use | Details |
|---|---|---|
| Stop the console from updating | `pin/ps5-fw-pin.py` | [pin/README.md](pin/README.md) |
| Make the Update button fail, so you can't update by accident | A DNS block on your network | [below](#make-the-update-button-fail) |
| Move to a **specific** newer firmware (the Update button only offers the latest) | `upgrade/ps5-fw-pup.py` | [upgrade/README.md](upgrade/README.md) |
| Go back to an older firmware | Not possible on a retail PS5 | [downgrade/README.md](downgrade/README.md) |
| Allow updates again once the exploit supports them | `pin/ps5-fw-unpin.py` | [pin/README.md](pin/README.md#undo-the-pin) |

## Before you start

You need:

- **A computer with Python 3.8 or newer.** No packages to install. Check with
  `python3 --version`. On Windows, use `py` instead of `python3`.
- **This repo on that computer.** `git clone https://github.com/lvndry/ps5-firmware-pin`
  Run every command below from inside the `ps5-firmware-pin` folder.
- **The PS5 and the computer on the same network.**
- **Your PS5's IP address.** On the console: Settings > Network > Connection
  Status > View Connection Status > IPv4 Address. It looks like `192.168.1.42`.
  Every command below uses `192.168.1.42` as an example: replace it with yours.

The pin scripts also need the console **jailbroken right now, with the shsrv
payload loaded**. shsrv is the shell the scripts talk to, on port 2323.
Depending on your payloads it is either a busybox shell or a smaller shell of
its own builtins (type `help` in it to tell). The pin scripts work with both.
The firmware download script runs on your computer only and does not need the
jailbreak.

The scripts work the same on every PS5 model (original, Slim, Pro, disc or
Digital). What matters is the firmware version and whether your exploit
supports it.

## Stop the console from updating

1. Jailbreak the console and load the shsrv payload.
2. On the computer, preview what the script will do (it changes nothing):

   ```bash
   python3 pin/ps5-fw-pin.py --host 192.168.1.42 --dry-run
   ```

3. Run it for real:

   ```bash
   python3 pin/ps5-fw-pin.py --host 192.168.1.42
   ```

   It reads the firmware version, deletes any update the console already
   downloaded, and checks nothing is left waiting to install. It stops without
   changing anything if the console is on 14.x.

4. On the console, turn off automatic downloads (once):
   Settings > System > System Software and Updates > Automatic Downloads >
   System Software and Apps > **Off**.

That's it. If an update prompt still appears, press **✕** to dismiss it.

The pin stops the console from updating **on its own**. It doesn't stop you:
press Update in Settings and the console downloads the latest firmware and
installs it. To make that fail too, add the DNS block below.

## Make the Update button fail

The PS5 checks for and downloads firmware from these servers, one set per
region (`us`, `eu`, `jp`, `uk` and so on):

```
f<region>01.ps5.update.playstation.net   update list
d<region>01.ps5.update.playstation.net   firmware files
h<region>01.ps5.update.playstation.net   firmware files
```

Block everything under `ps5.update.playstation.net` on your network. Pressing
Update then can't reach Sony, so nothing downloads and nothing can install.
This needs no jailbreak, survives reboots and changes nothing on the console.

Pick one:

- **The exploit DNS, if your jailbreak uses one.** Relapse guides point the
  console at `45.56.67.85`. As of December 2026 it answers `0.0.0.0` for all
  39 PS5 update servers. Keep it as the console's Primary DNS and leave
  Secondary DNS empty, since a second, normal DNS would answer the update
  lookups. Someone you don't know runs this server: they see every lookup
  your console makes and can change what it blocks, so test it (below) before
  relying on it.
- **Pi-hole:** Domains > add a **regex deny** rule:
  `(^|\.)ps5\.update\.playstation\.net$`
- **AdGuard Home:** Filters > Custom filtering rules: `||ps5.update.playstation.net^`
- **Router running dnsmasq** (OpenWrt and others):
  `address=/ps5.update.playstation.net/0.0.0.0`

A DNS server only filters devices that use it. If your router doesn't hand it
out, set it on the console: Settings > Network > Settings > Set Up Internet
Connection > your network > Advanced Settings > DNS Settings > **Manual**,
then enter its IP. To see which DNS the console uses now: Settings > Network >
Connection Status > View Connection Status > Primary DNS.

A plain hosts file can't do this: it has no wildcards, so it needs every
server listed. The pin script's
[`--full` mode](pin/README.md#--full-block-the-update-servers-in-the-consoles-hosts-file)
does that, but only on setups with a writable hosts file.

**Check it works.** From a computer, ask the console's DNS server for an
update host. Replace `45.56.67.85` with the console's Primary DNS:

```bash
dig +short fus01.ps5.update.playstation.net @45.56.67.85
# Windows: nslookup fus01.ps5.update.playstation.net 45.56.67.85
```

`0.0.0.0` (or no answer) means it's blocked. Any other address means updates
get through. If the console ever offers a new version, the block isn't
working: press ✕, don't press Update.

**What it can't block.** Firmware from a USB stick or from Safe Mode never
goes online. Both need you to copy a firmware file to `PS5/UPDATE/` on a USB
drive yourself, so neither happens by accident.

The server list comes from the PlayStation zone in
[Al-Azif/dns-config-watchdog](https://github.com/Al-Azif/dns-config-watchdog/blob/main/zones.json),
which the PS4 and PS5 exploit hosts use.

## Is it safe?

**Yes.** The script deletes at most one update file and, in `--full` mode,
appends lines to a hosts file it backs up first. It never writes firmware,
never touches games or saves, and verifies every change before it reports.

**Can it brick the console?** No. Bricking needs a failed *install*, and this
script only stops one from starting. Its complete set of writes:

- `rm /update/PS5UPDATE.PUP` (if present)
- `cp /etc/hosts /etc/hosts.fwpin.bak` (once, `--full`)
- one `127.0.0.1` line per update server (39) appended to `/etc/hosts` (`--full`)

If it crashes or you lose power halfway, the worst state left is "a pending
update file exists" — the state you started from.

**Worst realistic case?** You accidentally confirm an update: the jailbreak
is gone until your exploit supports the new firmware, and there is no way back
on a retail console ([why](downgrade/README.md)). Console, games and saves are
untouched.

**Does `--full` or the DNS block affect online play?** No. Both block only
Sony's firmware update servers. Games, game patches and PSN use other servers.

**How do I undo it?** `python3 pin/ps5-fw-unpin.py --host 192.168.1.42`
restores the hosts backup. After a `--floor`-only pin there's nothing to undo.

**Still not sure?** Read the source: ~150 lines, no dependencies
([`ps5-fw-pin.py`](pin/ps5-fw-pin.py)), and `--dry-run` previews every change
before one is made.

## The one rule

**Never press confirm on an update screen.** Press ✕ to dismiss it. If you are
stuck on a screen that won't let you back out, hold the console's power button
for 10 seconds to turn it off.

## Already updated?

A retail PS5 refuses firmware older than the one it runs (errors
`SU-101267-7` and `SU-101269-9`), so there is no going back. As of December
2026 the public exploit (Relapse) supports up to **13.60** and not 14.x, so a
console that updated to 14.x stays there until the exploit is ported. The
"Testkit" method you may see mentioned only works on Sony's dev hardware. Your
options are to wait for the port and to avoid updating further in the meantime.
Details in [downgrade/README.md](downgrade/README.md).

## Troubleshooting

| You see | What it means |
|---|---|
| `error: the following arguments are required: --host` | Add `--host` followed by your PS5's IP address |
| `cannot reach shsrv at ...` | The console isn't jailbroken right now, shsrv isn't loaded, or the IP is wrong |
| `STOP: this console is on 14.x` | The console already updated. See [Already updated?](#already-updated) |
| `SU-101267-7` or `SU-101269-9` installing an older PUP | The console refuses older firmware. See [Already updated?](#already-updated) |
| `firmware: unknown` | The script couldn't read the version. Check it in Settings > System > System Software before trusting the result |
| `could not list /update, so a pending update can't be ruled out` | The shell couldn't read `/update`. Nothing was changed. Check that shsrv runs as root (`id` shows `euid=0`) |
| `this shell has no hosts file to edit` | `--full` can't run on your setup. `--floor` already ran. Use the [DNS block](#make-the-update-button-fail) |
| `writing ... failed: the mount is read-only or the shell has no printf` | Same: `--full` can't write here. Use the [DNS block](#make-the-update-button-fail) |
| `python3: command not found` | Install Python from python.org, or use `py` on Windows |

## Disclaimer

Use at your own risk. Modifying console firmware and running homebrew may void
your warranty and break Sony's terms of service. Not affiliated with Sony.

## License

[MIT](LICENSE)
