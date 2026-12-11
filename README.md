# Music Light Sync

A **prototype Home Assistant add-on** that receives FM radio through an existing RTL-TCP server, analyzes the audio in real time, and can send beat-reactive whole-device colors to Govee lights using their local LAN API.

> **Early development:** tested with automated Python checks only. Live Govee control, add-on installation, and container runtime have not yet been verified. Use on a trusted LAN. The app never turns lighting on automatically.

## Installation

1. In Home Assistant go to **Settings > Apps > App Store > ⋮ > Repositories**.
2. Add `https://github.com/ibasebcast/music-light-sync`.
3. Install **Music Light Sync**.
4. Set **SDR host** to your RTL-TCP server address, **port** to 1234, **frequency** to a known broadcast FM station, and **lights** to a list of LAN-enabled Govee device IP addresses.
5. Start the app and open its sidebar entry.
6. Verify the receiver is **streaming**, then explicitly click **Enable lights**.

RTL-TCP accepts only one controlling client at a time. Close SDR++ or other SDR clients before starting Music Light Sync. There is no need to reboot Home Assistant.

## Configuration

```yaml
sdr_host: 10.0.0.246
sdr_port: 1234
frequency_mhz: 104.3
lights:
  - 10.0.0.50
  - 10.0.0.51
```

The addresses above are examples. Find the actual IP addresses of your Govee devices, ensure your specific models and firmware support **Govee LAN Control**, and enable LAN Control in the Govee app. Home Assistant being able to see a Govee light does **not** guarantee its local UDP protocol is available. Devices may not support whole-device LAN color changes.

## Current features

- RTL-TCP client, tuner frequency updates, reconnects and connection status.
- WFM demodulation to PCM in memory, FFT-based bass/mid/treble and simple beat detection.
- Home Assistant ingress dashboard for frequency, sensitivity, palette, and opt-in lighting.
- Christmas/winter whole-device color palettes sent over Govee local UDP.
- Configured device count and silence protection. No recordings or cloud audio services.
- Safe startup: lights remain disabled until enabled manually.

## Limitations

- This is **not** a sequenced, per-song or per-LED synchronized show. It reacts to whatever radio audio is received.
- No device auto-discovery, individual segments, scheduling, user-configurable latency compensation, microphone, or analog audio input yet.
- Stop disables further color commands; it does not restore prior lighting scenes.
- Radio reception and actual LAN Govee behavior must be verified on your hardware.
- RTL-TCP sends unencrypted raw samples, so keep TCP port 1234 on a trusted local network.
- The dashboard intentionally binds only inside the add-on container and is exposed through authenticated Home Assistant ingress, not a public host port.

## Architecture

```text
FM transmitter/broadcast -> RTL-SDR -> RTL-TCP :1234
                                      |
                               Music Light Sync
                           WFM audio -> FFT -> beats
                                      |
                          local UDP/4003 -> Govee lights
```

## Development

```bash
python -m pip install -r music_light_sync/requirements.txt pytest
python -m pytest -q
docker build -t music-light-sync ./music_light_sync
```

License: MIT. Contributions and hardware test reports welcome.

## v0.2.0
Adds multicast discovery, manual device selection, persistent settings, spectrum display, approximate BPM, three effects and adjustable output rate. Host networking is used for multicast; HTTP requests are restricted to the Supervisor ingress proxy. Device restoration, latency compensation and per-device effects remain pending. Brightness scales RGB values rather than issuing a separate brightness command.

## v0.3.0
Import RGB-capable Home Assistant light entities via Supervisor API instead of competing for UDP 4002. Select and save entities in the dashboard. Direct UDP remains available by manual IP. Avoid selecting the same physical light through both methods. HA commands are asynchronous and limited to one outstanding request. State restoration and per-device timing remain pending.

## v0.4.0 experimental segments
Configure a private LAN IP and 1–24 zones, then test each numbered zone while sync is stopped and the light is on. Uses undocumented ptReal masked RGB frames; H705A compatibility is unverified. No acknowledgments or automatic fallback on ignored packets; clear segment IP to revert. Do not select the same physical light through HA. Test changes colors and does not restore prior scenes.

## v0.4.1
Fix missing segments.py in Docker image; package all top-level Python modules and smoke-test the actual built image in CI.

## v0.5.0
Adds twelve segment animations, speed adjustment, and an ingress-only live mono FM monitor with US de-emphasis and volume control. Audio is held briefly in memory, not recorded; listening shares the existing SDR receiver. Browser playback requires a user click. New effects and browser playback require live verification.

## v0.6.0
Optional instrument-reactive segment routing with six activity estimates, per-route sensitivity, RGB color, enable and segment range. Classic effects remain default. These are spectral/transient estimates, not separated stems; guitar and vocals overlap. Whole-device lights retain classic control. Save mode to switch without deleting routes.
