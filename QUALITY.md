# Integration quality review — 0.4.0

Release target: [Home Assistant Marketplace](https://contributors.home-assistant.io/marketplace/guides/integrations/).
Use all applicable [quality rules through Platinum](https://contributors.home-assistant.io/core/quality-scale/rules/)
as an engineering benchmark. This is a self-assessment. Core inclusion, Core
repository registration and an official rating are outside the release criteria.
Home Assistant [selects new built-in integrations by invitation](https://contributors.home-assistant.io/blog/2026/12/01/new-integrations-go-to-the-marketplace/).

## Bronze

- Implemented: `appropriate-polling`, `common-modules`, `config-flow`,
  `config-flow-test-coverage`, `dependency-transparency`, `docs-high-level-description`,
  `docs-installation-instructions`, `docs-removal-instructions`, `entity-event-setup`,
  `entity-unique-id`, `has-entity-name`, `runtime-data`.
- No custom actions, conditions or triggers: `action-setup`, `docs-actions`,
  `docs-conditions`, `docs-triggers`.
- `unique-config-entry`: Home Assistant's entry match check rejects duplicate
  endpoints. Port checks also resolve known aliases. There is no per-unit
  identity across different adapters.
- `test-before-configure`: explicit consent and a valid power reply are required
  for initial configuration and reconfiguration.
- `brands`: local icon and light/dark logos with high-resolution variants.
- `test-before-setup`: open and close the adapter without sending a command.
  A device inquiry could reveal a blanked image.

## Silver

- Implemented: `action-exceptions`, `config-entry-unloading`,
  `docs-configuration-parameters`, `docs-installation-parameters`,
  `entity-unavailable`, `log-when-unavailable`, `parallel-updates`, `test-coverage`.
  The local suite measures lines and branches, including the config flow.
- No credentials: `reauthentication-flow`.
- `integration-owner`: @rvk in the manifest.

## Gold

- Implemented: `devices`, `diagnostics`, `docs-data-update`, `docs-examples`,
  `docs-known-limitations`, `docs-supported-devices`, `docs-supported-functions`,
  `docs-troubleshooting`, `docs-use-cases`, `entity-category`, `entity-device-class`,
  `entity-translations`, `exception-translations`, `icon-translations`,
  `reconfiguration-flow`.
- Proposed exceptions: `discovery`, `discovery-update-info` (adapter identity
  cannot identify the projector); `dynamic-devices`, `stale-devices` (one
  manually configured device per entry).
- `entity-disabled-by-default`: the timestamp and status explain stale readings;
  automatic updates are opt-in. `repair-issues`: report a deleted proxy and
  clear the issue after reconfiguration. Temporary outages use setup retries.

## Platinum

- `async-dependency`: serialx uses asynchronous streams.
- `inject-websession`: no HTTP client.
- `strict-typing`: strict mypy covers the integration locally and in the
  repository workflow. The serialx dependency ships `py.typed`.

## Marketplace release checks

- Confirm public repository details and check the GitHub results of the
  hassfest and HACS workflows. Verify the release tag matches the manifest version and test
  installation and updates through Marketplace before catalog submission.
- PT-AT6000E: manual installation, connection test, power, input and picture
  reads verified on hardware. Two standby queries returned off. Marketplace
  installation and PT-AE8000U hardware behavior remain unverified.
