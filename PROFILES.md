# Reviewed profiles (local only)

A version label alone does not identify a save's data. A local profile must
bind the actual original engine, exact ordered registration and effective
runtime catalog, including all loaded overrides. Capture from both actual
installations before updating or removing the source installation. Without
a trustworthy source capture, refuse migration. The preview does not yet
automate these captures; this document describes the inputs to review.

A JSON registry has format NEO_SAVE_CHAIN_V1, a current profile ID, profiles
and directed edges. Each profile contains:

- id: a unique simple label for one exact configuration
- sequence: an integer that increases across allowed edges
- base_version and nse_version (vanilla is the literal string vanilla)
- catalog: a local JSON path (relative to registry or absolute)
- catalog_sha256: exact file digest, lower-case hexadecimal
- getmods_sha256: exact ordered registration file digest
- known_save_sha256: optional list of specifically identified backup digests

An edge has from, to, adapter, evidence (local JSON path) and evidence_sha256.
The reviewed-747-748-v1 adapter requires a 7.4.7 source and 7.4.8 target.
A direct vanilla-initial or vanilla-early adapter requires its exact reviewed
source fingerprint, actual map arrays, and actual baseline saves; see
neo_vanilla_port.py. The edge adapter names are
reviewed-vanilla-initial-748-v1 and reviewed-vanilla-early-748-v1 and require
source_map, target_map, source_baseline, target_baseline paths. Early
migration additionally requires a weather_baseline path with a reviewed
same-time target save. Catalog and map evidence must be independently
verified by the reviewer; hashes bind reviewed inputs, not their provenance.

A local catalog JSON has items rows [namespace, local ID, runtime ID, name,
description], recipes rows [namespace, local ID, runtime ID, name], and
catalogs entries for m_aConditions, m_aEncounters, m_aEncounterTriggers,
m_aCreatures, m_aAttackModes, m_aHexTypes, m_dictFactions, each containing
definitions (runtime ID to label) and owners (authored namespace to
local ID to runtime ID). Preserve actual engine ID bases and load order.
Duplicate registrations may be meaningful; do not collapse them by name.

Each reviewed pair manifest for reviewed-747-748-v1 contains these fields:
format NEO_SAVE_PORT_REVIEW_V1, source_schema NSE747, target_schema NSE748,
source_catalog_sha256, target_catalog_sha256, source_getmods_sha256,
target_getmods_sha256, source_map_rows_sha256, target_map_rows_sha256,
source_load_order_verified, target_load_order_verified, map_identity_verified.
The latter three must be true only after independent review of real data.
The map hashes must match for this adapter; changed static attack/faction/hex
catalogs refuse. Optional headlines bind source/target rows and template
identities and the real headline count. Optional reviewed_renames contain
literal source/target item rows; reviewed_numeric_identities require
source/target rows, owner records, and identical authored-row hashes.

A trusted source binding JSON has format NEO_SAVE_SOURCE_BINDING_V1,
save_sha256, profile_id, catalog_sha256 and getmods_sha256. Use this only if
the original snapshot and catalog association is verified, not because
the version or IDs seem plausible. The tool checks consistency, not
cryptographic signatures or external evidence of provenance.

Inspect tests/test_synthetic.py for a complete, runnable synthetic registry
and evidence example. Do not copy its fictional hashes or IDs into a real
profile. Private real catalog data, map files, source saves and reports
should stay local.

