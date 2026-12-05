# downgrade

**You can't downgrade a retail PS5.** It only installs firmware that is the
same as or newer than the one it runs. If your console updated past the last
firmware the jailbreak supports — **13.60**, as of December 2026 — nothing
gets you back: no firmware file, USB stick, or Safe Mode option does.

## Which firmware the jailbreak supports

Jailbreaks only work on specific firmware versions. For the PS5's current
public exploit (Relapse / etaHEN), as of December 2026:

| Firmware | Jailbreak |
|---|---|
| **7.00 – 13.60** | Works. This repo is tested on 13.60.007. |
| **14.00 and later** | Doesn't work. No public exploit (14.10 has a private one that isn't released). |

**13.60 is the last supported firmware.** Update from it and the jailbreak is
gone until the exploit is ported to 14.x — and you can't go back to 13.60 to
wait, because that's a downgrade.

## What happens if you try

A retail PS5 refuses an older `PS5UPDATE.PUP` through **Install Update from
USB Drive** or Safe Mode:

| Error | Meaning |
|---|---|
| `SU-101267-7` "Can't install the update file on your PS5" | The file is older than the installed firmware |
| `SU-101269-9` "Connect a USB drive that contains the latest system software update file" | Same refusal, or the console can't read the file |

If the file passes `python3 upgrade/ps5-fw-pup.py --verify PS5UPDATE.PUP --md5`
and the MD5 matches the mirror's checksum, the file isn't the problem. The
console is blocking the downgrade. Re-downloading, reformatting the stick or
trying another port won't change that.

Reports from people who tried 14.00 or 14.10 to 13.60 with verified files:
[#7](https://github.com/lvndry/ps5-firmware-pin/issues/7),
[#10](https://github.com/lvndry/ps5-firmware-pin/issues/10),
[#13](https://github.com/lvndry/ps5-firmware-pin/issues/13),
[#14](https://github.com/lvndry/ps5-firmware-pin/issues/14).

## What about the "Testkit" method?

It only works on dev hardware. Testkits and devkits (DFI-T1000AA,
DFI-D1000AA) are consoles Sony sells to game studios, and they have a Debug
Settings menu that installs any firmware. A retail console doesn't have that
menu. Earlier replies in this repo's issues pointed people to it, and that
advice was wrong.

## What you can do

- **Before an update: pin the firmware.** That's the only protection. See
  [pin/README.md](../pin/README.md) and turn off Automatic Downloads.
- **After an update: wait for the port.** The jailbreak comes back when
  someone ports the exploit to your firmware. Until then, don't update again:
  each update moves you further from a supported version. Turn off Automatic
  Downloads (Settings > System > System Software and Updates) and dismiss
  update prompts with ✕.
- **Going to a specific newer firmware works.** See
  [upgrade/README.md](../upgrade/README.md).

Your games and saves aren't affected either way.
