# Android setup

Status: the Android build has **not been run** in Phase 1.1 (no Flutter or
Android SDK on the development machine). CI defines a debug APK build
(`.github/workflows/flutter.yml`, job `build-android`) that will run once
the repository is pushed.

## Install

1. Flutter stable, then `flutter doctor`.
2. Android Studio (includes the Android SDK, platform tools and emulator).
   In *SDK Manager* install a recent SDK Platform and *Android SDK
   Command-line Tools*. Run `flutter doctor --android-licenses`.
3. JDK 17 (Android Studio's bundled JDK works; CI uses Temurin 17).
4. Create an emulator (*Device Manager*), e.g. a Pixel with a recent
   Google APIs image. For low-end testing also create a small-RAM device.

## Generate the Android project

The `android/` folder is generated, not committed by hand:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/flutter_bootstrap.ps1
```

The script adds the `INTERNET` permission and allows cleartext HTTP **in
debug builds only** (`src/debug/AndroidManifest.xml`), so the emulator can
reach the local API. Release builds require HTTPS.

## Run against the local API

1. Start the backend: `scripts/start.ps1` (binds 127.0.0.1:8000).
2. `cd apps/student_app` and `flutter run -d emulator-5554` (see
   `flutter devices`).

The emulator reaches the host computer at `10.0.2.2`, which is the app's
default on Android. On a **physical phone**, start the API with
`scripts/start.ps1 -Lan`, find your computer's LAN IP, and enter
`http://<that-ip>:8000` in the app's Settings (or build with
`--dart-define=API_BASE_URL=http://<ip>:8000`).

## Build

```bash
flutter build apk --debug          # what CI builds
flutter build appbundle --release  # Play Store; needs a signing key (not set up)
```

Release signing, application ID (`org.exampilot.student_app` by default
from the bootstrap) and store listing are Phase 1.18–1.19 tasks.
