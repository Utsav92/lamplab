#!/bin/sh
# render.sh OUTDIR [START END STEP]   - plays the film in Unreal off screen and saves 1920x1080 frames
cd "$(dirname "$0")"
F="$PWD"
mkdir -p "$1"
"${UE_ROOT:-$HOME/EUreal/UE_5.8}"/Engine/Binaries/Mac/UnrealEditor-Cmd "$F/LampFilm/LampFilm.uproject" -game -RenderOffscreen \
  -ResX=1920 -ResY=1080 -ForceRes -unattended -nosplash -nosound -benchmark -fps=25 -deterministic \
  -FilmDir="$F/out" -FilmOut="$1" -Start=${2:-0} -End=${3:-0} -Step=${4:-1} -abslog="$F/out/render.log" $EXTRA > /dev/null 2>&1
