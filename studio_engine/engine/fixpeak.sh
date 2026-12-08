#!/bin/sh
# re-limit an existing render's audio (oversampled) without touching the video
ffmpeg -y -v error -i "$1" -c:v copy -af "aresample=192000,alimiter=limit=0.7:attack=1:release=50:level=false,aresample=48000" -c:a aac -b:a 192k -movflags +faststart "$1.fix.mp4" && mv "$1.fix.mp4" "$1"
