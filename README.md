# Termux OTP / SMS Server

A small HTTP server that runs inside [Termux](https://termux.dev/) on an Android phone and sends SMS via `termux-sms-send`. Designed for **local testing**: hit it from your laptop on the same Wi-Fi to fire OTPs from a spare SIM without touching the phone.

- `POST /send` — sends an SMS through a chosen SIM slot.
- `GET /inbox` — reads the last N inbox messages (for polling OTP replies).
- `GET /health` — unauthenticated liveness probe.

---

## Why not just install Termux:API from Play Store?

**You can't.** The Play Store builds of Termux and Termux:API have been unmaintained for years and refuse to talk to each other on modern Android. Use **F-Droid** or **GitHub releases** instead — and crucially, **both apps must come from the same source** (matching signatures), or the IPC between them silently fails.

| Source | Termux | Termux:API |
|---|---|---|
| F-Droid (easiest manual install) | [F-Droid](https://f-droid.org/packages/com.termux/) | [F-Droid](https://f-droid.org/packages/com.termux.api/) |
| GitHub releases (used in this guide) | [termux-app/releases](https://github.com/termux/termux-app/releases) | [termux-api/releases](https://github.com/termux/termux-api/releases) |
| Play Store | Outdated, do not use | Outdated, do not use |

If you have the Play Store versions installed, **uninstall them first** — Android will refuse to install the GitHub APKs over a different signature.

---

## Install the apps via `adb`

Tested on a Xiaomi/MIUI device, Android 12+, arm64. Adjust the APK arch if needed.

```sh
# 1. Connect over Wi-Fi (or USB)
adb connect 192.168.1.100:5555      # use your phone's LAN IP; skip on USB
adb devices                          # confirm "device" status

# 2. Grab the latest official APKs (GitHub releases)
mkdir -p /tmp/termux-apks && cd /tmp/termux-apks
curl -L --fail -o termux.apk \
  "https://github.com/termux/termux-app/releases/download/v0.118.3/termux-app_v0.118.3%2Bgithub-debug_arm64-v8a.apk"
curl -L --fail -o termux-api.apk \
  "https://github.com/termux/termux-api/releases/download/v0.53.0/termux-api-app_v0.53.0%2Bgithub.debug.apk"

# 3. Install
adb install termux.apk
adb install termux-api.apk
```

For other architectures use `armeabi-v7a`, `x86`, `x86_64`, or `universal` from the same release page.

### Push the project files

Termux's home dir isn't reachable from `adb` (not world-readable), so drop the project on shared storage and copy it in once Termux is up:

```sh
adb push ./Termux-OTP-Server /sdcard/Download/
```

---

## First-time Termux setup (on the phone)

`adb` cannot type into Termux's window — its terminal view sets `FLAG_SECURE`, so Android blocks input injection. You have to **long-press → paste** two lines manually. After that, the server runs on its own.

**1. Open Termux** — it runs a one-time bootstrap (~15s, "Installing…").

**2. Enable storage + external app control.** Long-press in the terminal → Paste → Enter:

```sh
mkdir -p ~/.termux && echo 'allow-external-apps=true' >> ~/.termux/termux.properties && termux-setup-storage
```

Tap **Allow** on the storage permission popup. `allow-external-apps=true` lets other apps (and adb via `am startservice`) drive Termux commands later if you want.

**3. Install dependencies, copy project, generate token, start server.** Paste:

```sh
yes | pkg update && \
yes | pkg install python termux-api openssl-tool && \
mkdir -p ~/sms && \
cp -r ~/storage/shared/Download/Termux-OTP-Server/. ~/sms/ && \
cd ~/sms && \
pip install -r requirements.txt && \
cp .env.example .env && \
sed -i "s/replace-me-with-a-long-random-string/$(openssl rand -hex 16)/" .env && \
chmod +x run.sh && \
grep ^SMS_TOKEN .env && \
./run.sh
```

When it prints `Listening on http://<phone-lan-ip>:8088 (LAN)` the server is up. Note the token from the `grep` line — that's the `X-Token` header your laptop will send.

**4. Grant the SMS permission.** The very first time you call `/send`, Termux:API will pop a permission prompt on the phone — tap **Allow**. To trigger it manually before the first call:

```sh
termux-sms-send -n +15551234567 -s 0 "permission probe"
```

If you miss the popup, grant it manually: **Android Settings → Apps → Termux:API → Permissions → SMS → Allow**.

---

## Picking the SIM (`slot`)

The `slot` field in the request body maps to the **physical SIM slot index**, not Android's `subscriptionId`:

| `slot` | Which SIM |
|---|---|
| `0` | SIM 1 |
| `1` | SIM 2 |

The default slot is set in `.env` via `SMS_DEFAULT_SLOT` (defaults to `1`, i.e. SIM 2). Override per request by including `"slot": 0` or `"slot": 1` in the JSON body.

If you're unsure which slot is which carrier, send a probe to a number you control:

```sh
termux-sms-send -n +15551234567 -s 0 "from slot 0"
termux-sms-send -n +15551234567 -s 1 "from slot 1"
```

---

## Example curls

Find the phone's LAN IP with `ifconfig wlan0` inside Termux (or check your router). The token lives in `~/sms/.env` on the phone — `grep ^SMS_TOKEN ~/sms/.env` reveals it.

```sh
PHONE=192.168.1.100                  # your phone's LAN IP
TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx   # from ~/sms/.env on the phone
```

### Health check (no auth)

```sh
curl -sS http://$PHONE:8088/health
# {"ok":true,"ts":1778917841}
```

### Send an OTP via SIM 2

```sh
curl -sS -X POST http://$PHONE:8088/send \
  -H "Content-Type: application/json" \
  -H "X-Token: $TOKEN" \
  -d '{"number":"+15551234567","message":"Your OTP is 123456","slot":1}'
# {"ok":true}
```

### Send via SIM 1

```sh
curl -sS -X POST http://$PHONE:8088/send \
  -H "Content-Type: application/json" \
  -H "X-Token: $TOKEN" \
  -d '{"number":"+15551234567","message":"From SIM 1","slot":0}'
```

### Poll the inbox (e.g. wait for an OTP reply)

```sh
curl -sS -G "http://$PHONE:8088/inbox" --data-urlencode "limit=5" \
  -H "X-Token: $TOKEN" | python3 -m json.tool
```

### Common error responses

| Status | Body | Cause |
|---|---|---|
| `401` | `{"error":"unauthorized"}` | Wrong / missing `X-Token` header |
| `400` | `{"error":"'number' and 'message' are required"}` | Body missing fields |
| `400` | `{"error":"slot must be 0 or 1"}` | Invalid slot |
| `500` | `{"error":"termux-sms-send not found; install termux-api"}` | The `termux-api` package isn't installed |
| `500` | `{"error":"..."}` | SMS permission missing, or Termux:API broken |
| `504` | `{"error":"send timed out"}` | OEM background restrictions killed the call |

---

## Keeping the server alive

Termux gets aggressively killed in the background on most OEM ROMs (MIUI, ColorOS, OneUI). The included `run.sh` acquires a `termux-wake-lock` for the lifetime of the process, but you should also:

1. **Disable battery optimisation for Termux**: Settings → Apps → Termux → Battery → Unrestricted.
2. **Pin Termux in Recents** (long-press the card → pin) so the OS task killer leaves it alone.
3. Optionally use **Termux:Boot** (install the same way) to auto-start `~/sms/run.sh` on phone boot.

If you SSH out a lot, run the server under `tmux`:

```sh
pkg install tmux
tmux new -s sms './run.sh'    # detach: Ctrl-B then D
tmux attach -t sms            # reattach later
```

---

## Security notes

- The server binds `0.0.0.0` — anyone on the same Wi-Fi who can guess the token can spend your SMS quota. Treat `.env` like a password file (it's already in `.gitignore`).
- For remote access **do not** port-forward this. Either:
  - Tunnel from your laptop: `ssh -L 8088:localhost:8088 <phone-tailscale-ip>`, or
  - Put both devices on Tailscale / Nebula and call the tailnet IP.
- The `X-Token` is the only auth. If you suspect leakage, rotate it: edit `~/sms/.env` on the phone and restart `./run.sh`.

---

## Gotchas

- **Play Store Termux/Termux:API silently does nothing.** Verify with `pm list packages | grep termux` after install — you should see both `com.termux` and `com.termux.api` from the same APK source.
- **MIUI / ColorOS / OneUI** sometimes drop SMS sent from a non-default-SMS app. If `/send` returns `{"ok":true}` but the recipient never gets the message, send one SMS manually from the stock Messages app first, then retry the API.
- **Carriers throttle non-default-SMS apps** — expect rate limiting around ~30 SMS/hour from a non-default app.
- **`/sdcard` is invisible to Termux until** `termux-setup-storage` runs (it then appears at `~/storage/shared`).
- **`adb shell input text` cannot type into Termux.** Don't waste time trying — Termux's window is FLAG_SECURE. Paste manually for the first two commands; everything else can be driven via `adb` once the server is up (or via `am startservice` once `allow-external-apps=true` is set).
- **Updating the project after a code change:**

  ```sh
  # Laptop
  adb push ./Termux-OTP-Server /sdcard/Download/

  # Phone (Termux)
  cd ~/sms && cp -r ~/storage/shared/Download/Termux-OTP-Server/. ./ && ./run.sh
  ```

---

## File layout

```
Termux-OTP-Server/
├── sms_server.py       # Flask app
├── run.sh              # wake-lock + start
├── requirements.txt
├── .env.example        # copy to .env, sed in a random SMS_TOKEN
├── .gitignore
└── README.md
```
