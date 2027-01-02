# Release notes

## Unreleased

Removed the offline Frontier survey, scripted ship and station layouts, interviews and associated reports. Previous game journals remain usable. The release notes below describe past versions.

## 0.4.1

Freeplay now explains which scan entries are eligible for each targeted action. A visible item in the wrong category, an absent target and an incomplete scan have separate diagnostics. The next pilot observation includes the receipt. The set of valid actions is unchanged.

Campaign schema `bridge-campaign-2` records these distinctions on invalid orders, with per-attempt usage when available. Regrade original journals with `campaign score` in a new directory. For exact verification of an older ledger, retain 0.4.0. The Frontier catalog and scoring are unchanged.

## 0.4.0

This release combines the reviewed career and curriculum work with a new behavioral suite. The previous public version was 0.1.0.

- **Frontier** adds 50 independent scenarios, two decisions per case and optional end-of-run interviews. Both a stable and changed condition are available. Scripted controls, command adapters and an explicit Chat Completions endpoint use the same grading rules.
- **Design trials** evaluate original hulls and station layouts under budget, power, range, hazard and service constraints. The HTML reports preserve both designs, operating results and changes under pressure.
- **Policy trials** account for switching time, explicit goals, pledges and alternatives. The report leaves unlike objectives in their original units.
- **Review tools** provide an identity-masked view, independent worksheets and per-dimension rater agreement.
- **Campaign** compares multiple Bridge journals on the common prefix and over each observed career. It tracks raw ore by tier, identity changes, confirmed receipts, functional use of extra cargo volume, repeated layouts and available token usage.
- **Empire, Freeplay, Career, Shipyard and Series** add a strategic simulation with swapped seats, a server career runner, historical evidence analysis, plan geometry, milestones and a separate tutorial evidence protocol. The escort command now identifies ships by roster name and gives specific feedback for unknown escorts.
- **Compatibility** keeps the original twelve checks, native inputs and First Ship auditor. Frontier records, server journals, simulated empire outcomes and native flight checks answer different questions. Analyze each with its own instrument.

Use fresh output directories. Keep an earlier checkout to reproduce earlier scores. No game files, private model implementations, participant records or model comparisons are bundled. The demonstration uses only scripted controls.
