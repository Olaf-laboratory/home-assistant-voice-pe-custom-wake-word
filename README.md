<img src="docs/olaf-logo.png" width="96" align="right" alt="OLAF">

# OLAF – Wake Word Trainer

**Your own wake word for Home Assistant Voice PE.**

[![Open your Home Assistant instance and show the add add-on repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FOlaf-laboratory%2Fhome-assistant-voice-pe-custom-wake-word)

A Home Assistant **add-on** that trains a [microWakeWord](https://github.com/kahrendt/microWakeWord) model for
the **Home Assistant Voice PE** (or any ESPHome `micro_wake_word` device) – in **any language Piper speaks**, with
**your own voice**. No Colab, no Python, no command line:

1. **Type the wake word** and pick the language – listen to a synthetic sample.
2. **Record your voice** in the browser (10 recordings per click) – everyone in the family, 20–50× each.
3. Click **Train** – the add-on downloads the data, generates thousands of synthetic samples, mixes in your
   recordings, trains and tests the model.
4. The model lands in `/config/esphome/wake_words/` – add 4 lines to the Voice PE YAML and install.

![How it works](docs/flow.png)

## Why your own recordings
I trained a Czech wake word for my Voice PE. A model from synthetic voices only (the usual Colab way) did
**not react to my real voice at all**. Adding my own recordings fixed it; adding 40 recordings of my wife made it
work for her too, with **no false alarms** from TV and normal talking. Synthetic voices alone are not enough –
that's why recording is built into this add-on.

## Install
1. Click the button above (or *Settings → Add-ons → Add-on store → ⋮ → Repositories* and add
   `https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word`).
2. Install **OLAF – Wake Word Trainer**, start it, open it from the sidebar.

Requirements: **x86-64** Home Assistant (NUC, mini PC, VM) and ~**30 GB** free disk – the training data
(~7 GB download) is downloaded and unpacked once to `/share/wake_word_trainer/cache` (delete the folder to free
the space). Training runs on the CPU: about **35 min** on my 16-thread NUC (plus the download the first time).
A Raspberry Pi is not supported.

## Recording – microphone in the browser
Browsers allow the microphone only on HTTPS and not inside the Home Assistant frame. The add-on therefore also
serves the same page on **`https://<home-assistant-ip>:8765`** (self-signed certificate – accept the warning once).
The page shows you the link with a private access token. Or just **upload** recordings from your phone (any format).

Tips: say the word once per recording, from different places in the room, normally / quietly / quickly; listen to
a few and delete bad ones. Optionally record or upload **TV and normal talking** – the model learns to ignore it
and the add-on counts false alarms on it after training. ⚠️ Negative recordings must **not contain the wake
word** – e.g. Assist / Voice PE debug recordings start with it. I made exactly this mistake in my first test run:
the model was taught to ignore its own wake word.

## Put the model on the Voice PE
1. ESPHome add-on → your Voice PE → **Take control** (once).
2. Add to its YAML (the add-on shows the exact lines) and **Install**:
   ```yaml
   micro_wake_word:
     models:
       - model: wake_words/hey_olaf.json
         id: hey_olaf
   ```
   A complete example is in [`esphome/voice-pe-custom-wake-word.yaml`](esphome/voice-pe-custom-wake-word.yaml).
3. *Settings → Voice assistants → your Voice PE → Wake word* → choose your word.

⚠️ After taking control, **don't install the factory firmware updates** offered for the Voice PE – they would
replace your model. Update through ESPHome (bump the package version in the YAML).

## Results and tuning
After training the add-on tests the model on recordings it **never saw** (20 % of yours are held out) and on your
negative recordings, for cutoffs 0.90 / 0.95 / 0.97 / 0.99. Pick the highest cutoff that still detects you well.
Too many false alarms → record more TV/talking and train again. Doesn't react to someone → let them record and
train again.

## Tested
End-to-end on my Home Assistant (Intel NUC, 16 threads), Czech wake word **„Hej Olafe“**, only **10 own
recordings**: download → 2000 synthetic Piper samples → training 20 000 steps → export → test, about
**35 minutes** of training. Compared with the model I had trained by hand before (running on my Voice PE for
two months):

| | hand-made model | trained by this add-on |
|---|---|---|
| my real recordings detected (cutoff 0.97) | 9 / 10 | 9 / 10 (both held-out ones ✔) |
| activations in 35 min of real talking to the assistant* | 13 | **3** |
| 20 similar-sounding Czech phrases („Ahoj Olgo“, „Hele, Oldo“ …) | 0 | 1 |

\* recordings of commands spoken to the assistant – they sometimes contain the name itself, so this is a
comparison, not a clean false-alarm rate.

Recordings in this test were **uploaded** (existing files); recording with the browser microphone is built in but
not yet tried by a real user.

Version **0.1** – it works, but more testing (other languages, other voices) is welcome. Issues and feedback
appreciated.

## Credits / licenses
* [microWakeWord](https://github.com/kahrendt/microWakeWord) (Kevin Ahrendt) – training framework.
* [Piper](https://github.com/OHF-Voice/piper1-gpl) voices – synthetic samples.
* Training data downloaded by the add-on (MIT RIRs, AudioSet, FMA, microWakeWord negative sets) has mixed
  licenses – **models you train are for personal, non-commercial use** (same note as the official notebook).

## More projects by OLAF

* [bosch-oven-dbus-esphome](https://github.com/Olaf-laboratory/bosch-oven-dbus-esphome) – Bosch Serie 8 oven without Home Connect – BSH D-Bus 2 decoded
* [samsung-washer-ww90ta-esphome](https://github.com/Olaf-laboratory/samsung-washer-ww90ta-esphome) – Samsung WW90TA washer – panel line sniffer
* [aeg-dryer-macs-esphome](https://github.com/Olaf-laboratory/aeg-dryer-macs-esphome) – AEG/Electrolux condenser dryer – MACS bus
* [viessmann-vitodens-opentherm-esphome](https://github.com/Olaf-laboratory/viessmann-vitodens-opentherm-esphome) – Viessmann Vitodens 111-W boiler – OpenTherm control (DIYLESS shield)
* [gas-meter-pulse-counter-esphome](https://github.com/Olaf-laboratory/gas-meter-pulse-counter-esphome) – Gas meter pulse counter, reading stored in flash
* [grundfos-upm3-pwm-monitor-esphome](https://github.com/Olaf-laboratory/grundfos-upm3-pwm-monitor-esphome) – Grundfos UPM3 circulation pump monitor (PWM feedback)
* [tigo-taptap-usr-dr134-home-assistant](https://github.com/Olaf-laboratory/tigo-taptap-usr-dr134-home-assistant) – Tigo optimizers without cloud – USR-DR134 + TapTap
* [acer-projector-rs232-esphome](https://github.com/Olaf-laboratory/acer-projector-rs232-esphome) – Acer projector – RS232 control & lamp hours
* [wattrouter-eco-usb-reader](https://github.com/Olaf-laboratory/wattrouter-eco-usb-reader) – WATTrouter ECO – USB read-only reader
* [electricity-meter-dlms-esphome](https://github.com/Olaf-laboratory/electricity-meter-dlms-esphome) – Smart electricity meter EG.D (DLMS RS485, RJ-12)
* [solax-ev-charger-solar-home-assistant](https://github.com/Olaf-laboratory/solax-ev-charger-solar-home-assistant) – SolaX X3-HAC EV charger – smart solar & off-peak charging (blueprints)
* [tapo-c200-unbrick-uart-recovery](https://github.com/Olaf-laboratory/tapo-c200-unbrick-uart-recovery) – Tapo C200 v1 unbrick – UART console + hidden Ethernet recovery

## Author

**OLAF** – ☕ [ko-fi.com/honza26255](https://ko-fi.com/honza26255)

## License

MIT – see [LICENSE](LICENSE).
