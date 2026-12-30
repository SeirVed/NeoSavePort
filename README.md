# NeoSavePort v0.1.0 (developer preview)

An offline NEO Scavenger save migration and diagnostics utility. This is a
**developer preview**, not a one-click universal converter. It never writes
to the original save or the live Flash SharedObjects slot.

## What works today

| Route | Verification |
| --- | --- |
| NSE 7.4.7 -> 7.4.8, reviewed personal profile | Full migrated save, 231 references, runtime load verified |
| Changed registration order -> 7.4.8 | Actual engine catalogs, reordered mod fixture, runtime load verified |
| Vanilla 1.15 -> stock NSE 7.4.8 | Controlled new and one-hour saves, runtime load and resave verified |
| Vanilla 1.15 -> reviewed personal NSE 7.4.8 | Same two controlled cases, runtime load and resave verified |
| Arbitrary older/late-game/modded save | Not yet verified; requires its own source and target profiles |

The tests of the actual game used private local installations and saves.
These are **not** included in this repository. The included regression tests
use entirely synthetic data. There is currently no bundled universal profile
database or automatic game-runtime catalog exporter. Do not assume a save is
supported merely because its filename or base version looks familiar.

## Quick local inspection

Requirements: Python 3.10+; standard library only. Tkinter is optional for
the compatibility report dialog. GitHub CLI is optional for posting an issue.

1. Close the game and copy its save to a normal backup folder outside
   SharedObjects.
2. Open a terminal in NeoSavePort's source folder:

       python neo_save_inspect.py "C:\Backups\nsSGv1.sol"

   Optional: include your ordered mod registration file:

       python neo_save_inspect.py "C:\Backups\nsSGv1.sol" --getmods "C:\Games\NEO Scavenger\getmods.php"

   This prints local diagnostic information. It does not upload or edit
   anything. The save fingerprint is local only. Vanilla and NSE saves can
   contain the same base-engine version field; that field alone cannot
   identify the NSE version.

3. To optionally open a public issue preview for an unknown profile:

       python neo_save_inspect.py "C:\Backups\nsSGv1.sol" --getmods "C:\Games\NEO Scavenger\getmods.php" --ticket-ui

   The preview has three unchecked-by-default privacy checkboxes: mod
   names/order, version/catalog fingerprints, and unresolved numeric IDs.
   No saved game or save hash, character/account fields, absolute paths,
   raw exception logs or credentials are included. Custom mod labels may
   identify your installed modifications; inspect the preview first.
   The Submit button asks for explicit confirmation before using your own
   authenticated GitHub CLI to create a public issue. Your GitHub account
   will be visible as the author. No token is bundled and no automatic
   network send is enabled.

## Migration (reviewed profiles only)

With a trustworthy local registry and both actual runtime catalogs:

       python neo_save_chain.py --registry reviewed-chain.json --source "C:\Backups\nsSGv1.sol" --inspect
       python neo_save_chain.py --registry reviewed-chain.json --source "C:\Backups\nsSGv1.sol" --dry-run
       python neo_save_chain.py --registry reviewed-chain.json --source "C:\Backups\nsSGv1.sol" --output "C:\Backups\ported.sol" --report "C:\Backups\port-audit.json"

Supply --target PROFILE_ID to select a reviewed destination other than the
registry's current profile (not necessarily the newest NSE release).
A trusted snapshot binding supplied through --binding may identify a save
not listed by SHA-256, but it must represent the save's actual original
installation, not an inferred mod list. Optionally compare the actual
--source-getmods and --target-getmods registration files to the reviewed
digests. Unknown, ambiguous, unsupported, and incompatible profiles refuse
instead of guessing. Both source and destination must be outside the live
save slot, and the destination must not already exist. The tool never
installs or updates the game.

See [Profile format](PROFILES.md) for the local reviewed-evidence formats.
Future version migration edges are directed and verified step-by-step in
memory. A multi-hop route emits nothing if any step fails. New versions
require new reviewed catalog pairs and, where necessary, schema adapters.

### Current vanilla limits

Vanilla's recipe and terrain identities were not all stable: some old
recipe IDs were reused, map cells changed, and vanilla lacks weather data
that the NSE loader expects. The direct adapter handles a specifically
reviewed initial or controlled early-game save by rebasing default recipes,
preserving reviewed learned recipes and consumed encounter triggers, and
initializing missing weather from a same-time target baseline. It only
accepts explicitly reviewed save fingerprints for those adapters. General
mid/late-game vanilla saves, NPC/faction/combat and story history, arbitrary
mod combinations, and changed/unreviewed authored identities still need
their own testing and review. A successful load alone is not proof of
semantic compatibility.

## Testing

       python -B -m unittest discover -s tests -v

The test suite exercises synthetic ID migration, route chaining, failure
and ambiguity refusal, and privacy sanitization/mocked issue submission.
No game launch or network submission occurs during these tests.

## Attribution and scope

Unofficial independent tool for NEO Scavenger and Chiko's NEO Scavenger
Extended. It does not include game executables, game or mod assets, original
game catalogs, private player data, or copies of a game. Please use only
your own legitimate installation and backup copies. No affiliation with
Blue Bottle Games or the NSE author is implied.

