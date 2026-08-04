# ucucraft-resourcepack

The server's resource pack — custom sounds and textures — plus `packctl.py`, the tool that
maintains it. A player asks for a sound for their country; the admin runs one command.

```
./packctl.py add-sound ~/uploads/new-area2.mp3 --country "Mali Nalisniki"
```

That converts the audio to Ogg Vorbis, drops it into the pack, registers the sound event,
maps the country to it in the Countries config, rebuilds the zip and points
`server.properties` at the new SHA-1. Restart the server and the next player to join gets it.

Standard library Python only. Audio conversion needs `ffmpeg` on PATH.

## Commands

| Command | What it does |
| --- | --- |
| `add-sound <audio> [--country NAME] [--key NAME] [--folder F] [--category C] [--quality 0-10]` | Converts and registers a sound. The key defaults to the country name, else the file name. |
| `add-texture <image> <path>` | Copies a `.png` to `assets/<namespace>/textures/<path>`. |
| `remove <key> [--country NAME]` | Deletes a sound and its file; `--country` also clears that country's mapping. |
| `list` | Sounds, textures and the current zip with its SHA-1. |
| `build` | Rebuilds the zip and updates `server.properties`. |
| `serve [--port]` | Hosts this folder over HTTP so the server can fetch the zip. |

Every command that changes the pack rebuilds and re-points the server automatically. Pass
`--no-build` to batch several changes, or `--no-install` to leave `server.properties` alone.

Sounds are played non-positionally, so mono sources are upmixed to stereo (also required by
ffmpeg's built-in vorbis encoder). Install `libvorbis` support in ffmpeg for better quality —
the tool uses it automatically when present.

## Layout

```
pack/
  pack.mcmeta                                  written on every build
  assets/ucucraft/sounds.json                  sound events
  assets/ucucraft/sounds/area/<name>.ogg       audio
  assets/ucucraft/textures/<path>.png          textures
ucucraft-sounds.zip                            build output, served to clients
packctl.json                                   paths and defaults
```

A sound added as `area/new_area2.ogg` becomes the event `ucucraft:area.new_area2`, which is
what plugins name — the Countries config under `titles.sounds.by-country`, or any Area a
plugin hands to Titles.

## packctl.json

| Key | Meaning |
| --- | --- |
| `namespace` | Asset namespace, i.e. the part before the colon in a key. |
| `pack_format` | Written into `pack.mcmeta`. `build` reads the real value from `server_jar` when it can and tells you if they differ. |
| `sound_folder`, `sound_category`, `quality` | Defaults for `add-sound`. |
| `server_jar` | Server jar to read `pack_format` from. Optional. |
| `server_properties` | Updated with the pack URL, SHA-1 and id. Empty disables that. |
| `countries_config` | Countries `config.yml` whose `titles.sounds.by-country` gets edited. Comments are preserved. |
| `base_url` | Where clients fetch the zip. The file name is appended. |
| `serve_port` | Port for `serve`. |

## Hosting

`./packctl.py serve` runs a local HTTP server on 127.0.0.1 — enough for testing on the same
machine. For real players, host the zip somewhere they can reach, set `base_url` to it, and
copy the zip there after each build; the SHA-1 in `server.properties` must match the file
that is actually served, so always publish and update together.
