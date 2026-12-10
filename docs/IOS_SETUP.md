# iOS setup

**iOS apps can only be built on macOS with Xcode.** They cannot be built,
run or signed on Windows. In Phase 1.1 no iOS build has run. CI defines an
unsigned build on a macOS runner (`.github/workflows/flutter.yml`, job
`build-ios`: `flutter build ios --release --no-codesign`), which will prove
the project compiles once the repository is pushed. It does not produce an
installable app.

## On a Mac

1. Install Xcode from the App Store, open it once, then:
   `sudo xcode-select --switch /Applications/Xcode.app/Contents/Developer`
   and `sudo xcodebuild -runFirstLaunch`.
2. Install CocoaPods if `flutter doctor` asks for it.
3. Install Flutter stable and PowerShell 7 (`brew install --cask powershell`).
4. Generate platform folders: `pwsh scripts/flutter_bootstrap.ps1`.
   It allows plain HTTP to local addresses only (`NSAllowsLocalNetworking`)
   so the simulator can reach `http://127.0.0.1:8000`.
5. `cd apps/student_app && open -a Simulator && flutter run`.

## Physical devices and distribution

Running on an iPhone, TestFlight and App Store distribution need an Apple
Developer Program membership (paid) and signing certificates. None are set
up, and none will be bought without the owner's authorisation.

## Options without a Mac

- CI on GitHub-hosted macOS runners (already configured for unsigned builds).
- A rented cloud Mac, if signing is needed later.
