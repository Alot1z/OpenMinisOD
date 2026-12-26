# Permission Decisions: Every Info.plist and Entitlement Item

Decision table for every item in [permission-review.md](permission-review.md).
This pass keeps every permission in place. No key or entitlement was removed or
edited. `src/ios/Info.plist` and `src/ios/Minis.entitlements` are unchanged.

Evidence labels: **inspected** = file or line read; **captured** = command
output kept in this session; **data verified** = two concrete values compared;
**behaviour verified** = none, because no IPA was built or run.

## How reachability is judged

- The main app `src/ios/Info.plist` declares 21 `*UsageDescription` keys,
  4 `UIBackgroundModes` values, `NSAppTransportSecurity`, `NSBonjourServices`
  (29 types), 9 FeliCa system codes and 92 ISO 7816 select identifiers
  (`captured`, Python count).
- Native tool handlers are registered during guest kernel boot in
  `src/ios/iSH/ISHKernel.m:1665-1707` (`captured`). On iOS the blocks at
  `1668-1674` register HealthKit, Alarm, Media, HomeKit, NFC, Device, Player
  and Clipboard; the blocks at `1688-1707` register Calendar, Location,
  Weather, Photos, Speech, Reminders, Bluetooth, Bonjour and others.
  So each paired tool is reachable from the app's guest shell / agent tools
  once the guest starts. None was exercised at runtime.
- "Needed for the shipped product" means the fork's own product: on-device
  models, chat and agent tools. A tool-backed key is needed only while that
  agent tool stays in the shipped app.

## A. Usage descriptions (21 keys)

| # | Exact key | Source-code references | Reachable now? | Needed for shipped product? | Privacy and security effect | Recommendation | What breaks if removed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `NFCReaderUsageDescription` | `src/ios/NativeOffloads/NFCOffload.m:569-570,716-717,2165`; `src/ios/Minis.entitlements:25-29`; `src/ios/Info.plist:197` | Yes, via `apple-nfc` tool | Only while `apple-nfc` stays | Gives the agent read/write access to NFC tags and cards, including payment-card and passport AIDs declared in the plist | Retain. Owner decision required on trimming the AID list (see section C) | The NFC session ends at once on iOS and `apple-nfc` stops working |
| 2 | `NSAlarmKitUsageDescription` | `src/ios/NativeOffloads/AlarmOffload.m:8-9,167-185,580`; `src/ios/Info.plist:199` | Yes (iOS 26+ only), via `apple-alarm` | Only while `apple-alarm` stays | Lets the agent create alarms and timers through AlarmKit | Retain | AlarmKit authorization fails; `apple-alarm` returns a denied error |
| 3 | `NSAppleMusicUsageDescription` | `src/ios/NativeOffloads/MediaOffload.m:78,124,168,523`; `src/ios/Info.plist:206` | Yes, via `apple-media` | Only while `apple-media` stays | Reads the music library and controls playback | Retain (owner may drop the media tool) | Media library authorization fails; library search and playback stop |
| 4 | `NSBluetoothAlwaysUsageDescription` | `src/ios/NativeOffloads/BluetoothOffload.m:221-224,286,1564`; `src/ios/Info.plist:208` | Yes, via `apple-bluetooth` | Only while `apple-bluetooth` stays | Scans, connects and exchanges data with nearby BLE devices | Retain | `CBCentralManager` cannot start; Bluetooth scan and connect fail |
| 5 | `NSBluetoothPeripheralUsageDescription` | `src/ios/Info.plist:210`; no matching API found (`captured`: only the plist line) | No code path found | No | Legacy iOS 12-era prompt text; no effect on iOS 16.4+ where `NSBluetoothAlwaysUsageDescription` is used | Owner decision required: remove in upstream cleanup | Nothing found; key is unused on the iOS 16.4 deployment target |
| 6 | `NSCalendarsFullAccessUsageDescription` | `src/ios/NativeOffloads/CalendarOffload.m:385,1500,2420`; `src/ios/Info.plist:253` | Yes (iOS 17+ path), via `apple-calendar` | Only while `apple-calendar` stays | Full read/write access to the user's calendars | Retain | On iOS 17+ the full-access prompt cannot appear and calendar events fail |
| 7 | `NSCalendarsUsageDescription` | `src/ios/NativeOffloads/CalendarOffload.m:393`; `src/ios/Info.plist:255` | Yes, on the iOS 16 path | Yes while the deployment target is 16.4 | Read/write calendar access on iOS 16 | Retain until the minimum iOS version is 17 or later | Calendar access fails on iOS 16 |
| 8 | `NSCameraUsageDescription` | `src/ios/Views/Chat/ChatInputBar.swift:697-702`; `src/ios/Info.plist:257` | Yes, chat attachment camera picker | Yes, chat camera attachments | Takes photos and video for chat | Retain | The camera picker is blocked by iOS |
| 9 | `NSFaceIDUsageDescription` | `src/ios/Agent/Session/SessionLockStore.swift:20,365-368`; `src/ios/Views/Chat/AIChatView/AIChatView.swift:957`; `src/ios/Info.plist:259` | Yes, session lock UI | Yes, session lock | Uses Face ID / passcode to unlock locked chat sessions | Retain | Biometric unlock cannot run; locked sessions stay locked to Face ID |
| 10 | `NSHealthShareUsageDescription` | `src/ios/NativeOffloads/HealthKitOffload.m:254-264,372,422,4845`; `src/ios/Minis.entitlements:7-12`; `src/ios/Info.plist:261` | Yes, via `apple-healthkit` | Only while `apple-healthkit` stays | Lets the agent read sensitive health data (steps, heart rate, sleep, workouts, health records) | Owner decision required: retain the tool or remove tool, key and entitlement together | HealthKit read authorization fails; `apple-healthkit` read calls stop |
| 11 | `NSHealthUpdateUsageDescription` | `src/ios/NativeOffloads/HealthKitOffload.m:422`; `src/ios/Minis.entitlements:7-12`; `src/ios/Info.plist:263` | Yes, via `apple-healthkit` | Only while `apple-healthkit` stays | Lets the agent write health samples | Owner decision required (same as row 10) | HealthKit write authorization fails; write calls stop |
| 12 | `NSHomeKitUsageDescription` | `src/ios/NativeOffloads/HomeKitOffload.m:85-113,794`; `src/ios/Minis.entitlements:13-14`; `src/ios/Info.plist:265` | Yes, via `apple-homekit` | Only while `apple-homekit` stays | Reads and controls smart-home accessories, including locks | Owner decision required: retain the tool or remove tool, key and entitlement together | HomeKit authorization fails; `apple-homekit` stops |
| 13 | `NSLocalNetworkUsageDescription` | `src/ios/Agent/Sync/V2/LANTransport.swift:12-13`; `src/ios/NativeOffloads/PeerBridge.swift:15-19,572`; `src/ios/NativeOffloads/BonjourOffload.m:22,127`; `src/ios/Debug/DebugServer.swift:12`; `src/ios/Info.plist:267` | Yes: LAN sync, `minis-bonjour`, debug server | Yes while LAN sync / peer tools ship; debug server is owner choice | Lets the app find and talk to local devices and local services | Retain. Owner decision required on keeping the debug server in unsigned builds | iOS denies local network access; LAN sync, Bonjour and local HTTP tools fail |
| 14 | `NSLocationAlwaysAndWhenInUseUsageDescription` | `src/ios/Agent/Background/BackgroundKeepAliveManager.swift:919,938-940,1415`; `src/ios/Info.plist:269` and `:293` | Yes, background keep-alive feature | Only for background location keep-alive | Allows continuous background location, a high-sensitivity permission used to keep long tasks alive | Owner decision required: retain, or remove this key and the `location` background mode together | Background location keep-alive stops; `requestAlwaysAuthorization` is blocked |
| 15 | `NSLocationWhenInUseUsageDescription` | `src/ios/NativeOffloads/LocationOffload.m:111,326`; `src/ios/NativeOffloads/WeatherOffload.m:115`; `src/ios/NativeOffloads/CalendarOffload.m:1500`; `src/ios/Info.plist:271` | Yes, via `apple-location` and `apple-weather` | Only while location and weather tools stay | Reads the user's location while the app is in use | Retain while those tools stay | Foreground location prompts are blocked; location and weather lookups fail |
| 16 | `NSMicrophoneUsageDescription` | `src/ios/Providers/Voice/VoiceActivityDetector.swift:78,935`; `src/ios/Agent/Speech/SpeechRecognitionManager.swift:102`; `src/ios/Info.plist:273` | Yes, voice input and speech tools | Yes, voice-to-text chat input | Records microphone audio for speech recognition | Retain | Microphone access is blocked; voice input and speech recording fail |
| 17 | `NSPhotoLibraryAddUsageDescription` | `src/ios/Views/Chat/Media/MessageImageGallery.swift:103,168`; `src/ios/Views/Chat/Media/VideoPlayer.swift:518,523`; `src/ios/NativeOffloads/PhotosOffload.m:837`; `src/ios/Info.plist:275` | Yes, save image/video actions and photos tool | Yes, chat save actions | Saves images and videos to the photo library | Retain | Saving images or videos to Photos fails |
| 18 | `NSPhotoLibraryUsageDescription` | `src/ios/NativeOffloads/PhotosOffload.m:136-144,167-189,1400`; `src/ios/Info.plist:277` | Yes, via `apple-photos` | Only while `apple-photos` stays | Reads the user's photo library | Retain | Photo library access is blocked; `apple-photos` stops |
| 19 | `NSRemindersFullAccessUsageDescription` | `src/ios/NativeOffloads/RemindersOffload.m:15,223`; `src/ios/NativeOffloads/CalendarOffload.m:420`; `src/ios/Info.plist:279` | Yes (iOS 17+ path), via `apple-reminders` | Only while `apple-reminders` stays | Full read/write access to reminders | Retain | On iOS 17+ reminder authorization fails |
| 20 | `NSRemindersUsageDescription` | `src/ios/NativeOffloads/CalendarOffload.m:428`; `src/ios/Info.plist:281` | Yes, on the iOS 16 path | Yes while the deployment target is 16.4 | Reminders access on iOS 16 | Retain until the minimum iOS version is 17 or later | Reminders access fails on iOS 16 |
| 21 | `NSSpeechRecognitionUsageDescription` | `src/ios/NativeOffloads/SpeechOffload.m:91-92,516`; `src/ios/Agent/Speech/SpeechRecognitionManager.swift:39,74`; `src/ios/Providers/Voice/VoiceProvider+System.swift:65`; `src/ios/Info.plist:283` | Yes, voice input and `apple-speech` | Yes, voice-to-text input | Sends voice audio to speech recognition | Retain | Speech recognition is blocked; dictation and `apple-speech` fail |

## B. Background modes, network and entitlement declarations

| Exact key or entitlement | Source-code references | Reachable now? | Needed for shipped product? | Privacy and security effect | Recommendation | What breaks if removed |
| --- | --- | --- | --- | --- | --- | --- |
| `UIBackgroundModes` = `audio` | `src/ios/Info.plist:291`; `src/ios/NativeOffloads/SpeakOffload.m:272-276`; `src/ios/NativeOffloads/PlayerOffloadBridge.swift:215-216`; `src/ios/Agent/Backup/BackupKeepAlive.swift:13,46,55`; `src/ios/Agent/Chat/AIChatViewModel+BackgroundTask.swift:63` | Yes, background speech and keep-alive audio | Yes, for long agent runs and background read-aloud | Lets audio keep playing and keep the app alive in the background | Retain | Background read-aloud stops; silent-audio keep-alive no longer holds the app running |
| `UIBackgroundModes` = `fetch` | `src/ios/Info.plist:292`; `src/ios/Agent/Background/BackgroundKeepAliveManager.swift:2537,2562`; BG task identifiers at `src/ios/Info.plist:4-8` | Yes, background tasks and continued processing | Yes | Lets iOS schedule background refresh and continued long tasks | Retain | `BGTaskScheduler` registration/submission fails; continued processing stops |
| `UIBackgroundModes` = `location` | `src/ios/Info.plist:293`; `src/ios/Agent/Background/BackgroundKeepAliveManager.swift:919,938-940,1415` | Yes, only with Always location keep-alive | Only with background location keep-alive | Keeps the app running through continuous location updates, a high-sensitivity permission | Owner decision required: remove together with `NSLocationAlwaysAndWhenInUseUsageDescription` if not wanted | `allowsBackgroundLocationUpdates = true` traps or is ignored; location keep-alive stops |
| `UIBackgroundModes` = `remote-notification` | `src/ios/Info.plist:294`; `captured`: no `registerForRemoteNotifications` or `didRegisterForRemoteNotifications` call in `src/ios` | No code path found | No | Declares push wake-up, but no code registers for remote notifications | Owner decision required: remove in upstream cleanup with `aps-environment` if push is not planned | Nothing found; key and entitlement are unused |
| Entitlement `aps-environment` = `development` | `src/ios/Minis.entitlements:5-6`; `captured`: no push registration code in `src/ios` | No code path found | No | Push capability; would allow APNs only if push code existed; unsigned sideloading ignores it unless the signer's profile grants it | Owner decision required: remove with `remote-notification` or keep for a future push feature | Nothing found; no push code depends on it |
| `NSAppTransportSecurity` / `NSAllowsArbitraryLoads` = `true` | `src/ios/Info.plist:201-205`; `src/ios/Shared/Platform/MinisManualPayload.swift:5482` documents plain `http://` LAN servers | Yes, local HTTP agent services and user-set base URLs | Yes for local HTTP LLM/agent servers and user-defined endpoints | Disables App Transport Security globally, so any code path may load plain HTTP | Owner decision required: retain, or narrow to `NSExceptionDomains` / local-network exceptions | Plain `http://` LAN servers and custom HTTP endpoints stop loading; user-set base URLs must be HTTPS |
| `NSBonjourServices` (29 types) | `src/ios/Info.plist:212-252` (29 strings); `src/ios/NativeOffloads/PeerBridge.swift:113,128-157,572`; `src/ios/NativeOffloads/BonjourOffload.m:22,127` | Yes, via `minis-bonjour` and peer discovery | Only while `minis-bonjour` / peer features stay | iOS only lets the app browse or advertise listed Bonjour types; 29 types cover smart home, media, printers, file shares, remote control and general services | Owner decision required: retain the mechanism; trim the 29 types to those the owner wants the agent to reach. See Appendix B2 | Any removed type fails with `not_declared`; browsing/advertising that service type stops |
| `com.apple.developer.nfc.readersession.felica.systemcodes` (9 codes) | `src/ios/Info.plist:321-331`; `src/ios/NativeOffloads/NFCOffload.m:86,144,771-772` | Yes, via `apple-nfc` FeliCa path | Only while `apple-nfc` stays | Allows FeliCa tag sessions for the 9 listed transit/payment system codes | Owner decision required: trim to supported FeliCa cards | FeliCa sessions for removed system codes are refused by iOS |
| `com.apple.developer.nfc.readersession.iso7816.select-identifiers` (92 AIDs) | `src/ios/Info.plist:333-429`; `src/ios/NativeOffloads/NFCOffload.m:14,19,401,477-520` | Yes, via `apple-nfc` ISO 7816 path | Only while `apple-nfc` stays | Allows ISO 7816 card sessions for 92 AIDs, including payment networks, transit cards, passports, ID cards, hardware keys and a crypto wallet applet | Owner decision required: trim to the card/tag set the fork supports. See Appendix B1 | Removed AIDs are refused by iOS; the matching card read/write fails |
| Entitlement `com.apple.developer.healthkit` + `com.apple.developer.healthkit.access` = `health-records` | `src/ios/Minis.entitlements:7-12`; `src/ios/NativeOffloads/HealthKitOffload.m:422,4845` | Yes, via `apple-healthkit` | Only while `apple-healthkit` stays | Health data entitlement, including clinical health records | Owner decision required: remove with rows 10 and 11 if the HealthKit tool is dropped | HealthKit authorization and health-record access fail; `apple-healthkit` stops |
| Entitlement `com.apple.developer.homekit` | `src/ios/Minis.entitlements:13-14`; `src/ios/NativeOffloads/HomeKitOffload.m:105-113,794` | Yes, via `apple-homekit` | Only while `apple-homekit` stays | Access to HomeKit accessories, including locks and cameras | Owner decision required: remove with row 12 if the HomeKit tool is dropped | HomeKit authorization fails; `apple-homekit` stops |
| Entitlement `com.apple.developer.nfc.readersession.formats` = `TAG`, `PACE` | `src/ios/Minis.entitlements:25-29`; `src/ios/NativeOffloads/NFCOffload.m:14-25,569-570,716-717` | Yes, via `apple-nfc` | Only while `apple-nfc` stays | NFC tag reading and PACE (passport/ID style) sessions | Owner decision required: remove with row 1 if the NFC tool is dropped | `NFCTagReaderSession` and NDEF sessions fail; `apple-nfc` stops |
| `BGTaskSchedulerPermittedIdentifiers` | `src/ios/Info.plist:4-8`; `src/ios/Agent/Background/BackgroundKeepAliveManager.swift:2537,2562` | Yes | Yes | Lists allowed background task identifiers; not a prompt | Retain | Continued background tasks cannot register |
| Entitlement `com.apple.developer.weatherkit` | `src/ios/Minis.entitlements:34-35`; `src/ios/NativeOffloads/WeatherOffload.m:8-12,26,285` | Yes, via `apple-weather` | Only while `apple-weather` stays | Weather data access tied to the user's location request | Retain while `apple-weather` stays | WeatherKit requests fail; `apple-weather` stops |
| Entitlements `com.apple.developer.icloud-container-identifiers`, `icloud-services` (CloudKit), `ubiquity-container-identifiers` | `src/ios/Minis.entitlements:15-22,30-33`; `src/ios/Agent/Sync/V2/ICloudSharedZoneTransport.swift:2,6,30` | Yes, when iCloud sync is on | Yes, for optional sync/backup | Syncs data to the user's own iCloud container | Retain | iCloud sync and shared-zone transport stop |
| Entitlement `com.apple.developer.kernel.extended-virtual-addressing` | `src/ios/Minis.entitlements:23-24` | Yes, VM boot path | Yes, the iSH Linux guest | Required by the emulator's memory layout | Retain | The guest VM cannot reserve its address space and boot may fail |
| Entitlement `com.apple.security.application-groups` = `group.com.openminis.app` | `src/ios/Minis.entitlements:36-39`; `src/ios/FileProvider/FileProviderExtension.swift:17,102,121`; `src/ios/ShareExtension/ShareExtension.entitlements:7`; `src/ios/FileProvider/FileProvider.entitlements:7` | Yes, extensions | Yes | Shares the app container with the File Provider and Share extensions | Retain | Extensions and the main app can no longer share their container |

## C. Appendix B1: the 92 NFC ISO 7816 identifiers

Each row is an exact string from `src/ios/Info.plist:334-428`. "Code reference"
is the line in `src/ios/NativeOffloads/NFCOffload.m` where the identifier (or
its brand alias) is referenced; `-` means declared only and not named in code.

| # | Identifier | Info.plist line | Code reference (`NFCOffload.m`) | Card/applet label from code |
| --- | --- | --- | --- | --- |
| 1 | `D2760000850100` | 336 | `NFCOffload.m:401` | NDEF / DESFire Tag Application |
| 2 | `D2760000850101` | 337 | `NFCOffload.m:400` | NFC Forum Type 4 NDEF |
| 3 | `315041592E5359532E4444463031` | 338 | `NFCOffload.m:370` | PSE (1PAY.SYS.DDF01, contact) |
| 4 | `325041592E5359532E4444463031` | 339 | `NFCOffload.m:371` | PPSE (2PAY.SYS.DDF01, contactless) |
| 5 | `A0000000031010` | 340 | `NFCOffload.m:477` | Visa |
| 6 | `A0000000032010` | 341 | `NFCOffload.m:478` | Visa |
| 7 | `A0000000032020` | 342 | - | Visa |
| 8 | `A0000000033010` | 343 | - | Visa |
| 9 | `A0000000038010` | 344 | - | Visa |
| 10 | `A00000000305076010` | 345 | - | Visa |
| 11 | `A0000000041010` | 346 | `NFCOffload.m:93` | Mastercard |
| 12 | `A00000000401` | 347 | - | Mastercard |
| 13 | `A0000000043060` | 348 | `NFCOffload.m:481` | Mastercard |
| 14 | `A0000000046000` | 349 | - | Mastercard |
| 15 | `A0000000050001` | 350 | - | - |
| 16 | `A00000002501` | 351 | `NFCOffload.m:375` | American Express |
| 17 | `A000000025010701` | 352 | - | American Express |
| 18 | `A0000000291010` | 353 | `NFCOffload.m:377` | LINK (UK) |
| 19 | `A0000000421010` | 354 | `NFCOffload.m:378` | Cartes Bancaires |
| 20 | `A0000000651010` | 355 | `NFCOffload.m:379` | JCB |
| 21 | `A0000001211010` | 356 | `NFCOffload.m:383` | Dankort |
| 22 | `A0000001410001` | 357 | `NFCOffload.m:384` | PagoBANCOMAT |
| 23 | `A0000001523010` | 358 | - | Discover / Pulse D-PAS |
| 24 | `A0000001524010` | 359 | `NFCOffload.m:381` | Discover |
| 25 | `A0000003241010` | 360 | - | - |
| 26 | `A0000002771010` | 361 | `NFCOffload.m:382` | Interac |
| 27 | `A00000005945430100` | 362 | `NFCOffload.m:386` | Girocard Electronic Cash |
| 28 | `A0000003591010028001` | 363 | - | Girocard EAPS |
| 29 | `A0000003660001` | 364 | `NFCOffload.m:385` | Postamat |
| 30 | `A000000333010101` | 365 | `NFCOffload.m:148` | UnionPay Debit |
| 31 | `A000000333010102` | 366 | `NFCOffload.m:389` | UnionPay Credit |
| 32 | `A000000333010103` | 367 | `NFCOffload.m:390` | UnionPay Quasi Credit |
| 33 | `A000000333010106` | 368 | `NFCOffload.m:391` | UnionPay Electronic Cash |
| 34 | `A000000333010108` | 369 | `NFCOffload.m:392` | UnionPay US Common Debit |
| 35 | `A0000005241010` | 370 | `NFCOffload.m:394` | RuPay |
| 36 | `A0000006581010` | 371 | `NFCOffload.m:395` | Mir Credit |
| 37 | `A0000006582010` | 372 | `NFCOffload.m:396` | Mir Debit |
| 38 | `A0000006723010` | 373 | `NFCOffload.m:397` | TROY |
| 39 | `A00000000386980701` | 374 | `NFCOffload.m:398` | UnionPay-family |
| 40 | `A000000291` | 375 | `NFCOffload.m:403` | Calypso transit |
| 41 | `315449432E494341` | 376 | `NFCOffload.m:404` | Calypso 1TIC.ICA |
| 42 | `304554502E494341` | 377 | `NFCOffload.m:405` | Calypso 0ETP.ICA |
| 43 | `324D50502E494341` | 378 | `NFCOffload.m:406` | Calypso 2MPP.ICA |
| 44 | `334D54522E494341` | 379 | `NFCOffload.m:407` | Calypso 3MTR.ICA |
| 45 | `A0000004040125090101` | 380 | `NFCOffload.m:408` | Navigo (Paris) |
| 46 | `A000000341000101` | 381 | `NFCOffload.m:409` | CEPAS (Singapore) |
| 47 | `A0000002164954534F2D31` | 382 | `NFCOffload.m:410` | ITSO (UK transit) |
| 48 | `A000000632010105` | 383 | `NFCOffload.m:411` | China T-Union |
| 49 | `A0000005500011` | 384 | `NFCOffload.m:412` | Virtual Octopus (HK) |
| 50 | `A00000039656434103F213F000000000` | 385 | `NFCOffload.m:517` | - |
| 51 | `A00000039656434103F2142000000000` | 386 | `NFCOffload.m:518` | - |
| 52 | `A00000F21100` | 387 | `NFCOffload.m:413` | Myki (Melbourne) |
| 53 | `DE5C0D1F1CADA5` | 388 | - | - |
| 54 | `A0000004520001` | 389 | `NFCOffload.m:414` | Korean transit |
| 55 | `D4100000030001` | 390 | `NFCOffload.m:415` | Korean T-money |
| 56 | `D4100000140001` | 391 | `NFCOffload.m:416` | Korean Cashbee |
| 57 | `D410000029000001` | 392 | - | - |
| 58 | `A0000002471001` | 393 | `NFCOffload.m:418` | ICAO eMRTD LDS1 (passport) |
| 59 | `A0000002472001` | 394 | `NFCOffload.m:419` | ICAO eMRTD auxiliary |
| 60 | `A0000002480400` | 395 | `NFCOffload.m:420` | ISO 18013-5 mDL |
| 61 | `A00000045645444C2D3031` | 396 | `NFCOffload.m:421` | Dutch driving licence |
| 62 | `A000000308` | 397 | `NFCOffload.m:58` | US PIV |
| 63 | `A000000308000010000100` | 398 | - | US PIV |
| 64 | `A0000000790100` | 399 | - | US DoD CAC |
| 65 | `A0000000790101` | 400 | - | US DoD CAC |
| 66 | `A0000000790102` | 401 | - | US DoD CAC |
| 67 | `A0000000790200` | 402 | - | US DoD CAC |
| 68 | `A0000000790201` | 403 | - | US DoD CAC |
| 69 | `A0000000790300` | 404 | - | US DoD CAC |
| 70 | `E80704007F00070302` | 405 | `NFCOffload.m:425` | German eID nPA |
| 71 | `A000000167455349474E` | 406 | `NFCOffload.m:426` | eSign (EU eID signing) |
| 72 | `A000000177504B43532D3135` | 407 | `NFCOffload.m:427` | Belgian BelPIC |
| 73 | `A000000088102201034221` | 408 | `NFCOffload.m:428` | Norwegian BuyPass |
| 74 | `A000000077030C60000000FE00000500` | 409 | - | - |
| 75 | `E828BD080FA0000001674544415441` | 410 | - | - |
| 76 | `F049442E43484E` | 411 | - | - |
| 77 | `D392F000260100000001` | 412 | `NFCOffload.m:429` | Japan JPKI (My Number) |
| 78 | `D3921000310001010100` | 413 | - | Japan My Number applet |
| 79 | `D3921000310001010401` | 414 | - | Japan My Number applet |
| 80 | `D3921000310001010408` | 415 | - | Japan My Number applet |
| 81 | `A000000527471117` | 416 | `NFCOffload.m:432` | YubiKey Management |
| 82 | `A000000527200101` | 417 | `NFCOffload.m:433` | YubiKey OTP / ChalResp |
| 83 | `A0000005272101` | 418 | `NFCOffload.m:434` | YubiKey OATH |
| 84 | `A0000006472F0001` | 419 | `NFCOffload.m:435` | FIDO2 / U2F |
| 85 | `A000000151000000` | 420 | `NFCOffload.m:436` | YubiKey Security Domain |
| 86 | `A0000001510000` | 421 | `NFCOffload.m:436` | GlobalPlatform Card Manager |
| 87 | `A000000812010208` | 422 | `NFCOffload.m:439` | Tangem wallet |
| 88 | `D27600012401` | 423 | `NFCOffload.m:441` | OpenPGP Card |
| 89 | `A0000008580101` | 424 | `NFCOffload.m:443` | Apple Home Key |
| 90 | `A0000008580102` | 425 | `NFCOffload.m:444` | Apple Home Key Step-Up |
| 91 | `A0000008580201` | 426 | `NFCOffload.m:445` | Apple Access Key |
| 92 | `00000000000000` | 427 | - | - |

## D. Appendix B2: the 29 Bonjour service types

Each row is an exact string from `src/ios/Info.plist:218-251`. All 29 are
declared in the allow-list and named in `PeerBridgeRules.typeCatalog`
(`src/ios/NativeOffloads/PeerBridge.swift:128-157`).

| # | Service type | Info.plist line | Catalog reference (`PeerBridge.swift`) | Category | Description |
| --- | --- | --- | --- | --- | --- |
| 1 | `_ictrl._tcp` | 219 | `PeerBridge.swift:129` | remote-control | iCTRL device control |
| 2 | `_remotepairing-pairable-host._tcp` | 220 | `PeerBridge.swift:130` | apple-devices | Apple devices offering to pair (Remote Pairing) |
| 3 | `_remotepairing._tcp` | 221 | `PeerBridge.swift:131` | apple-devices | Paired Apple devices (Remote Pairing) |
| 4 | `_remoted._tcp` | 222 | `PeerBridge.swift:132` | apple-devices | Apple device services (remoted) |
| 5 | `_hap._tcp` | 224 | `PeerBridge.swift:133` | smart-home | HomeKit accessories |
| 6 | `_matter._tcp` | 225 | `PeerBridge.swift:134` | smart-home | Matter devices on the network |
| 7 | `_matterc._udp` | 226 | `PeerBridge.swift:135` | smart-home | Matter devices waiting to be set up (browse only) |
| 8 | `_hue._tcp` | 227 | `PeerBridge.swift:136` | smart-home | Philips Hue bridges |
| 9 | `_airplay._tcp` | 229 | `PeerBridge.swift:137` | media | AirPlay receivers (Apple TV, AirPlay speakers and TVs) |
| 10 | `_googlecast._tcp` | 230 | `PeerBridge.swift:138` | media | Google Cast devices (Chromecast, Nest speakers) |
| 11 | `_raop._tcp` | 231 | `PeerBridge.swift:139` | media | AirPlay audio receivers (RAOP) |
| 12 | `_spotify-connect._tcp` | 232 | `PeerBridge.swift:140` | media | Spotify Connect speakers |
| 13 | `_daap._tcp` | 233 | `PeerBridge.swift:141` | media | Shared music libraries (DAAP) |
| 14 | `_dpap._tcp` | 234 | `PeerBridge.swift:142` | media | Shared photo libraries (DPAP) |
| 15 | `_companion-link._tcp` | 235 | `PeerBridge.swift:143` | media | Apple TV, HomePod and other Apple devices (Companion Link) |
| 16 | `_ipp._tcp` | 237 | `PeerBridge.swift:144` | printing | Printers (IPP) |
| 17 | `_ipps._tcp` | 238 | `PeerBridge.swift:145` | printing | Printers (IPP over TLS) |
| 18 | `_printer._tcp` | 239 | `PeerBridge.swift:146` | printing | Printers (LPD) |
| 19 | `_uscan._tcp` | 240 | `PeerBridge.swift:147` | printing | Scanners (eSCL / AirScan) |
| 20 | `_scanner._tcp` | 241 | `PeerBridge.swift:148` | printing | Scanners (Bonjour scanning) |
| 21 | `_smb._tcp` | 243 | `PeerBridge.swift:149` | file-sharing | SMB file shares |
| 22 | `_afpovertcp._tcp` | 244 | `PeerBridge.swift:150` | file-sharing | AFP file shares (older Macs, Time Capsule) |
| 23 | `_nfs._tcp` | 245 | `PeerBridge.swift:151` | file-sharing | NFS exports |
| 24 | `_webdav._tcp` | 246 | `PeerBridge.swift:152` | file-sharing | WebDAV servers |
| 25 | `_http._tcp` | 248 | `PeerBridge.swift:153` | general | Web servers and device web pages |
| 26 | `_https._tcp` | 249 | `PeerBridge.swift:154` | general | Web servers over TLS |
| 27 | `_ssh._tcp` | 250 | `PeerBridge.swift:155` | general | SSH servers |
| 28 | `_sftp-ssh._tcp` | 251 | `PeerBridge.swift:156` | general | SFTP servers |
| 29 | `_workstation._tcp` | 252 | `PeerBridge.swift:157` | general | Computers announcing themselves |

## E. Owner decisions

1. Keep or remove the HealthKit tool, its two usage keys and its entitlement
   (rows 10, 11 and the HealthKit entitlement row).
2. Keep or remove the HomeKit tool, its usage key and its entitlement
   (row 12 and the HomeKit entitlement row).
3. Keep or remove the NFC tool, its usage key, the 9 FeliCa codes, the 92 ISO
   identifiers and the NFC formats entitlement (row 1 and the NFC rows). If
   kept, decide which AIDs and FeliCa codes to trim.
4. Keep or remove Always location plus the `location` background mode (row 14
   and the `location` background-mode row).
5. Keep or narrow `NSAllowsArbitraryLoads` (ATS row): allow all HTTP, or limit
   it to local network and specific domains.
6. Trim the 29 Bonjour types to the types the owner wants the agent to reach.
7. Remove the unused Bluetooth peripheral key, `remote-notification` background
   mode and `aps-environment` entitlement in upstream cleanup, or keep them.
8. Decide whether the unsigned fork keeps the debug server and local-network
   use.
9. Decide whether a real Mac build commits a SwiftPM-generated
   `Package.resolved` after the exact pins resolve (see
   [binary-audit-prerequisites.md](binary-audit-prerequisites.md)).
