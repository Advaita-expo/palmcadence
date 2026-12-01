# PalmCadence

PalmCadence controls the Windows desktop with webcam hand gestures and English voice commands. Move the cursor with your palm, pinch to click, and ask the voice assistant to open apps, search Google, or read the weather and news. Gesture tracking and speech recognition run on your PC.

## Screenshots

The interface screenshots use an illustrated hand and example Chrome profiles.

![PalmCadence hand tracking with a demo hand and landmarks](screenshots/hand-tracking.png)

![PalmCadence numbered Chrome profile chooser with example profiles](screenshots/chrome-profile-chooser.png)

![PalmCadence gesture keyboard with letters, arrows, and editing keys](screenshots/gesture-keyboard.png)

## Start

On a 64-bit Windows 10 or 11 PC with Git installed, paste this into **Command Prompt**. Run it from the folder where you want to keep PalmCadence.

```bat
git clone https://github.com/Advaita-expo/palmcadence.git && cd /d palmcadence && Run-PalmCadence.cmd
```

On first launch the script installs the dependencies, downloads both models, and builds the speech helper. If Python 3.13 with Tcl/Tk is missing, the script uses WinGet to install it for your Windows user. Allow a few minutes for the first setup. For later launches, run `Run-PalmCadence.cmd` from the same folder or double-click it.

If you already cloned PalmCadence and a model download was interrupted, run this from the existing folder.

```bat
git pull --ff-only && Run-PalmCadence.cmd
```

1. Wait for the PalmCadence window to open.
2. Click **Start hands**. The large camera preview appears as soon as the webcam sends video. Wait for hand tracking to finish loading, then show your whole hand and move your palm slightly.
3. Relax your fingers or lower your hand to reposition. Open your hand again to continue moving from the same cursor location.
4. Press **Ctrl + Alt + F9** to pause from another app, or click **Pause** in PalmCadence. **Stop camera** turns off the webcam.

| Action | Gesture |
| --- | --- |
| Move | Open your hand and move your palm. A short, quick motion moves the pointer farther. |
| Click | Aim with an open hand, then tap your thumb and index finger together while keeping another finger extended. Two quick pinches can double-click. |
| Drag | Pinch thumb and index and hold until **Dragging** appears, then move your palm. Open the pinch to drop. |
| Right-click | Aim, pinch thumb and middle finger, and release quickly. |
| Scroll | Aim at the window, make a V with two fingers, then move your hand slightly up or down and hold it there. Relax your fingers or return to the starting position to stop. |

Use **Find cursor** to show the ring briefly while paused. Choose **Settings → Pointer speed → Fast** if you want the same motion to move the pointer farther. Stop the camera before choosing another webcam in **Settings**.

## Voice commands

Click **Turn on voice** and wait for **Listening**. Try **“Jarvis, open Calculator,” “Show me the keyboard,” “Open Chrome,”** or **“Close Chrome.”** Jarvis confirms app launches aloud. If a command is unclear, check **Edit what Jarvis heard**. You can correct the text and select **Run command**, or give the command again. If the microphone meter stays still while you speak, choose a different input under **Settings → Microphone**. PalmCadence loads additional Start-menu apps in the background. Closing an app asks one matching window to close normally, so it can still ask you to save your work.

Say **“Search Google for restaurants near me”** in one phrase, or say **“Search Google”** and answer when Jarvis asks what to search for. PalmCadence opens results in your selected Chrome profile or the default browser. **“Open YouTube,” “Open Gmail,”** and **“Open Google Maps”** also work.

Ask **“What’s the weather in Mumbai?”** for current conditions from Open-Meteo. Jarvis asks which city if you leave it out. Say **“Read me the latest news,” “India news,”** or **“World news”** for headlines from NDTV.com. Ask **“What is photosynthesis?”** for a short Wikipedia answer. Online answers appear on screen and are spoken aloud. Select the source button or say **“Open the source”** to see where the answer came from.

Say **“Scroll down”** or **“Scroll up”** for a short scroll in the active window. Say **“Keep scrolling down”** or **“Keep scrolling up”** to continue, and **“Stop scrolling”** to stop. Changing the active window also stops a continuous scroll.

Say **“Move cursor left,” “Move cursor right,” “Move cursor up,”** or **“Move cursor down”** to move the pointer. Say **“Click,” “Double click,”** or **“Right click”** to act at the pointer. Say **“Close this window”** or **“Minimize this window”** to act on the active app. **“Find cursor”** highlights the pointer, and **“Open PalmCadence”** brings PalmCadence forward while it is minimized.

Voice works while PalmCadence is running, including when hand control is paused or the webcam is off. Say **“Stop listening”** or click **Turn off voice** when you’re done. Whisper recognizes English on your PC using the bundled model. Windows provides the spoken replies, and PalmCadence pauses listening while Jarvis speaks. Live answers and web searches use your internet connection.

PalmCadence tries to find a working camera automatically and brightens dark frames. When it can see your hand, the preview says **Hand detected** and draws the landmarks. If you have multiple cameras, stop the preview before choosing one under **Settings → Webcam**. If Windows blocks access, check **Settings → Privacy & security → Camera**, enable camera access for desktop apps, and retry. Windows restricts simulated mouse input on elevated windows and the secure desktop.

## Run or build from source

Use 64-bit Python 3.13 with Tk on Windows.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\Get-Models.ps1
.\Build-VoiceHelper.ps1
.\.venv\Scripts\python.exe app.py
```

Run PyInstaller from the project folder to build the standalone Windows executable.

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --distpath release --workpath .build\bundle PalmCadence.spec
```

The setup script downloads the MediaPipe Hand Landmarker and whisper.cpp English model from their upstream hosts and verifies their SHA-256 checksums. [MediaPipe Hand Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker) · [Whisper model file](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small.en-q5_1.bin)


## Keyboard and Chrome profiles

Select **Keyboard**, hold your thumb and ring finger together for about a second, or say **“Jarvis, show keyboard.”** Select a text field in another app and pinch each key with your thumb and index finger. **Hide** closes the keyboard.

Say **“Jarvis, open Chrome.”** If Chrome has several profiles, Jarvis asks which one you want and displays a numbered list. Try **“Go with the second one”** or **“Use my work profile.”** Ask **“What are my options?”** to hear some choices, or say **“Give me a second”** for more time. If a name matches more than one profile, Jarvis asks which number you mean. You can also select a profile on screen or say **“Cancel.”**

Say **“Jarvis, open Chrome profile two”** to open that profile in one command. The **Chrome profile** menu also lets you set which profile to use for Google searches. Chrome reuses your existing local profiles.

Turn on voice and wait for **Listening**. You can say **“Jarvis”** before your command or give the command by itself. Use the numbered profiles when names sound similar.
