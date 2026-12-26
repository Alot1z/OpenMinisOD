# Permission Review: Upstream Info.plist

Review of the usage descriptions and privacy-sensitive declarations in
`src/ios/Info.plist` at commit `1313441`. This file is a review only. No keys
were removed, and no upstream file was changed. Upstream owns `Info.plist`.

## Summary

- The main app `Info.plist` declares 21 `*UsageDescription` keys.
- The fork keeps the upstream app and all its native tool handlers. The
  evidence is the 31 `native_offload_add_handler` calls in
  `src/ios/NativeOffloads/*.m` (covering calendar, reminders, health, home,
  NFC, Bluetooth, location, photos, speech, media and alarms).
  The fork adds an on-device model provider and does not remove these tools.
  Most permission keys are therefore still needed by shipped code.
- `NSContactsUsageDescription` is not declared in `Info.plist`. No
  `CNContactStore`, `CNContact`, `apple-contacts` or `ContactsOffload` code was
  found. Localized `InfoPlist.strings` files still contain stale Contacts
  strings.
- The broadest items for owner review are: Always location plus background
  location, `NSAllowsArbitraryLoads`, 92 NFC ISO 7816 select identifiers, 29
  Bonjour service types, the HealthKit/HomeKit/NFC entitlements, the legacy
  Bluetooth peripheral key, and the `remote-notification` background mode with
  the `aps-environment` entitlement.

## Usage descriptions in the main app Info.plist

| Key | What it grants | Evidence in the tree | Fork needs it? | Recommendation |
| --- | --- | --- | --- | --- |
| `NFCReaderUsageDescription` | Read and write NFC tags and smart cards. | `NFCOffload.m` registers `apple-nfc`; `Minis.entitlements` has NFC reader formats; `Info.plist` has 9 FeliCa system codes and 92 ISO 7816 select identifiers. | Yes, while `apple-nfc` ships. | Keep the key. Owner should trim the FeliCa and ISO identifier lists to the tags the fork supports. |
| `NSAlarmKitUsageDescription` | Set alarms and timers through AlarmKit. | `AlarmOffload.m` registers `apple-alarm` (runtime checks for iOS 26+). | Yes, while `apple-alarm` ships. | Keep. |
| `NSAppleMusicUsageDescription` | Read the music library and control playback. | `MediaOffload.m` registers `apple-media`; `MPMediaLibrary requestAuthorization` is in the same file. | Yes, while `apple-media` ships. | Keep unless the owner drops the media tool. |
| `NSBluetoothAlwaysUsageDescription` | Scan and connect to Bluetooth devices. | `BluetoothOffload.m` registers `apple-bluetooth` and uses `CBCentralManager`. | Yes, while `apple-bluetooth` ships. | Keep. |
| `NSBluetoothPeripheralUsageDescription` | Legacy Bluetooth access prompt. | No matching API use was found; deployment target is iOS 16.4, and iOS 13+ uses `NSBluetoothAlwaysUsageDescription`. | No. | Remove in an upstream cleanup after the owner agrees. |
| `NSCalendarsFullAccessUsageDescription` | Full calendar read/write access on iOS 17+. | `CalendarOffload.m` registers `apple-calendar` and calls `requestFullAccessToEventsWithCompletion`. | Yes, while `apple-calendar` ships. | Keep. |
| `NSCalendarsUsageDescription` | Calendar access on iOS 16. | `CalendarOffload.m` calls `requestAccessToEntityType` for the iOS 16 path. | Yes, because the deployment target is 16.4. | Keep until the minimum iOS version is 17 or later. |
| `NSCameraUsageDescription` | Take photos and video. | Camera authorization is in `ChatInputBar.swift`; photo capture paths exist. | Yes, while camera attachments ship. | Keep. |
| `NSFaceIDUsageDescription` | Face ID or passcode for app/session lock. | `SessionLockStore.swift` uses `LAContext` and `evaluatePolicy`; `SessionLockGateOverlay.swift` shows the lock UI. | Yes. | Keep. |
| `NSHealthShareUsageDescription` | Read health data. | `HealthKitOffload.m` registers `apple-healthkit` and uses `HKHealthStore`; `Minis.entitlements` has HealthKit. | Yes, while `apple-healthkit` ships. | Keep or remove the HealthKit tool and entitlement as an owner product decision. High sensitivity. |
| `NSHealthUpdateUsageDescription` | Write health data. | `HealthKitOffload.m` also writes samples; HealthKit entitlement is present. | Yes, while `apple-healthkit` ships. | Same owner decision as health read access. |
| `NSHomeKitUsageDescription` | Read and control HomeKit accessories. | `HomeKitOffload.m` registers `apple-homekit` and uses `HMHomeManager`; `Minis.entitlements` has HomeKit. | Yes, while `apple-homekit` ships. | Keep or remove the HomeKit tool and entitlement as an owner product decision. |
| `NSLocalNetworkUsageDescription` | Find and talk to devices on the local network. | `LANTransport.swift`, `PeerBridge.swift`, `DebugServer.swift` and `BonjourOffload.m` use local network APIs. Project build settings also inject a separate SLIRP string for VM targets. | Yes. | Keep. Owner should decide whether the unsigned fork needs the debug server. |
| `NSLocationAlwaysAndWhenInUseUsageDescription` | Background location access. | `BackgroundKeepAliveManager.swift` calls `requestAlwaysAuthorization()` and `allowsBackgroundLocationUpdates = true`. `UIBackgroundModes` includes `location`. | Only for the background keep-alive feature. | Owner decision: keep if background location keep-alive stays, otherwise drop this key and the `location` background mode together. |
| `NSLocationWhenInUseUsageDescription` | Foreground location access. | `LocationOffload.m` registers `apple-location` and calls `requestWhenInUseAuthorization`; `WeatherOffload.m` also requests when-in-use. | Yes, while location and weather tools ship. | Keep. |
| `NSMicrophoneUsageDescription` | Record audio for voice input. | `SpeechOffload.m`, `SpeechRecognitionManager.swift` and voice input views use audio capture. | Yes. | Keep. |
| `NSPhotoLibraryAddUsageDescription` | Save photos and videos to the library. | `MessageImageGallery.swift` and `VideoPlayer.swift` request `.addOnly`; `PhotosOffload.m` saves media. | Yes. | Keep. |
| `NSPhotoLibraryUsageDescription` | Read photos and videos from the library. | `PhotosOffload.m` registers `apple-photos` and reads the library. | Yes, while `apple-photos` ships. | Keep. |
| `NSRemindersFullAccessUsageDescription` | Full reminders read/write access on iOS 17+. | `RemindersOffload.m` registers `apple-reminders`; `CalendarOffload.m` calls `requestFullAccessToRemindersWithCompletion`. | Yes, while `apple-reminders` ships. | Keep. |
| `NSRemindersUsageDescription` | Reminders access on iOS 16. | `CalendarOffload.m` calls `requestAccessToEntityType` for reminders on the iOS 16 path. | Yes, because the deployment target is 16.4. | Keep until the minimum iOS version is 17 or later. |
| `NSSpeechRecognitionUsageDescription` | Convert speech to text. | `SpeechOffload.m` registers `apple-speech` and uses `SFSpeechRecognizer`; `SpeechRecognitionManager.swift` is present. | Yes. | Keep. |

## Other privacy-sensitive declarations

These are not usage-description strings, but they affect privacy and security.

| Declaration | Evidence | Fork needs it? | Recommendation |
| --- | --- | --- | --- |
| `NSAppTransportSecurity` with `NSAllowsArbitraryLoads = true` | Main `Info.plist`. | Likely used for local HTTP services and flexible agent tools. | Owner decision: narrow or remove if all required endpoints use HTTPS or local networking exceptions. |
| `NSBonjourServices` (29 service types) | Main `Info.plist`; `BonjourOffload.m`, `PeerBridge.swift`, `LANTransport.swift`. | Yes, while peer discovery and device bridging ship. | Keep the mechanism. Owner should trim the 29 types to the types the app actually browses or advertises. |
| `UIBackgroundModes` = `audio` | `SpeakOffload.m`, `PlayerOffloadBridge.swift`, `BackupKeepAlive.swift`, audio session code. | Yes, for background speech playback and keep-alive audio. | Keep while background read-aloud and long agent runs ship. |
| `UIBackgroundModes` = `fetch` | `BackgroundKeepAliveManager.swift` uses `BGTaskScheduler` and continued processing tasks. | Yes. | Keep. |
| `UIBackgroundModes` = `location` | `BackgroundKeepAliveManager.swift` enables background location updates. | Only with Always location keep-alive. | Owner decision: remove together with `NSLocationAlwaysAndWhenInUseUsageDescription` if not wanted. |
| `UIBackgroundModes` = `remote-notification` | `Minis.entitlements` has `aps-environment`; no `registerForRemoteNotifications` or `didRegisterForRemoteNotifications` code was found. | Not used by any code found in this tree. | Owner decision: remove the background mode and `aps-environment` entitlement in upstream cleanup if push is not planned. |
| `BGTaskSchedulerPermittedIdentifiers` | Main `Info.plist` has `com.openminis.app.liveactivity-refresh` and `com.openminis.app.continued.*`; `BackgroundKeepAliveManager.swift` registers continued tasks. | Yes. | Keep. This is a task identifier list, not a permission prompt. |
| NFC FeliCa system codes and ISO 7816 select identifiers | Main `Info.plist`: 9 FeliCa codes and 92 ISO select identifiers. | Only the tags and card applications the fork supports. | Owner should trim this list to the supported tag and card set. |
| Entitlements: HealthKit, HomeKit, NFC, WeatherKit, iCloud, App Groups, extended virtual addressing | `src/ios/Minis.entitlements`. | HealthKit, HomeKit, NFC and WeatherKit match shipped handlers; App Groups are used by extensions; extended virtual addressing supports the VM. | Owner decision on HealthKit, HomeKit and NFC: unsigned sideloading does not carry the same provisioned capabilities as a signed App Store build. |

## Other bundles and targets

- `src/ios/ShareExtension/Info.plist`, `src/ios/FileProvider/Info.plist` and
  `src/ios/AgentWidget/Info.plist` declare no usage descriptions. They use the
  shared App Group entitlement only.
- `project.pbxproj` sets
  `INFOPLIST_KEY_NSLocalNetworkUsageDescription = "VM requires network access for SLIRP networking"`
  for the VM targets (around lines 4113, 4560 and 4619). Keep it while the
  embedded VM networking ships.
- `deps/ish/app/Info.plist` is the separate iSH subproject app. It declares
  `NSLocalNetworkUsageDescription`, `NSLocationAlwaysAndWhenInUseUsageDescription`,
  `NSLocationAlwaysUsageDescription`, `NSLocationWhenInUseUsageDescription` and
  `UIBackgroundModes = location`. It is not the main app `Info.plist`; review it
  separately if that app target is built.

## Keys not declared

- `NSContactsUsageDescription` is absent from `Info.plist`, and no Contacts API
  code was found. Localized `InfoPlist.strings` files still contain stale
  Contacts strings. Do not add the key unless Contacts support returns.
- `NSMotionUsageDescription`, `NSUserTrackingUsageDescription` and
  `NSSiriUsageDescription` are absent. No motion or tracking API use was found.

## Decisions only the owner can make

1. Keep or remove the broad permissions and features: Always location plus the
   `location` background mode, `NSAllowsArbitraryLoads`, the 92 NFC identifiers,
   the 29 Bonjour types, and HealthKit, HomeKit and NFC entitlements.
2. Keep or remove legacy keys and modes in upstream cleanup: the Bluetooth
   peripheral key and the `remote-notification` mode plus `aps-environment`
   entitlement.
3. Whether the fork keeps the debug server and local-network use in unsigned
   builds.
4. Whether Contacts support should return; currently only stale localized
   strings remain.
5. Whether a real Mac build should commit a SwiftPM-generated `Package.resolved`
   after the new exact pins resolve.
