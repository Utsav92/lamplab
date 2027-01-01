"""Part catalogue: every logical part of the Lamp, which joint link it rides on, when it is assembled
and where it flies to in the exploded view.

Frame used everywhere below (and in the GLB): millimetres, Y up, +X = the way the lamp faces at rest,
+Z = toward the RJ45 side.  `explode` is the offset of the part in the fully exploded view.
"""

STEPS = [
    ("Base shell", "Start with the printed base shell, open side down on a soft cloth."),
    ("Base yaw servo", "Seat servo ID 1 in the middle of the base. Set its ID and centre it before mounting."),
    ("Compute and drive boards", "Mount the Orange Pi 4 Pro, the bus servo adapter and the amplifier on their standoffs."),
    ("Ports and power", "Fit the 12 V DC jack, USB-C, the RJ45 extender and the 12 V to 5 V buck converter."),
    ("Controls and audio", "Add speakers, USB microphones, buttons, privacy switch, touch controller and fan."),
    ("Turntable", "Thrust bearing first, then the swivel onto the yaw servo horn."),
    ("Shoulder", "Servo ID 2 into the swivel, two 6804 bearings, then the lower arm."),
    ("Elbow", "Servo ID 3 and two 6804 bearings, then the upper arm."),
    ("Wrist pitch", "Servo ID 4 and its cap at the top of the upper arm."),
    ("Neck", "U bracket and neck shell onto the wrist pitch horn."),
    ("Head and roll", "Servo ID 5, then the printed shade."),
    ("Head electronics", "LED ring, camera board, diffuser and the touch pads. Route wires through the neck."),
    ("Close up", "Daisy-chain the servo bus, smoke test, then screw on the base cap."),
]

# id: (name, category, link, step index, explode (x,y,z), mass g, description)
# category: printed | actuator | bearing | electronics | hardware
P = {}
def p(pid, name, cat, link, step, explode, mass, desc):
    P[pid] = dict(id=pid, name=name, category=cat, link=link, step=step, explode=list(explode), mass=mass, desc=desc)

p("base_shell", "Base shell", "printed", "base", 0, (0, -90, 0), 260, "3D printed body of the base with speaker grilles.")
p("base_cap", "Base cap", "printed", "base", 12, (0, -190, 0), 110, "Bottom lid of the base.")
p("servo1", "Servo 1: base yaw (STS3215)", "actuator", "base", 1, (0, 20, 0), 55, "Feetech STS3215 serial bus servo, about 30 kg·cm at 12 V, 4096 counts per turn.")
p("sbc", "Orange Pi 4 Pro", "electronics", "base", 2, (60, 55, -190), 75, "Single board computer (4 or 6 GB). Runs the senses, the brain and the servo bus.")
p("servo_board", "Bus Servo Adapter (A)", "electronics", "base", 2, (200, 45, 90), 18, "Waveshare USB to TTL servo bus board. Drives all five servos in a daisy chain.")
p("amp", "PAM8610 stereo amplifier", "electronics", "base", 2, (-190, 45, -100), 15, "Class D audio amplifier, fed from 12 V.")
p("dc_jack", "12 V DC jack", "electronics", "base", 3, (-190, 0, 0), 6, "Barrel jack for the 12 V 5 A adapter.")
p("usb_c", "USB-C socket", "electronics", "base", 3, (-190, 0, -80), 4, "Panel mounted USB-C.")
p("rj45", "RJ45 extender", "electronics", "base", 3, (-190, 0, 90), 30, "Brings the Ethernet port to the outside of the base.")
p("button_user", "User button", "electronics", "base", 4, (210, 30, 0), 3, "Primary 6 mm button, header pin 35.")
p("thrust_bearing", "Thrust bearing AXK4565", "bearing", "base", 5, (0, 75, 0), 25, "Carries the weight of the arm so the yaw servo only has to turn it.")

p("swivel", "Swivel turntable", "printed", "swivel", 5, (0, 110, 0), 90, "Turns about the base yaw axis and holds the shoulder servo.")
p("servo2", "Servo 2: shoulder (STS3215)", "actuator", "swivel", 6, (0, 115, 150), 55, "Shoulder pitch.")
p("bearing_shoulder", "Shoulder bearings 6804 ×2", "bearing", "swivel", 6, (0, 115, -130), 36, "20×32×7 mm ball bearings either side of the shoulder.")
p("lower_arm", "Lower arm", "printed", "lower_arm", 6, (-70, 170, 0), 85, "First arm link, shoulder to elbow.")
p("servo3", "Servo 3: elbow (STS3215)", "actuator", "upper_arm", 7, (-150, 190, 150), 55, "Elbow pitch.")
p("bearing_elbow", "Elbow bearings 6804 ×2", "bearing", "upper_arm", 7, (-150, 190, -130), 36, "20×32×7 mm ball bearings either side of the elbow.")
p("upper_arm", "Upper arm", "printed", "upper_arm", 7, (-60, 255, 0), 80, "Second arm link, elbow to wrist.")
p("servo4", "Servo 4: wrist pitch (STS3215)", "actuator", "upper_arm", 8, (-40, 270, 150), 55, "Nods the head.")
p("servo_cap", "Wrist servo cap", "printed", "upper_arm", 8, (-40, 270, -140), 14, "Cover for the wrist servo.")
p("neck_bracket", "Neck U bracket", "printed", "neck", 9, (-20, 315, -70), 18, "Joins the wrist pitch horn to the neck.")
p("neck", "Neck", "printed", "neck", 9, (-20, 325, 70), 22, "Neck shell.")
p("servo5", "Servo 5: head roll (STS3215)", "actuator", "head", 10, (0, 385, 0), 55, "Tilts the head sideways.")
p("shade", "Head shade", "printed", "head", 10, (70, 340, 0), 150, "The lamp shade.")
p("head_cover", "Light cover / mount", "printed", "head", 11, (300, 340, 0), 12, "Centre piece in front of the ring.")
p("led_ring", "WS2812B 32 LED ring", "electronics", "head", 11, (180, 340, 0), 22, "Addressable RGB ring on SPI (header pin 19). Current capped in software.")

# ---- not in the official CAD: modelled here from typical module sizes (placeholders, positions are ours)
p("camera", "USB camera board", "electronics", "head", 11, (235, 340, 0), 12, "UVC camera, 78° field of view, in the middle of the ring.")
for i in range(4):
    p("touch%d" % (i + 1), "Head touch pad %d (TTP223)" % (i + 1), "electronics", "head", 11, (170, 420, -120 + 80 * i), 2, "Capacitive petting sensor on the inside of the shade. Run at 3.3 V only.")
p("speaker_l", "Speaker 3 W (left)", "electronics", "base", 4, (0, 30, 210), 18, "Driven by the PAM8610.")
p("speaker_r", "Speaker 3 W (right)", "electronics", "base", 4, (-110, 30, 190), 18, "Driven by the PAM8610.")
p("mic_voice", "USB microphone (voice)", "electronics", "base", 4, (170, 110, -110), 8, "Jieli USB dual mic module with noise cancelling.")
p("usb_audio", "USB audio adapter (mic + DAC)", "electronics", "base", 4, (170, 110, 30), 14, "C-Media adapter: sensing mic in, line out to the amplifier.")
p("buck", "Buck converter 12 V to 5 V (MP2482)", "electronics", "base", 3, (-110, 105, -190), 9, "Powers the Orange Pi, the LED ring and the fan.")
p("fan", "5 V fan", "electronics", "base", 4, (-60, 130, 160), 9, "Cools the computer.")
p("button_reset", "Reset button", "electronics", "base", 4, (210, 30, -60), 3, "Hold 5 s for factory reset, header pin 37.")
p("mute_switch", "Mic privacy switch", "electronics", "base", 4, (210, 30, 60), 3, "Slide switch, header pin 11. Mutes mic, camera and speaker.")
p("touch_ctrl", "MPR121 touch controller", "electronics", "base", 4, (90, 120, 170), 4, "12 electrode I²C controller (0x5A) for the base touch strip.")

MODELLED = {"camera", "touch1", "touch2", "touch3", "touch4", "speaker_l", "speaker_r", "mic_voice", "usb_audio",
            "buck", "fan", "button_reset", "mute_switch", "touch_ctrl"}

# give the small parts inside the base more room around each other when exploded
for part in P.values():
    if part["link"] == "base" and part["category"] == "electronics":
        part["explode"][0] *= 1.45
        part["explode"][2] *= 1.45
