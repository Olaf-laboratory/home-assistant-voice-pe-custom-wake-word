## Install
1. Click the button above (or *Settings → Add-ons → Add-on store → ⋮ → Repositories* and add
   `https://github.com/HonzaZerak/home-assistant-voice-pe-custom-wake-word`).
2. Install **OLAF Laboratory – Wake Word Trainer**, start it, open it from the sidebar.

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

