"""Example skill: copy this file to add your own. It appears in the UI and the brain can call it."""
import random

NAME = "fortune"
DESCRIBE = "tell a silly desk fortune"


def run(lamp, args):
    lamp.say(random.choice(["A tidy cable is in your future.", "The bug is on the line you trust most.",
                            "Someone will praise your lighting."]), emotion="curious", move="tilt")
