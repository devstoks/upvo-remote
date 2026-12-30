<p align="center"><img src="docs/imagens/icone.png" width="128" alt="Upvo remote icon"></p>
<h1 align="center">Upvo remote</h1>
<p align="center">
  <b>Your PS5, wherever you are.</b><br>
  Play from a Mac, Windows PC or Android phone: from another room, away from home, or without internet.<br>
  Alone or with up to three friends, with no PSN login.
</p>
<p align="center"><b>🇧🇷 100% made in Brazil, by a Brazilian developer.</b></p>
<p align="center">
  <a href="https://github.com/devstoks/upvo-remote/releases/latest"><b>Download the latest version</b></a> ·
  <a href="#installation">Install</a> · <a href="#how-to-use-it">How to use it</a> · <a href="#latency">Latency</a> · <a href="#troubleshooting">Troubleshooting</a>
</p>
<p align="center">
  Made by <b>Theeus</b>: <a href="https://upvo-remote-site.vercel.app">Website</a> · <a href="https://www.youtube.com/@o.theeus">YouTube</a> · <a href="https://x.com/distopkis">X</a> · <a href="README.pt-BR.md">Leia em português</a>
</p>

![Upvo remote's main menu on a computer](docs/images/desktop-home.png)

> [!WARNING]
> **Beta, for a PS5 that is already jailbroken.** This project includes no jailbreak and no games.
> Tested on firmware 14.23, with three friends playing at the same time.

## Contents
- [Why it exists](#why-it-exists)
- [What it does](#what-it-does)
- [Latency](#latency)
- [What you need](#what-you-need)
- [Installation](#installation)
- [How to use it](#how-to-use-it): [your own PS5](#play-on-your-own-ps5) · [away from home](#play-away-from-home) · [with friends](#play-with-friends)
- [What each screen does](#what-each-screen-does): [computer](#on-the-computer) · [PS5](#on-the-ps5) · [Android](#on-android)
- [Keyboard and mouse](#keyboard-and-mouse)
- [Troubleshooting](#troubleshooting)
- [How it works](#how-it-works)
- [Privacy and security](#privacy-and-security)
- [What has been tested](#what-has-been-tested)
- [For developers](#for-developers)
- [Made in Brazil](#made-in-brazil)
- [Credits and licenses](#credits-and-licenses)

## Why it exists
Sony's Remote Play needs a PSN account and serves one device at a time. Upvo remote changes that on a jailbroken PS5.
There are four ways to play, all of them with a local profile and no PSN login:

1. **From another room:** the TV is taken, so you carry on in the bedroom over your home network.
2. **Away from home:** the PS5 stays on at home and you play from wherever you are.
3. **Without internet:** if it goes down, turn on **Local mode**. The router is enough, for games that run offline.
4. **With friends on the same PS5**, each in their own home, as if everybody were on the couch with a controller.

## What it does

| | |
| --- | --- |
| **Remote play** | Up to 1080p at 60 fps, in H.264 or HEVC, with sound, microphone, rumble and adaptive triggers |
| **No PSN** | Pairing happens between the app and your PS5 |
| **Away from home** | A direct, encrypted connection through Orbit Link, with no VPN. On most networks, with no router setup |
| **Local mode** | Only needs the router, even if the router has no internet |
| **Friends** | Up to 3 guests, each with their own controller, approved by you |
| **Screen for everybody** | Each friend chooses between seeing the screen and using only the controller |
| **Quality** | The owner picks one of four, from 540p to 1080p, and each person adjusts what they see on their own screen |
| **In-game hub** | The game opens inside the app, with screen, controls, sound and quality at hand. In full screen only a small button is left |
| **Permissions** | Take away and give back anybody's controller, keyboard or mouse, or remove them |
| **Updates** | The app finds and installs new versions by itself. The computer app updates the PS5 too |

## Latency
Latency is what decides whether playing at a distance feels right, so it is measured here in two ways.

### In a real match
Three friends played at the same time on a PS5 with firmware 14.23, **two of them from another Brazilian state**.

- The delay was practically unnoticeable while playing.
- The PS5 was on **Wi-Fi, not on a cable**, and that caused some fluctuation at times. A cable on the PS5 is the first thing to improve.

This is how it felt to the people playing. It was not measured with a camera.

### In the lab
Measured with version 0.11.0, with **three friends watching and playing at once** through the real encrypted tunnel. The internet is simulated: 12 ms each way, 50 Mbps of upload and 0.5% of packets lost.

| Quality | Picture, typical | Picture, 95% within | Controls, typical | Controls, 95% within |
| --- | --- | --- | --- | --- |
| **Minimum**, 540p | 13 ms | 14 ms | 17 ms | 21 ms |
| **Recommended**, 720p | 15 ms | 16 ms | 18 ms | 21 ms |
| **High**, 720p | 14 ms | 15 ms | 17 ms | 21 ms |
| **Excellent**, 1080p | 14 ms | 14 ms | 17 ms | 21 ms |

All of them held 60 fps. Taking away the 12 ms of the network itself, Upvo remote added **about 1 to 3 ms to the picture**.

On harder networks, still with three friends, in Recommended:

| Network | Picture, typical | Picture, 95% within | Controls, typical |
| --- | --- | --- | --- |
| 25 ms each way | 28 ms | 29 ms | 31 ms |
| 2% of packets lost | 15 ms | 17 ms | 17 ms |
| Only 15 Mbps of upload | 21 ms | 33 ms | 17 ms |

**What these numbers include:** from the moment the PS5 helper has a picture until each friend has all of it, and from a friend's stick until the PS5 side.
**What they leave out:** the PS5 making the picture, the friend's device decoding it, and the monitor or TV. The full delay you feel is therefore higher.

You can repeat it with [`tools/latency`](source/orbit-play-0.8.1/tools/latency/run.sh).

### How to get the lowest latency
- **Put the PS5 on a cable.** It helps the most. For friends, a cable or 5 GHz Wi-Fi.
- **Leave upload to spare** on the owner's side: about 4 Mbps per friend in Recommended. See [the four qualities](#picture-quality-for-friends).
- **Pause downloads and uploads** in the owner's home during the match.
- **Keep everybody on the latest version**, on the PS5 and on each friend's device.

## What you need

| Device | Requirement |
| --- | --- |
| **PS5** | Jailbreak loaded and a way to open payloads, such as Payload Manager. Tested on firmware **14.23** with ElNino |
| **Mac** | Apple chip (M1 or newer) and macOS 15 or newer |
| **Windows** | Windows 10 or 11, 64-bit |
| **Android** | Android 7 or newer, ARM processor. **The Android app is only in Portuguese for now** |
| **Network** | The first time, the PS5 and the app on the same network. A cable or 5 GHz Wi-Fi keeps the picture steadier |
| **Internet** | To play away from home or with friends. Each friend watching uses about **4 Mbps of the owner's upload**, or more if the owner [raises the quality](#picture-quality-for-friends). If there isn't enough, the quality goes down by itself |

A controller is optional: you can play with a keyboard and mouse on the computer, or with on-screen buttons on the phone.

## Installation
Download from [Releases](https://github.com/devstoks/upvo-remote/releases/latest). The file names end like this:

| File | For |
| --- | --- |
| `macos-arm64.zip` | Mac |
| `windows-x64.zip` | Windows |
| `android.apk` | Android |
| `upvo-remote-helper-….elf` | PS5 |

**Mac**
1. Open the zip and drag **Upvo remote** to **Applications**.
2. Open the app. If the Mac blocks it, go to **System Settings > Privacy & Security > Open Anyway**. The app doesn't have Apple's paid signature.
3. Allow access to the **local network**. Without it the app can't find the PS5.

**Windows**
1. Extract the whole folder from the zip and open `UPVORemote.exe`.
2. If SmartScreen warns you, choose **More info > Run anyway**.
3. The first time you join a friend's PS5, Windows asks whether the app may use the network. Choose **Yes**. It asks once, and the same question undoes an old block.

**Android**
1. Open the APK and allow installs from that source when Android asks.

**PS5**
1. Load the jailbreak and log in to the profile you want to play with.
2. Open the `.elf` file with Payload Manager. Or let the computer app send it, with **Start helper on PS5**.
3. The TV shows the **PS5's address** and a **6-digit code**. The **Upvo remote** icon appears on the home screen.

The helper (the program that runs on the PS5) has to be opened again every time the console restarts, after the jailbreak.
To make that automatic, turn on **Start the helper by itself on the PS5**, under **My PS5 > Profile & connection options**.

## How to use it

### Play on your own PS5
1. Leave the helper open on the PS5.
2. On the computer, open **My PS5**, type the PS5's address and choose **Find console**. On Android, tap **Conectar meu PS5** (Connect my PS5).
3. Type the 6-digit code from the TV. It is asked only the first time.
4. Choose **Pair locally** (on Android, pairing is automatic).
5. Choose **Start playing** or, on Android, **Jogar** (Play).

If the app says the profile doesn't have Remote Play yet, it offers to set it up.

> [!CAUTION]
> Account setup is experimental. If the app offers to create a local ID, saves that already exist in that profile
> may become unreachable. Use a new profile, or one with no important saves.

### Play away from home
1. **At home**, only once: on the computer, open **My PS5 > Play away from home > Turn on**. On Android, tap **Fora de casa** (Away from home).
2. Away from home, open the app and play as usual.

The PS5 has to be **on, online and with the helper open**. It doesn't answer in Rest Mode.

### Play with friends

**The PS5's owner**
1. On the PS5, open **Upvo remote > Friends**. On the computer, the same code is under **Invite**.
2. Send the code to your friend. Each code is for **one person**; once it is used, another one appears.
3. When the request arrives, choose **Allow**, on the TV or in the computer app.

**The friend**
1. Open Upvo remote and choose **Join a friend's PS5**.
2. Type your name and the code. It works from **any internet connection**.
3. Once approved, choose **See the screen** or **Controller only**. You can change it later.
4. Press the **PS** button and choose who you are: a profile that isn't the owner's, or a guest.

> [!IMPORTANT]
> **To play on the TV while friends see the screen, you need a second profile on the PS5.** Remote Play logs in with one profile,
> turns off the controller that was using it, and stops if somebody takes that profile back. That is how the PS5 works. The next steps prepare it.

#### Prepare the screen's profile (once)
<a id="preparar-o-perfil-da-tela-uma-vez"></a>

1. Create a user on the PS5, for example **Remote**, with no login passcode, and log in to it. If you already have another user, that one will do.
2. With it open, go to **Upvo remote > Friends**. If **Use for the screen** appears, choose it. If the page asks, restart the PS5, load the jailbreak and the helper, and log in to **Remote** once more.
3. Wait for the notice that the friends' screen is ready. It comes by itself.
4. Press **PS** and go back to **your** profile. The page should say **The screen is ready with the profile Remote**.

From then on, play on the TV with your own profile. Friends should pick neither your name nor Remote.

The PS5 takes four controllers: for example, one person at the TV and three at a distance.

> [!TIP]
> If the owner also plays from a distance, let the friends join **before** choosing Start playing. The PS5 serves one direct
> player at a time: if the owner starts first, friends are told that the screen is in use until the owner leaves and starts again.

## What each screen does

### On the computer

**Main menu.** Everything for day to day: play on your PS5, join a friend's, see who is on yours and turn on Local mode. The picture is at the top of this page.

**Screen.** It appears in the menu while you play. The game opens inside the app, with a hub under it.

![The game's screen with the hub](docs/images/desktop-screen.png)

| In the hub | What it does |
| --- | --- |
| **Screen**, **Controls** and **Sound** | Turn each one on and off without leaving the game |
| **Quality** | How sharp the picture is. See [Picture quality for friends](#picture-quality-for-friends) |
| **Controls guide** | Shows the keys and buttons |
| **Separate window** | Moves the game to a window of its own. The app remembers your choice |
| **Full screen** | Only the game, with a small button at the top that opens the hub |
| **Leave** | Ends the stream or leaves your friend's PS5 |

**My PS5.** Connects the app to your PS5 in three steps.

| 1. Find | 2. Trust | 3. Play |
| --- | --- | --- |
| ![The console's address](docs/images/desktop-console-1-find.png) | ![The code from the TV](docs/images/desktop-console-2-code.png) | ![Ready to play](docs/images/desktop-console-3-ready.png) |
| Type the address shown on the TV. **Start helper on PS5** sends and opens the console's program | Type the 6 digits from the TV. The PS5 remembers this computer | **Start playing** opens the game's screen. You can choose a game that opens with it |

- **Not at home? Set up from anywhere:** connects without ever having been on the PS5's network, with a code from the console's **Play away from home** page.
- **Profile & connection options:** start the helper by itself, restore the account, ports, **Export diagnostics** and forget connections.

**Friends.** At the top, join somebody else's PS5. Below, look after who is on yours.

![The Friends page](docs/images/desktop-friends.png)

- The three buttons beside each name allow or block the **controller**, **keyboard** and **mouse**.
- **Show the screen to friends** decides whether they can see the picture.

| Invite | Request to join |
| --- | --- |
| ![A code for a friend](docs/images/desktop-invite.png) | ![Jamie wants to join](docs/images/desktop-request.png) |
| The next friend's code, ready to copy | Appears when somebody wants to join your PS5 |

| The question when joining | On a friend's PS5 |
| --- | --- |
| ![See the screen or controller only](docs/images/desktop-friend-question.png) | ![The controller working](docs/images/desktop-friend-playing.png) |
| **Controller only** is for those who already see the TV, or the picture some other way | Use a controller connected to the computer, or the keyboard with the app in front. The screen can be turned on at any time |

#### Picture quality for friends
The owner chooses, and it applies to everybody: under **Friends**, in the hub, or on the PS5's Friends page.

![Choosing the quality](docs/images/desktop-quality.png)

| Option | Picture | Owner's upload, per friend |
| --- | --- | --- |
| **Minimum** | 540p, 1.3 Mbps | about 2 Mbps |
| **Recommended** (default) | 720p, 3 Mbps | about 4 Mbps |
| **High** | 720p, 6 Mbps, HEVC | about 7 Mbps |
| **Excellent** | 1080p, 10 Mbps, HEVC | about 11 Mbps |

If the connection can't take it, the quality goes down by itself. HEVC is used only when everybody watching can open it.

**Only on your screen.** On their own computer, each person also chooses between **Light** (540p at 30 fps, for a slow computer), **Same as the PS5** and **Sharper**. It changes neither the others' picture nor the internet used: the PS5 sends one picture for everybody.

**On your own PS5,** when you play alone, the same button changes the picture that comes from the console, from 540p to 1080p, without leaving the game.

**Settings > Picture.** For when you play alone: resolution, frame rate, codec, bitrate, picture format, sound, rumble and triggers. Also automatic reconnection and turning the PS5 off when you stop.

![Picture settings](docs/images/desktop-picture.png)

**Settings > Controls.** Change the keys, aim with the mouse, check that the controller was recognized and change what each button does.

![Controls settings](docs/images/desktop-controls.png)

**Settings > App.** Language, Local mode and updates. **Get PS5 helper** saves the `.elf` file for you to send yourself.

![App settings](docs/images/desktop-app-settings.png)

### On the PS5
Open the **Upvo remote** icon on the console's home screen, with the helper already running.

| Local connection | Friends |
| --- | --- |
| ![Address and code](docs/images/ps5-home.png) | ![Requests and invite](docs/images/ps5-friends.png) |
| The address and code to connect **your own** computer or phone. Don't give this code to anybody | The **friend's** code, who asked to join and who is playing. Here you allow, pause, remove, choose the quality and turn the screen on or off for everybody |

| Play away from home | Trusted computers |
| --- | --- |
| ![A code for another network](docs/images/ps5-away.png) | ![Saved devices](docs/images/ps5-computers.png) |
| Makes a code to connect **your own** computer from another network | Shows how many devices get in without a code. **Forget computers** takes everybody's access away |

### On Android
<sub>The Android app is only in Portuguese for now. These pictures are illustrations made with the app's own texts, colors and measures, and may differ slightly from the phone.</sub>

| Home | Connect my PS5 | A friend's PS5 |
| --- | --- | --- |
| ![Home on Android](docs/imagens/android-inicio.png) | ![Connecting on Android](docs/imagens/android-meu-ps5.png) | ![Joining a friend's PS5](docs/imagens/android-amigo.png) |
| Play, join a friend's PS5, Local mode, play away from home, picture and updates | The address and 6-digit code shown on the TV | Your name and your friend's code |

| The question when joining | The on-screen controller |
| --- | --- |
| ![See the screen or controller only](docs/imagens/android-pergunta.png) | ![The controller on the phone](docs/imagens/android-controle.png) |
| Choose between **Ver a tela** (See the screen) and **Só o controle** (Controller only) | Every button of the controller. A controller connected to the phone works too. With the screen open, the game appears behind the buttons |

**Hub.** Tap the Upvo symbol at the top, or use Android's back gesture. It has the screen, the buttons, their transparency and the way out.

![The hub on Android](docs/imagens/android-hub.png)

## Keyboard and mouse
These are the default keys on the computer. Change them under **Settings > Controls**.

| Key | Action | Key | Action |
| --- | --- | --- | --- |
| Arrows | D-pad | W A S D | Left stick |
| Enter, Space or click | ✕ | I J K L | Right stick |
| Esc, Backspace or right click | ○ | C / V | L3 / R3 |
| Z / X | □ / △ | O / R | Options / Create |
| Q / E | L1 / R1 | P | PS button |
| 1 / 3 | L2 / R2 | Tab or middle click | Touchpad |

While you play: **M** microphone, **N** sound, **B** picture format, **T** mini player, **F** statistics, **F1** controls guide and **F2** releases the mouse.

## Troubleshooting
<a id="problemas-comuns"></a>

| What happens | What to do |
| --- | --- |
| The app can't find the PS5 | Check that the helper is open and that both are on the same network. On a Mac, see **System Settings > Privacy & Security > Local Network** |
| I opened the icon on the PS5 and nothing loads | The helper isn't running. Open the `.elf` again with Payload Manager |
| The friend's code doesn't work | Each code works once and for a short time. On the PS5, under **Friends**, choose **New code** |
| The friend's code doesn't appear | The PS5 needs internet to make the code |
| From far away, the code works but it doesn't connect | The two internet connections couldn't reach each other directly. On the PS5's router, turn on **UPnP** or open port **UDP 41701** to the PS5's address. If your provider uses **CGNAT**, ask for a public IP |
| Windows asks whether Upvo remote may use the network | Choose **Yes**. It asks once, in the name of netsh, a tool of Windows itself. If you said no before, join your friend's PS5 again and answer **Yes** |
| "Windows protected your PC" | The app has no digital signature. If you downloaded it from the [official page](https://github.com/devstoks/upvo-remote/releases/latest), choose **More info > Run anyway**. Updates made by the app don't go through this warning |
| The antivirus deleted a file | Don't turn the antivirus off. Check the SHA-256 on the release page and send the file for [Microsoft's analysis](https://www.microsoft.com/wdsi/filesubmission) |
| Friends can only join after the owner opens the app on the computer | Update the PS5 helper to 0.10.2 or newer: before that, it could stay offline after Rest Mode |
| "The owner is streaming straight from this PS5" | The owner chooses **Leave** in the hub and then **Start playing** again |
| A friend's controls feel late | It is almost always the picture that arrives late. See [how to get the lowest latency](#how-to-get-the-lowest-latency) |
| The screen takes long to open | [Prepare a profile just for it](#prepare-the-screens-profile-once): it then stays open while there are friends in the room. **Record**, on the PS5, shows how long each step took |
| The friend's screen doesn't open | The controller keeps working. On the PS5, open **Record** right after: it says at which step it stopped. If the helper closes because of the screen, it opens with the screen off next time; turn it on again under Friends |
| My controller turns off when a friend opens the screen, or the screen drops when I log in on the TV | The screen is using your profile. [Prepare a profile just for it](#prepare-the-screens-profile-once) |
| A player that nobody controls appears | It is the controller that Remote Play creates. Since 0.9.5, one of the friends gets it. Update the PS5 helper |
| The game doesn't tell the players apart | Each person has to press **PS** and choose a different profile |
| The picture freezes or loses quality | Alone, lower the bitrate under **Settings > Picture**. With friends, go back to **Recommended** or **Minimum**. A cable or 5 GHz Wi-Fi helps too |
| The friends' picture is blocky | The owner can choose **High** or **Excellent** under [Picture quality for friends](#picture-quality-for-friends), with upload to spare |
| "Remote Play connected" stays on the screen | It is the PS5's own notice. To take it off games, open **Settings > System > Remote Play** on the console and turn on **Hide Remote Play Connection Status**. Sony says it appears when another user is logged in: when you play alone, logging the other profiles out should remove it from the home screen too |
| The app doesn't update itself on the Mac | It has to be in the Applications folder |

If that doesn't solve it, [open an issue](https://github.com/devstoks/upvo-remote/issues) with a photo of the PS5's **Record** page, or with the file from **My PS5 >
Profile & connection options > Export diagnostics**. Read the file before you post it, and **never** post the 6-digit code.

## How it works

```mermaid
flowchart LR
  subgraph PS5
    U[The PS5's Remote Play]
    H[Upvo remote's helper]
  end
  D[Owner's app] <-- "picture and controls" --> U
  D <-- "pairing and approval" --> H
  H <-- "screen for everybody" --> U
  A1[Friend 1] <-- "own controller and screen" --> H
  A2[Friend 2] <-- "own controller and screen" --> H
  S[(Orbit Link server)] -. "only introduces the devices" .- H
  S -.- A1
  S -.- A2
```

- **The helper** reads the open profile and gets the Remote Play PIN inside the console. That is why no PSN login is needed.
- **Each friend** becomes a virtual controller that the PS5 sees as a separate DualSense.
- **The screen for everybody** exists because Remote Play serves one device: the helper is that device, and passes the video (540p to 1080p, 60 fps) on to whoever wants to see it.
- **Orbit Link** introduces the devices to each other. After that, picture and controls go directly between them, encrypted.

Details of the friends mode are in [docs/SALA.md](docs/SALA.md) (in Portuguese), and of the protocol in [protocol.md](source/orbit-play-0.8.1/ps5/docs/protocol.md).

## Privacy and security
- No account, no ads and no data collection. The app only asks GitHub which version is the latest, and on the computer you can turn that off.
- Pairings and keys stay on your device and on your PS5.
- The **6-digit code** gives owner access. The **friend's code** only lets somebody *ask* to join. Don't mix them up.
- On your home network, the app talks to the helper over plain HTTP. Use a network you trust.
- Whoever paired directly on your local network keeps the Remote Play key, and removing them from the friends list doesn't erase that key.
- Away from home, the app uses Orbit Link's public server for now (`link.orbitplay.dev`), which this project doesn't run.
- Updates come from this repository and are installed only if the file matches the published size and SHA-256.

## What has been tested

| | Status |
| --- | --- |
| Playing from a Mac and Android, at home and away | Worked on a PS5 on 14.23 with ElNino |
| Three friends at the same time, two from another state | Worked on the same PS5, on Wi-Fi. See [Latency](#latency) |
| Friends joining from a Mac, Windows and phones, with the screen for everybody | Worked on the same PS5 |
| The four qualities and the screen inside the app, from 0.10.0 and 0.11.0 | Simulated tests. HEVC and 1080p for friends still to be confirmed on the console |
| The PS5 coming back online after losing the network, and the Firewall question, from 0.10.2 | Simulated tests; still to be confirmed on the console and on Windows |
| Long-distance connection | Depends on each person's network. Some providers block direct connections |
| Other firmwares | Not tested by this project |

## For developers

| Folder | What is in it |
| --- | --- |
| `source/orbit-play-0.8.1/app` | Computer app (Python and Qt) |
| `source/orbit-play-0.8.1/ps5` | PS5 helper (C) |
| `source/orbit-play-0.8.1/link` | Orbit Link (Rust) |
| `source/orbit-play-0.8.1/tools/latency` | The latency tests |
| `source/orbit-android` | Android app, as changes on top of Momiji |
| `source/chiaki` | The Remote Play library used by the screen for everybody |
| `source/vpad` | Virtual controllers |
| `source/brand` | Brand and icons |
| `docs`, `logs` | Documentation, and build and test records |

```sh
./build-mac.sh                                        # PS5 helper, with Docker open
./source/orbit-android/build-apk.sh --instalar        # APK, installing what is missing with Homebrew first
make -C source/orbit-play-0.8.1/ps5 test              # helper tests, no console needed
make -C source/orbit-play-0.8.1/ps5 test-screen       # the real video receiver, with memory checks
./publicar.sh                                         # publishes the current version on GitHub
```

- The Mac and Windows apps are put together by [`app/tools/repack.py`](source/orbit-play-0.8.1/app/tools/repack.py) from the official Orbit Play 0.8.1 releases, which bring the video engine already compiled.
- The key that signs the APK is in `~/.orbit-mobile`, outside the repository. Without it, Android refuses to update the app: keep a copy.
- The `original-0.8.1` tag keeps Orbit Play unchanged, for comparison.

## Made in Brazil
🇧🇷 Upvo remote is a 100% Brazilian project. It is made in Brazil by Theeus, and tested with friends in different Brazilian states.
It stands on open-source projects by people from other countries, credited below.

Follow the project on [YouTube](https://www.youtube.com/@o.theeus) and [X](https://x.com/distopkis). Problems and ideas are welcome in [Issues](https://github.com/devstoks/upvo-remote/issues), in English or Portuguese.

## Credits and licenses
Upvo remote is a modified version of [Orbit Play](https://github.com/saawant12/orbit-play-ps5), with an Android app based on [Momiji](https://github.com/yazanj082/momiji).
It exists only because of these projects: **Orbit Play** (saawant12), **Momiji** (Yazan Jarrar), **Chiaki** (Florian Märkl),
**chiaki-ng** (Street Pea), **chiaki-py** (Rothen), **PS5 Payload SDK** (John Törnblom and contributors) and **ps5-wireless-pads**
(AngelLopezTorres, X-F1REBALL-X and sinfiltros). The full list, with how each one is used and its license, is in [CREDITS.md](CREDITS.md).
Support for firmware 14.23 came from EchoStretch's work on the SDK. None of these authors endorses this version.

The code follows the licenses of the projects it comes from: the apps are **AGPL-3.0**; the helper and Orbit Link's engine are
**GPL-3.0-or-later**, and the Chiaki library inside the helper is **AGPL-3.0**. The text is in [LICENSE](LICENSE) and in each part's folder.

"PlayStation", "PS5" and "DualSense" are trademarks of Sony Interactive Entertainment, which has no connection with this project.
Use it only on a console of your own, and respect the laws of your country.
