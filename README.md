# Panasonic Projector RS-232

Control a Panasonic home cinema projector in Home Assistant. Set power, select
an input, change picture settings or navigate menus. This integration works locally through
a dedicated serial adapter or a named ESPHome serial proxy.

**Any command can cancel BLANK and reveal the projected image.** Automatic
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
the same serial command tables. PT-AT6000E hardware checks included power
control, HDMI 1 and 2, picture mode, freeze, blanking, sleep timer, 3D Auto,
menu and back acknowledgments, extended status and gamma reads. Gamma writes,
lens movement and trigger outputs were not tested on hardware.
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
5. Press **Read status** to populate the player and picture mode. Check the input and picture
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
| Media player | Power and source: HDMI 1–3, Component, Computer, S-Video or Video. The source identifies the connector, not signal presence. Attributes: `query_status`, `last_read`, `polling_paused`. |
| Remote | Named keys and power. See below. |
| Picture mode | Normal, Dynamic, Rec. 709, D-Cinema, Cinema 1, Cinema 2 or Game |
| Freeze | Freeze or resume the image |
| Sleep timer | Off or 60–240 minutes in 30-minute steps |
| 3D input format | Auto, Native, Side by side or Top and bottom |
| Waveform monitor | Off, full scan or single line for Y/R/G/B. Disabled by default. |

The integration opens the port at 9600 baud, 8N1, without flow control.
At startup it opens and closes the adapter without sending a command.
An unreachable adapter triggers a Home Assistant setup retry.
During a status read,
it sends `QPW` and, for an on reply, `QIN` and `QPM` in sequence. It waits
for each reply before continuing and closes the port after each sequence.
Optional polling waits 30 seconds between
reads. Snapshots expire after 60 seconds; press the button for a fresh reading.

Missing values are unknown before the first read and after normal expiry.
A failed query leaves missing values unknown, keeping explicit power commands
available even if standby suppresses replies. Earlier valid replies
from the same sequence remain visible until expiry. A partial read reports
an error on the button. Standby can suppress all replies, so silence alone
cannot establish power state. Cooling and lamp warm-up are not distinguished.

### Controls and timing

Use `media_player.turn_on`, `media_player.turn_off` and `media_player.select_source`.
After power on, commands are blocked for 11 seconds. After power off, this
entry rejects power on for 85 seconds. These timers start when sending the
command and reset on entry reload. The projector also protects its lamp.
After acknowledged power changes a status check runs after 11 or 2 seconds,
respectively. If the startup check confirms power on but the input or picture
reply is missing or invalid, a single additional read runs 11 seconds later.
A newer reading or a BLANK pause cancels that check. Power remains unknown
until an actual reply. Use explicit on
or off when the state is unknown. A failed acknowledgment can mean that the
command ran but the reply was lost. Control commands are never repeated automatically.

Use `select.select_option` or `switch.turn_on` / `switch.turn_off` for settings.
Changes to input and settings are read back. The integration reserves the port
for three seconds after a freeze command and one second after a picture mode
command before verification. If the reported value
still differs, the integration checks once more one second later. A persistent
mismatch raises an error. Extended settings expire within 60 seconds.

`remote.send_command` accepts one key or a list: `menu`, `enter`, `back`,
`up`, `down`, `left`, `right`, `lens`, `default`, `function`, `blank`,
`picture`, `memory`, `aspect`, `picture_adjust`, `color_management`,
`viera_link`, `sub_menu`, `keystone`, `advanced`, `auto_setup`, `3d_settings`.
`default` can reset the selected setting. `lens` displays a test pattern.
`auto_setup` requires a compatible RGB signal. VIERA Link functions require
compatible equipment. Limit: 32 presses including repeats, 0–5 seconds
between keys, no hold. Send `blank` alone: this toggle pauses automatic reads
until the next manual command or reload. Leave polling off if you use the
physical remote for blanking. Allow at least three seconds between toggles.

### Projector actions

Target the projector **media player**. All reads support `response_variable`;
results are keyed by entity ID. `read_status` fails on incomplete replies.
It returns `power` (boolean), `source` and `picture_mode` (both null when off).
Set `extended: true` to also read `freeze` (On/Off), `sleep_timer`, `waveform`
and `format_3d` while on. BLANK is deliberately queried separately.

```yaml
- action: panasonic_projector.read_status
  target:
    entity_id: media_player.panasonic_pt_at6000e
  response_variable: projector
- condition: template
  value_template: "{{ projector.get('media_player.panasonic_pt_at6000e', {}).get('power') is true }}"
- action: media_player.select_source
  target:
    entity_id: media_player.panasonic_pt_at6000e
  data:
    source: HDMI 1
```

| Action in `panasonic_projector` | Parameters and behavior |
| --- | --- |
| `read_blank` | Returns `blank` as reported. The command itself may cancel blanking. |
| `load_lens_memory` | `slot`: 1–6. Moves the lens. |
| `set_trigger` | `output`: 1 or 2, `high`: boolean. Requires RS-232C command link. May move connected equipment. |
| `read_gamma` | `channel`: `input`, `y`, `red`, `green` or `blue`; `point`: 1–15. Returns `value`. |
| `set_gamma` | Same fields plus `value`: 1–99 for input or 0–255 for output. Record the original calibration first. |

Lens memory and trigger outputs have no documented status inquiry. Gamma
queries use the point suffix `=01` through `=15`; verify readback on your
firmware before adjusting calibration. No arbitrary serial payloads are accepted.

### Upgrading from 0.4

Replace references to the old power and input sensors with the player state
and its `source` attribute, and use the picture mode select. Query status
and reading time are now player attributes. For automation decisions use the
response from `read_status` as above. Update dependent dashboards and
automations before removing obsolete registry entries.

## Troubleshooting

- **Power on but no source:** the PT-AT6000E sometimes reported power before
  the input was ready at the 11-second check. Allow the second check to finish.
  A source finishing its HDMI handshake can still change the picture preset.
  Read status again once the signal is stable if the preset matters.
  If you turned on the projector externally, use **Read status** after warm-up.
  An incomplete `read_status` action raises an error.
- **Setting not confirmed:** rapid freeze changes and picture mode changes
  may take time. Allow a few seconds and check extended status before retrying.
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
