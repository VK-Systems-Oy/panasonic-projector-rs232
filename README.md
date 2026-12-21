# Panasonic Projector RS-232

Read power, selected input and picture mode from a Panasonic home cinema
projector in Home Assistant. This custom integration works locally through
a dedicated serial adapter or a named ESPHome serial proxy.

**Any query can cancel BLANK and reveal the projected image.** Automatic
updates are off by default. Saving or changing settings requires a one-time
connection test. Home Assistant restarts and entry reloads do not repeat it.

## Compatibility

| Model | Protocol reference | Validation |
| --- | --- | --- |
| PT-AT6000E | [TQBJ0467, pp. 102–105](https://www.projectorcentral.com/pdf/projector_manual_7160.pdf) | Hardware and simulation |
| PT-AE8000U | [TQBJ0466-1, pp. 102–105](https://eu.connect.panasonic.com/sites/default/files/media/document/2020-08/ae8000u_manual_en.pdf) | Manual and simulation |

The PT-AT6000E was tested through an ESPHome serial proxy. It reported power,
input and picture mode while on, and replied `000` to two standby queries
after cooling. The PT-AE8000U has not been tested on hardware. Both manuals specify
the same framing, timing and reply codes for the three queries used here.
The model selection identifies the device in Home Assistant.

Other Panasonic models require separate review. For example, the
[PT-VZ580 manual](https://ap.connect.panasonic.com/sites/default/files/media/document/2024-04/vz580_manual_en_2.pdf)
describes projector IDs and a 500 ms inter-command delay. Its
[command table](https://ap.connect.panasonic.com/sites/default/files/media/document/2024-04/vz580_command_2.pdf)
also assigns different input and picture codes. It is outside this version's scope.

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open Panasonic Projector RS-232 in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=VK-Systems-Oy&repository=panasonic-projector-rs232&category=integration)

Use the link to add this repository to **Settings → Marketplace** and install
the integration. Follow any restart prompt. For manual testing, copy
`custom_components/panasonic_projector/` into your configuration directory's
`custom_components/` folder and restart Home Assistant. Use one installation
method at a time.
<!-- ha-marketplace:exclude-end -->

## Setup

Requires Home Assistant Core 2026.12.2 or newer.

1. Connect an RS-232 adapter to the projector's female DE-9 serial connector.
   The projector transmits on pin 2, receives on pin 3 and uses ground on pin 5.
   Use a straight-through cable with a standard PC DTE port. Check TX/RX direction
   for other adapters. Never connect a TTL UART directly.
2. Make the adapter available to Home Assistant. For a proxy, configure the
   ESPHome integration first. Dedicate one port to each projector.
3. Open **Settings → Devices & services → Add integration** and search for
   **Panasonic Projector RS-232**. Choose the model and serial port, decide
   whether to enable periodic reads and check the wiring confirmation.
4. With the projector on for at least 10 seconds and the image safe to show,
   approve the test and submit. The test sends one `QPW` power inquiry.
   Either `000` or `001` verifies communication. Standby may prevent a reply.
   Failed tests leave settings unchanged. Check the connection and approve
   a new attempt after at least 11 seconds. Consent is never saved.
5. Press **Read status** to populate the sensors. Check the input and picture
   mode against the projector. The connection test cannot identify the model.

Use **Reconfigure** on the integration entry to change these settings.
Any named ESPHome serial proxy port exposed through Home Assistant can be
selected. Supported local Linux paths resolve to `/dev/tty` followed by
`USB`, `ACM`, `AMA`, `S`, `AP`, `XRUSB` or `THS` and a number.
Prefer a persistent `/dev/serial/by-id/` link when available.
Port conflict checks cover common Home Assistant entry fields. External
programs, aliases and other configuration formats can escape detection.

## Entities and updates

| Entity | Meaning |
| --- | --- |
| Read status | Button that starts one query sequence |
| Power | Binary sensor; only an explicit `000` reply means off |
| Input | Selected connector, such as HDMI 1; signal presence is unknown |
| Picture mode | Selected picture preset, such as Rec. 709 |
| Query status | Diagnostic result of the latest query, including errors and expiry |
| Reading time | Timestamp of the power reply for the current snapshot; retained on expiry |

The integration opens the port at 9600 baud, 8N1, without flow control.
At startup it opens and closes the adapter without sending a command.
An unreachable adapter triggers a Home Assistant setup retry.
During a status read,
it sends `QPW` and, for an on reply, `QIN` and `QPM` in sequence. It waits
for each reply before continuing and closes the port after each sequence.
It sends no control commands. Optional polling waits 30 seconds between
reads. Snapshots expire after 60 seconds; press the button for a fresh reading.

Missing values are unknown before the first read and after normal expiry.
A failed query makes missing measurements unavailable. Earlier valid replies
from the same sequence remain visible until expiry. A partial read reports
an error on the button. Standby can suppress all replies, so silence alone
cannot establish power state. Cooling and lamp warm-up are not distinguished.

### Example

Add **Read status**, **Power** and **Input** to a dashboard to check the
selected connector before troubleshooting a source. To refresh from a script,
use the standard button action with your actual entity ID:

```yaml
action: button.press
target:
  entity_id: button.panasonic_pt_at6000e_read_status
```

Use ordinary state triggers and conditions with the sensors. The integration
defines no custom actions, triggers or conditions.

## Troubleshooting

- **No response:** check standby and lamp startup. Wait at least 11 seconds
  after a failure before retrying. Each reply has a two-second timeout.
- **Connection error:** check adapter access, the proxy connection and port
  ownership. Reconfigure if the adapter path or port name changed.
- **Deleted ESPHome proxy:** follow **Settings → System → Repairs** to add
  the proxy again and select the new serial port.
- **Invalid reply:** check model, cable direction, serial settings and other
  applications sharing the port. Diagnostics include transport type, polling
  and query status only.
- **BLANK turns off:** disable periodic reads and avoid queries while blanked.

## Removal

Delete the entries in **Settings → Devices & services**. Remove the integration
in **Settings → Marketplace** and follow the restart prompt. For a manual
installation, delete `custom_components/panasonic_projector` and restart.

## Development

In a Python 3.14 virtual environment, run:

```sh
python -m pip install -r requirements-dev.txt
ruff check .
ruff format --check .
mypy custom_components
coverage run test_projector.py
coverage report -m
```

Tests use simulated serial responses and a temporary Home Assistant instance.
See [QUALITY.md](QUALITY.md) for the release assessment.
