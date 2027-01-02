# Tab completion for joodtv and tvvlc (zsh). Load it from ~/.zshrc, after compinit:
#   source /path/to/completions/joodtv.zsh

_tvvlc() {
  # After a link or restart, offer subtitle files
  if (( CURRENT == 3 )) && [[ "$words[2]" == (restart|*://*) ]]; then
    _files -g '*.(#i)(srt|ass|ssa|vtt|sub)(-.)'
    return
  fi
  (( CURRENT == 2 )) || return 1

  local -a commands
  commands=(
    'restart:start the last link again, optionally with a subtitle file'
    'status:show what VLC is doing'
    'stop:close VLC'
    'help:show usage'
  )

  _describe 'tvvlc command, or a quoted link' commands
}
compdef _tvvlc tvvlc


# Tab completion for joodtv
_joodtv() {
  local -a commands
  if (( CURRENT == 2 )); then
    commands=(
      'gui:open the app'
      'now:what the TV is doing'
      'key:press a remote key'
      'vol:show or set the volume (30, +5, -5)'
      'seek:go to 12\:30 or 50%, or jump +30 / -30'
      'pause:pause or resume'
      'next:next track or episode'
      'prev:previous track or episode'
      'on:wake the TV'
      'off:put the TV to sleep'
      'sleep:turn the TV off after some minutes'
      'scene:list scenes, or run one'
      'apps:list the apps on the TV'
      'app:open an app by name'
      'close:close an app by name'
      'hide:hide an app, keeping its data'
      'show:show a hidden app again'
      'hidden:list the hidden apps'
      'yt:search YouTube'
      'open:open a link on the TV'
      'vlc:play a link in VLC, with an optional subtitle'
      'just:play a link in Just Player'
      'player:show or choose the player (vlc, just)'
      'cast:play a file from this Mac on the TV'
      'share:share a folder and play it on the TV'
      'type:type text on the TV'
      'send:copy a file to the TV'
      'shot:save a screenshot'
      'mirror:show and control the TV in a window'
      'iphone:get the TV ready to show an iPhone screen'
      'find:look for TVs on this network'
      'connect:connect to a TV by IP address'
      'disconnect:disconnect the TV'
      'devices:list connected devices'
      'free:close idle background apps'
      'reboot:restart the TV'
      'help:show usage'
    )
    _describe 'joodtv command' commands
    return
  fi

  case "$words[2]" in
    key) (( CURRENT == 3 )) && compadd up down left right ok back home menu settings source play \
           next previous rewind forward stop volup voldown mute chup chdown power sleep wake \
           assistant subtitles info delete ;;
    scene) (( CURRENT == 3 )) && compadd -- ${(f)"$(joodtv scene 2>/dev/null)"} ;;
    seek) (( CURRENT == 3 )) && compadd -- +30 -30 +60 -60 0:00 25% 50% 75% ;;
    sleep) (( CURRENT == 3 )) && compadd 15 30 45 60 90 off ;;
    player) (( CURRENT == 3 )) && compadd vlc just ;;
    vlc) (( CURRENT == 4 )) && _files -g '*.(#i)(srt|ass|ssa|vtt|sub)(-.)' ;;
    cast) (( CURRENT == 3 )) && _files -g '*.(#i)(mp4|m4v|mkv|webm|avi|mov|ts|m2ts|mpg|mpeg|wmv|flv|3gp|mp3|m4a|aac|flac|wav|ogg|opus|wma)(-.)' ;;
    share) (( CURRENT == 3 )) && _files -/ ;;
    send) _files ;;
    shot) (( CURRENT == 3 )) && _files ;;
  esac
}
compdef _joodtv joodtv
