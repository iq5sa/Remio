#!/bin/bash
# Plays what the screen broadcast sent in its test, and checks the picture and the sound.
# Usage: ios/check-cast.sh <iphone.ts>   Needs ffmpeg.
set -euo pipefail
file=$1

streams=$(ffprobe -v error -show_entries stream=codec_name,profile,width,height,sample_rate,channels -of compact=p=0:nk=1 "$file" | tr '\n' ' ')
errors=$(ffmpeg -v error -i "$file" -f null - 2>&1 | head -5)
loudest=$(ffmpeg -i "$file" -vn -af volumedetect -f null - 2>&1 | sed -n 's/.*max_volume: \(.*\) dB/\1/p')
gap=$(ffprobe -v error -select_streams v -show_entries packet=pts_time -of csv=p=0 "$file" \
  | awk -F, 'NR > 1 && $1 - last > most { most = $1 - last } { last = $1 } END { printf "%.2f over %d pictures", most, NR }')

# The brightness, from 0 to 255, of a 40 pixel square at a time and place
light() {
  ffmpeg -v error -i "$file" -frames:v 1 -vf "select=gte(t\\,$1),crop=40:40:$2:$3,format=gray,scale=1:1" -f rawvideo - | od -An -tu1 | tr -d ' \n'
}
upright="side $(light 0.5 200 430), top $(light 0.5 780 200), bottom $(light 0.5 780 660)"
turned="left $(light 1.6 300 430), right $(light 1.6 1260 430), above $(light 1.6 780 10)"

echo "::notice title=Broadcast::$streams| longest wait $gap | loudest $loudest dB | upright: $upright | turned: $turned | errors: ${errors:-none}"

[[ -z $errors && $streams == *h264*1600*900* && $streams == *aac*44100*2* ]]
awk -v level="$loudest" -v gap="${gap%% *}" 'BEGIN { exit !(level > -20 && gap < 0.5) }'
read -r side top bottom <<<"$(tr -cd '0-9 ' <<<"$upright")"
(( side < 30 && top > 180 && bottom < 130 ))
read -r left right above <<<"$(tr -cd '0-9 ' <<<"$turned")"
(( left < 130 && right > 180 && above < 30 ))
