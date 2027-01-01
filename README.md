# LampLab

The [Autonomous Lamp](https://github.com/autonomous-ai/physical-ai) as a complete CAD model, an exploded / assembly viewer,
and a MuJoCo simulator with reinforcement-learned control.

**Videos and the full STEP file** are on the [releases page](https://github.com/Utsav92/lamplab/releases/latest):
the launch film (bright and dark cuts), the 30 s ball demo and `LampLab_complete.step.zip`.

![RoboLamp launch film](docs/preview.jpg)

First time, on an Apple-silicon Mac with Python 3.12:

```sh
git clone https://github.com/Utsav92/lamplab && cd lamplab
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Then:

```sh
./run.sh                       # then open http://127.0.0.1:8799
```

| Tab | What you can do |
|---|---|
| Explode | Slide the lamp apart, click parts, drag them off and back, or scatter all 40 and rebuild it |
| Assemble | 13 build steps, forwards or backwards |
| Wiring | Power, data and audio connections drawn between the parts |
| Play (RL) | The trained policy in live physics: drag the ball, shove the arm, or take over with sliders |
| Live | Talk to the lamp, dance, light shows, reminders, wellbeing nudges, camera and microphone, record |
| Studio | 14 characters and rooms, show, quiz and escape room, tutor, home events and alerts, air, agent news, teach a gesture |

MuJoCo's own viewer: `.venv/bin/mjpython play.py look` (or `reach`).

## The companion (Live and Studio)

Everything runs on this Mac. No cloud service or API key is used.

| Piece | What does it |
|---|---|
| Chat, many languages | Qwen3 4B (MLX), which also picks the actions |
| Seeing, homework help | Qwen2.5-VL 3B; linear equations are checked exactly in `app/lamp/tutor.py` |
| Voice | macOS `say` voices |
| Face, mood, wave | MediaPipe models in `models/` |
| Music, doorbell, sudden noise | signal analysis in the page (`app/web/live.js`) |
| Motion | the official recordings (played as offsets from standing), generated dances, the trained `look` policy |

**Models:** the two Qwen models are read from `~/AgentMac/.build/models-app`. If that folder is removed, put
`qwen3-4b/` and `qwen2.5-vl-3b/` in `models/` or set `LAMPLAB_MODELS`. Without them only the buttons and a few exact
commands work.

**Voice input** (the Talk button) needs MLX Whisper weights in `models/whisper/`; they are not included.

**Your content:** `app/content/characters.json`, `knowledge/*.md`, `household.json`, `quiz.json`, `escape.json`,
`show.json`. The businesses in the sample notes are made up. New skills: a `.py` file in `app/skills/`.

**Agents:** `tools/notify.py "tests passed"` makes the lamp announce it. Tasks you give the lamp are queued at
`GET /tasks`; nothing runs them by itself.

**Home Assistant** (only tried against a stand-in server): start with `HA_URL`, `HA_TOKEN` and
`HA_ENTITIES='{"living_room_light": "light.lounge"}'`. Otherwise the devices are simulated.

**Music:** six original tracks synthesised in the page, or your own files (mp3, m4a, wav...) kept in `build/music/`.

**iPhone remote:** `./run.sh --phone`, then scan the code under *Live → iPhone remote* (same Wi-Fi). It serves one page on
port 8800 and accepts music, dance, light and chat commands that carry the code. It is plain HTTP: use it on a network
you trust. Without `--phone` nothing is reachable from outside this Mac. Delete `build/.phone_code` for a new code.

**Checks:** `.venv/bin/python tests/test_companion.py`

**Not real:** air readings and home events are simulated; the lamp does not know who a face belongs to; guard mode
logs visits but does not message anyone; the desk objects it finds are at fixed places in the sim, not found by vision.

## Files

| File | |
|---|---|
| `build/LampLab_complete.step` | every part, named; open in Fusion 360, FreeCAD and the like (download it from the release) |
| `build/lamp_parts.glb` | the same parts for Blender or the web (units: mm) |
| `build/bom.csv` | parts list |
| `build/sim/lamp.xml` | MuJoCo model |
| `build/policies/` | trained weights, training logs, `evaluation.json` |

Tasks: **look** aims the light at the ball; **reach** brings the spot 10 cm in front of the LED ring to the ball.

## Rebuild and retrain

```sh
.venv/bin/python cad/build.py          # CAD -> STEP, GLB, parts.json
.venv/bin/python sim/build_mjcf.py     # -> MuJoCo model
OMP_NUM_THREADS=1 .venv/bin/python sim/train.py look  --steps 5000000     # a few minutes on an M5 Pro
OMP_NUM_THREADS=1 .venv/bin/python sim/train.py reach --steps 7000000
.venv/bin/python sim/evaluate.py
```

Change the rewards or tasks in `sim/lamp_env.py`.

## What is real and what is assumed

- **From the official CAD:** printed parts, the five STS3215 servos, bearings, Orange Pi 4 Pro, servo adapter, amplifier,
  LED ring, jacks, one button. 
- **Placeholders modelled here** (listed in `components.md` but absent from the CAD): camera, 4 touch pads, 2 speakers,
  2 microphones / audio adapter, buck converter, fan, reset button, privacy switch, touch controller. Their shapes are
  typical module sizes and their positions are chosen by us. **Do not print mounts or order from these dimensions.**
- **Not modelled:** cables, screws, the base touch strip, the optional air sensor, the steel ballast disc, the PCBs' own
  artwork (see the upstream `hardware/pcb` for Gerbers).
- **Pose:** the neck and head of the CAD assembly are turned 45.7° about the wrist axis to match the official simulator.
- **Physics:** joint axes come from upstream `lamp.model.json`; masses, inertia, servo gains, friction and joint limits
  are estimates. Upstream says the shoulder, elbow and roll signs have not been measured on a real lamp.
- **Sim to real is untested.** The policies have only ever run in this simulator. Before trying one on hardware, check
  each joint's sign and limits by hand, at low speed.
- The policies are told where the ball is (or the person, or an object). They do not find it in the camera image.

## Credits

CAD, wiring notes and joint data: `autonomous-ai/physical-ai` (Apache-2.0), commit in `vendor/UPSTREAM_COMMIT`,
copy of the licence in `vendor/LICENSE`. three.js (MIT) in `app/web/vendor`.

## Launch film

`film/` makes `~/Desktop/RoboLamp_launch.mp4` (150 s, 1920x1080). The lamp's motion and light come from this simulator;
the Unitree G1 (MuJoCo Menagerie, BSD-3) is keyframed choreography, not a walking controller. Recognising the robot,
the dialogue and the home, air and agent events are scripted. Effects, titles and hologram cards are added after
rendering. Furniture and textures are from Poly Haven (CC0). The film's voices are Kokoro-82M (Apache-2.0).

    cd film                                    # set UE_ROOT and MENAGERIE (MuJoCo Menagerie) if not in the default places
    ../.venv/bin/python get_assets.py          # once
    /Applications/Blender.app/Contents/MacOS/Blender -b -P blender_join.py
    ../.venv/bin/python choreo.py && ../.venv/bin/python scene.py
    # build LampFilm with Unreal 5.8, run import_ue.py in UnrealEditor-Cmd (-run=pythonscript)
    ./render.sh $PWD/out/frames
    python revoice.py                          # Kokoro voices; needs mlx-audio, misaki[en] and espeak
    ../.venv/bin/python sound.py && ../.venv/bin/python post.py
