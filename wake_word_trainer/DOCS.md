# OLAF – Wake Word Trainer

## Contents
1. [Requirements](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#1-requirements)
2. [Install the add-on](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#2-install-the-add-on)
3. [Choose your wake word](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#3-choose-your-wake-word)
4. [Record your voice](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#4-record-your-voice)
5. [Train](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#5-train)
6. [Read the test results](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#6-read-the-test-results)
7. [Put the model on the Voice PE](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#7-put-the-model-on-the-voice-pe)
8. [Tuning](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#8-tuning)
9. [Troubleshooting](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#9-troubleshooting)
10. [Back to the factory wake word, clean-up](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#10-back-to-the-factory-wake-word-clean-up)

## 1. Requirements
* **Home Assistant OS or Supervised** on **x86-64** (NUC, mini PC, VM). Add-ons need the Supervisor;
  a Raspberry Pi is not supported (too slow for training).
* **~30 GB free disk.** The training data (~7 GB download) is downloaded and unpacked once to
  `/share/wake_word_trainer/cache` and reused for every next training.
* **Time:** first run = download (depends on your internet) + ~35 min training on a 16-thread NUC.
  Every next training ~35 min. Home Assistant keeps running, it may just be a bit slower.
* **ESPHome add-on** (ESPHome Device Builder) – to put the model on the Voice PE.
* Everything runs **locally**. Your recordings never leave your Home Assistant; only public training data and
  Piper voices are downloaded.

## 2. Install the add-on
1. Click the **Add repository** button at the top of this page, or in Home Assistant go to
   *Settings → Add-ons → Add-on store → ⋮ (top right) → Repositories*, paste
   `https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word` and click **Add**.
2. Refresh the add-on store (⋮ → *Check for updates*), find **OLAF – Wake Word Trainer** and click **Install**.
   Building the add-on takes a few minutes (it installs TensorFlow).
3. Click **Start**, enable **Show in sidebar** and open it (*Open web UI* or the sidebar item *Wake Word Trainer*).

## 3. Choose your wake word
1. **Wake word** – type it the way it should appear in Home Assistant, e.g. `Hey Olaf`.
2. **Language of the voices** – the language your family speaks. The number tells you how many synthetic
   voices exist for it; more voices = more variety. English has the most.
3. Click **▶ Listen to a synthetic sample** (first time it downloads a voice, a few seconds). Click it several
   times – each time a random voice and speed.
4. If the synthetic voice pronounces it wrong, fill in **How to pronounce it** with a phonetic spelling, e.g.
   `hey oh-laf`. You can give several spellings separated by `;` – all of them are used. The *Wake word* field
   stays the display name.

**Good wake words** have 3–4 syllables and distinct sounds (*Hey Olaf*, *Okay Jarvis*). Very short words (*Max*)
or common words you say all the time (*Hello*) cause false alarms.

## 4. Record your voice
This is the most important step – a model trained only on synthetic voices usually does **not** react to real
people.

**Where to record:** browsers only allow the microphone on HTTPS and not inside the Home Assistant frame, so the
add-on serves the same page on its own HTTPS port. The page shows **📱 Record on your phone or PC** with a link
`https://<home-assistant-ip>:8765/?t=…` (the same link is also in the add-on's **Log** tab). Open it on your
phone or PC – in the same network as Home Assistant.

The first time the browser warns about the certificate (it is self-signed, made by the add-on):
* **Chrome / Edge / Android:** *Advanced* → *Proceed to … (unsafe)*
* **Safari / iPhone:** *Show details* → *visit this website*
* **Firefox:** *Advanced* → *Accept the risk and continue*

Then allow the microphone. Keep the link private – it contains your access key.

**How to record:**
1. Click **● Record 10×**. The page counts *get ready … / say it now* ten times, 2 seconds each – say the wake
   word **once** in each window.
2. Repeat from **different places**: next to the Voice PE, across the room, from the door.
3. Vary the way you say it: normal, quiet, fast, slow, tired, from the sofa, while something is playing.
4. **Everyone who will use it** records too – children and other voices make a big difference
   (my wife: 0/10 detected before her recordings, 9/10 after).
5. Listen to a few (▶) and delete (🗑) failed ones: cut-off word, coughing, two words in one clip.

**How many:** minimum 10, better **20–50 per person**. The counter turns green at 20.

**Upload instead:** *⬆ Upload files* accepts any audio (phone voice memos, wav, mp3, m4a, ogg) – one wake word per
file, the add-on converts it and cuts silence.

**Optional – things it must NOT react to:** open *Optional: things it must NOT react to*, then record 30 s of
room sound (TV, radio, people talking) or upload longer files. The model learns to ignore them and they are
used to count false alarms after training.
⚠️ They must **not contain the wake word**. Voice PE / Assist debug recordings start with the wake word – don't
use those (I did in my first test and the model learned to ignore its own name).

## 5. Train
1. Optional *Detection settings* (can also be changed later, see [Tuning](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word#8-tuning)):
   * **Probability cutoff** (default 0.97) – higher = fewer false alarms, but harder to trigger.
   * **Sliding window** (default 5) – how many consecutive frames are averaged; higher = more stable.
2. Click **🚀 Train**. You can close the page – training runs in the add-on. The progress bar and *Log* show what
   is happening:
   * *download* – first run only (MIT room echoes, AudioSet noise, FMA music, microWakeWord speech/noise sets)
   * *voices / synth* – 2000 synthetic samples with all Piper voices of your language
   * *features* – mixing in noise, music and room echo; your recordings are repeated so they make ~30 % of the
     positive samples
   * *train* – 20 000 steps (the longest part)
   * *test* and *export*
3. Advanced (add-on *Configuration* tab): **training_steps** (default 20 000) and **synthetic_samples** (default
   2000). More is slower and not always better.

## 6. Read the test results
After training the page shows a table. 20 % of your recordings were **held out** – the model never saw them –
and are used to test it, together with your negative recordings:

| cutoff | detected (held-out) | false alarms (your negatives) |
|---|---|---|
| 0.90 | 4 / 4 | 2 |
| 0.97 | 4 / 4 | 0 |
| 0.99 | 3 / 4 | 0 |

*(example)* – pick the **highest cutoff that still detects (almost) everything**; here 0.97. With fewer than 10
recordings nothing is held out and only false alarms are shown. The log also shows microWakeWord's own test on
synthetic data (`frr` = missed, `faph` = false accepts per hour).

## 7. Put the model on the Voice PE
The add-on saved two files: `/config/esphome/wake_words/<name>.tflite` and `<name>.json` (also downloadable
from the result card). Now the Voice PE has to be put under ESPHome control – **once**:

1. Open the **ESPHome** add-on. Your Voice PE shows up as *Discovered* → click **Take control** and confirm.
   ESPHome creates a YAML file (e.g. `home-assistant-voice-xxxxxx.yaml`) based on the official firmware package.
2. If Home Assistant then shows a notification that the ESPHome device needs a new **encryption key**, open it
   and paste the key from the new YAML (`api: encryption: key:`).
3. In ESPHome click **Edit** on the Voice PE and add at the end (the result card in the add-on shows these lines
   with your name):
   ```yaml
   micro_wake_word:
     models:
       - model: wake_words/hey_olaf.json
         id: hey_olaf
   ```
   The path is relative to the `/config/esphome/` folder, where the add-on already put the files. The official
   wake words (Okay Nabu, Hey Jarvis …) stay available – yours is added to the list.
   A complete example: [`esphome/voice-pe-custom-wake-word.yaml`](https://github.com/Olaf-laboratory/home-assistant-voice-pe-custom-wake-word/blob/main/esphome/voice-pe-custom-wake-word.yaml).
4. **Save → Install → Wirelessly.** The first compilation takes **10–20 minutes**, next ones a few minutes.
5. In Home Assistant: *Settings → Devices & services → ESPHome → your Voice PE* → **Wake word** (configuration
   section) → choose yours. Or *Settings → Voice assistants*, the Voice PE device.
6. Say it. 🎉

⚠️ From now on **don't install the factory firmware updates** offered for the Voice PE – they would replace your
model. Update through ESPHome (change the version at the end of the `github://…home-assistant-voice.yaml@…` line
and install).

## 8. Tuning
| Problem | What to do |
|---|---|
| Doesn't react to someone | Let that person record 20–50× and train again. |
| Reacts only when close | Record from across the room / with background noise, train again. |
| Wakes up from TV / talking | Record or upload that TV / talking as negatives, train again; or raise the cutoff. |
| Wakes up from similar words | Raise the cutoff (0.97 → 0.99) or the sliding window (5 → 7). |

**Changing the cutoff without training:** edit `/config/esphome/wake_words/<name>.json`
(`"probability_cutoff": 0.97`, `"sliding_window_size": 5`) and install the Voice PE again in ESPHome.

Training again keeps your recordings and the downloaded data – only the model is replaced.

## 9. Troubleshooting
| Symptom | Cause / fix |
|---|---|
| Record button is greyed out | Microphone not available in the HA frame – use the 📱 link (HTTPS page). |
| HTTPS page doesn't open | Phone not in the same network, or port 8765 changed/blocked – see the add-on *Network* section. |
| *Forbidden – open the page from Home Assistant* | The link without its key – copy the full link from the page or the add-on Log. |
| Download fails | Internet / Hugging Face temporarily down – just click Train again; finished downloads are kept. |
| Training stops with an error | Open *Log* on the page (or the add-on Log tab). Common: disk full – free space and train again. |
| *Cannot read this audio file* | Unsupported/corrupted file – try a wav or a different recording app. |
| My word isn't in the Wake word list | The ESPHome install failed or the YAML lines are missing – check the ESPHome log; the `model:` path must point to the `.json`. |
| Device doesn't boot / model fails to load | Rare – raise `"tensor_arena_size"` in the `.json` (e.g. 60000) and install again. |

## 10. Back to the factory wake word, clean-up
* **Use a factory word again:** just choose *Okay Nabu* (or another official one) in the Wake word setting.
* **Remove your model:** delete the `micro_wake_word:` lines from the YAML and install.
* **Completely factory firmware:** use the official Voice PE web installer (USB-C cable to a PC) – after that
  the device updates through Home Assistant again.
* **Free the disk space:** delete the folder `/share/wake_word_trainer/cache` (e.g. via the Samba or File
  editor add-on). Your recordings are in `/share/wake_word_trainer/project`, models in
  `/config/esphome/wake_words`.
* **Uninstall** the add-on in *Settings → Add-ons* (the data in `/share` stays until you delete it).

