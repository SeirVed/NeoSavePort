# NeoSavePort v0.2.0 — stock beta

Offline save migration and diagnostics for NEO Scavenger. The Windows x64
package has a simple folder/EXE-picker app; no Python install is needed.

## Windows quick start

1. Close the game. Make a separate copy of nsSGv1.sol outside Flash
   SharedObjects, and keep the original and old installation safe.
2. Extract the complete Windows ZIP into its own folder. Keep the _internal
   directory alongside NeoSavePort.exe. Run NeoSavePort.exe.
3. Select the original game folder or EXE, and the new stock NSE 7.4.8
   folder or EXE. Detection compares the decoded executable movie, ordered
   registered mods, and the loaded XML data fingerprints. It does not run
   the selected executable. Renamed projector wrappers can be recognized.
4. Select the **backup** save and confirm it came from the detected stock
   source. If the old installation is already gone, you may explicitly
   select **Stock vanilla 1.15** or **Stock NSE 7.4.7** instead, but that
   original installation is not independently verified. A save's embedded
   base game version does not reliably identify NSE.
5. Preview (no writes). If it passes, Convert Backup Copy to a new filename.
   A local migration report is written alongside the output. Test the
   migrated copy in the new game; retain the original.

**Stock beta.** Source stock NSE 7.4.7 -> reviewed stock NSE 7.4.8 is now
automatic for supported references. A progressed stock 747 fixture was
converted, resumed and resaved in the actual target engine. Vanilla 1.15
directly to stock 748 is available for conservative early-game cases
(no NPC/faction/non-default combat state, up to 24 game hours, reviewed
item/recipe/condition/trigger IDs). Fresh and controlled one-hour vanilla
fixtures were converted, resumed and resaved. A longer progressed vanilla
playthrough is not yet fully reviewed. All unsupported or ambiguous saved
references, changed active terrain, unknown data and mod combinations refuse.
Even a successful Resume is not universal compatibility proof.

Extra registered mods, edited XML, unknown executable builds and NSE test
versions are intentionally not treated as the reviewed stock profiles.
The engine may still be recognized while the data is classified as
unreviewed. There is no automatic guess that an unknown profile is stock.
A version string in a save cannot identify the old NSE version. The original
and migrated save must be separate, and existing output is never overwritten.

## Optional compatibility issue report

On refusal, choose Compatibility Report. Privacy checkboxes control whether
the exact preview includes relative mod registration labels/order,
version/catalog digests, or unresolved numeric IDs. Unchecked by default.
No save attachment/hash, full paths, account details, credentials, or raw
exception text are posted. Copy the preview or explicitly submit to this
repository using your installed and authenticated GitHub CLI. The account
that creates the issue will be visible as its author. No automatic upload
or network access is enabled unless you explicitly submit.

## What's bundled

Only original tool code and data-only reviewed numeric ID mapping tables,
exact stock installation fingerprints, and initial trigger/recipe/weather
baseline values. No original game executable, mod asset, complete game
catalog, map file, player save, or private configuration is distributed.
The map is read from the player's verified target installation when needed.
The Windows ZIP includes Python/Tk runtime components and their notices;
the app is unsigned, so Windows may display its usual downloaded-app prompt.

## Command-line/source use

Python 3.10+ (standard library; Tkinter optional). For diagnostics:

    python neo_save_inspect.py "C:\Backups\nsSGv1.sol"
    python neo_stock_migrate.py --detect "C:\Games\NEO Scavenger\NEOScavenger.exe"

For reviewed stock conversion:

    python neo_stock_migrate.py --source "C:\Backups\nsSGv1.sol" --source-install "C:\OldGame" --target-install "C:\NewGame" --attest-source --dry-run

Replace --dry-run with --output "C:\Backups\ported.sol" for a separate copy.
Optional --report sets a separate new JSON report path. If old stock install
is unavailable, use --source-profile vanilla or --source-profile stock747
instead of --source-install; --attest-source is still required.

The 0.1 reviewed registry chain remains available for advanced profiles,
custom mod combinations and future transitions. See [PROFILES.md](PROFILES.md).
Automatic arbitrary mod catalog capture is not provided yet. Unknown cases
need actual source/target catalog review.

Run synthetic tests:

    python -B -m unittest discover -s tests -v

To build the portable Windows GUI from source, use PyInstaller 6.16.0 in a
separate environment:

    python -m PyInstaller --noconfirm --clean --windowed --onedir --name NeoSavePort --add-data "stock_profiles.json;." neo_stock_app.py

The stock mapping table contains functional numeric identities and digests
derived from actual engine capture, not the original catalog text. It
covers verified matching rows and reviewed identity changes such as the
stock 747/748 hospital gown rename and sleeping/Saginaw condition aliases.
Removed card conditions and changed/unmapped encounter references are refused.

Unofficial independent tool for NEO Scavenger and Chiko's NEO Scavenger
Extended. Only use your own legitimate copy and backup saves.

