# pin

Stop a jailbroken PS5 from updating its firmware.

## Requirements

- Python 3.8+ on your computer (no packages needed)
- The console jailbroken, with the **shsrv** payload loaded (port 2323)
- The PS5's IP address: Settings > Network > Connection Status

## Usage

Run these from the repo root. Replace `192.168.1.42` with your PS5's IP.

```bash
# Preview, changes nothing
python3 pin/ps5-fw-pin.py --host 192.168.1.42 --dry-run

# Pin (default mode is --floor)
python3 pin/ps5-fw-pin.py --host 192.168.1.42

# Also block the update servers in the console's hosts file (see --full below)
python3 pin/ps5-fw-pin.py --host 192.168.1.42 --full

# shsrv on a different port
python3 pin/ps5-fw-pin.py --host 192.168.1.42 --port 2324
```

## The two modes

### `--floor` (default)

1. Reads the firmware version from a version file or, failing that, from
   `sysctl kern.version`. If it's 14.x, stops without changing anything.
2. Deletes any downloaded update waiting in `/update/PS5UPDATE.PUP`.
3. Checks `/update` is clean and fails loudly if it isn't, or if `/update`
   can't be listed at all.

Pair it with one console setting, done once:

Settings > System > System Software and Updates > Automatic Downloads >
System Software and Apps > **Off**

With nothing downloaded and auto-downloads off, the console can't install an
update on its own. The most you'll see is a prompt, which you dismiss with ✕.

### `--full`: block the update servers in the console's hosts file

Does everything `--floor` does, then points every PS5 firmware update server
at `127.0.0.1` in the console's hosts file: 39 lines, one per
`<f|d|h><region>01.ps5.update.playstation.net`. A hosts file has no
wildcards, so each server is listed. The original is backed up next to it as
`hosts.fwpin.bak` first.

It needs both:

- **A hosts file the shell can write**: `/dev/nfs/etc/hosts`, which the
  **kstuff app** or a recent **etaHEN** (kfs) exposes, or `/etc/hosts`.
- **A shell with `printf` and `>>`**, which the busybox shsrv has.

Not every setup has them. On firmware 13.60 with etaHEN and kstuff, shsrv is
the builtins shell: there is no `/etc`, no `/dev/nfs` and no `printf`. `--full`
then stops after the floor steps and says so.

Whether the console's network stack reads the hosts file hasn't been confirmed
on hardware yet. For a block you can verify, and one that needs no jailbreak,
use the [DNS block](../README.md#make-the-update-button-fail).

## Undo the pin

When your exploit supports the newer firmware and you want to update:

```bash
python3 pin/ps5-fw-unpin.py --host 192.168.1.42
```

This restores `/etc/hosts` from the backup if `--full` was used. Then turn
Automatic Downloads back on in Settings. `--floor` doesn't leave anything
behind on the console, so the setting is the only thing to undo.

## What this doesn't do

- It doesn't touch your games, saves, or the jailbreak.
- It can't help once a real install has started. It stops the console from
  getting that far.
- It runs once. If the console downloads a new update later (for example
  because auto-downloads got turned back on), run it again.

## Files

| File | What it does |
|---|---|
| `ps5-fw-pin.py` | Pin: `--floor` or `--full`, plus `--dry-run` |
| `ps5-fw-unpin.py` | Undo `--full`: restore `/etc/hosts` from the backup |
| `ps5shell.py` | Small client for the shsrv shell (busybox or builtins), used by both scripts |

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests run the scripts against an in-memory fake of both shsrv shells
([`tests/fake_shell.py`](../tests/fake_shell.py)). The builtins shell's
output was recorded from a console on 13.60. No PS5 is needed.
