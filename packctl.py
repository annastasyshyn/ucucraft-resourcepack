#!/usr/bin/env python3
"""Build and update the ucucraft resource pack.

One command per player request: add the sound, rebuild the zip, point the server at it.
Standard library only; audio conversion needs ffmpeg on PATH.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "packctl.json")

DEFAULTS = {
    "namespace": "ucucraft",
    "pack_dir": "pack",
    "zip": "ucucraft-sounds.zip",
    "pack_format": 88,
    "sound_category": "ambient",
    "sound_folder": "area",
    "quality": 5,
    # Optional integration paths, relative to this file. Empty disables that step.
    "server_jar": "../ucucraft-countries/run/cache/mojang_26.2.jar",
    "server_properties": "../ucucraft-countries/run/server.properties",
    "countries_config": "../ucucraft-countries/run/plugins/Countries/config.yml",
    "base_url": "http://127.0.0.1:8124",
    "serve_port": 8124,
}

AUDIO_SUFFIXES = (".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus", ".aiff")


# --- paths and config -------------------------------------------------------

def load_config():
    config = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH) as handle:
            config.update(json.load(handle))
    return config


def resolve(config, key):
    value = config.get(key) or ""
    return os.path.normpath(os.path.join(HERE, value)) if value else ""


def pack_dir(config):
    return resolve(config, "pack_dir")


def assets_dir(config):
    return os.path.join(pack_dir(config), "assets", config["namespace"])


def sounds_json_path(config):
    return os.path.join(assets_dir(config), "sounds.json")


def zip_path(config):
    return resolve(config, "zip")


def slug(text):
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", text.lower())).strip("_")


def fail(message):
    print("error: " + message, file=sys.stderr)
    raise SystemExit(1)


# --- pack contents ----------------------------------------------------------

def read_sounds(config):
    path = sounds_json_path(config)
    if not os.path.exists(path):
        return {}
    with open(path) as handle:
        return json.load(handle)


def write_sounds(config, sounds):
    path = sounds_json_path(config)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        json.dump(dict(sorted(sounds.items())), handle, indent=2)
        handle.write("\n")


def write_mcmeta(config):
    path = os.path.join(pack_dir(config), "pack.mcmeta")
    meta = {"pack": {"pack_format": config["pack_format"],
                     "description": "ucucraft location sounds and textures"}}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        json.dump(meta, handle, indent=2)
        handle.write("\n")


def detect_pack_format(config):
    """Reads pack_version.resource_major out of the server jar, when one is configured."""
    jar = resolve(config, "server_jar")
    if not jar or not os.path.exists(jar):
        return None
    try:
        with zipfile.ZipFile(jar) as archive:
            version = json.loads(archive.read("version.json"))
        return int(version["pack_version"]["resource_major"])
    except (KeyError, ValueError, zipfile.BadZipFile, OSError):
        return None


def convert_audio(source, target, quality):
    if not shutil.which("ffmpeg"):
        fail("ffmpeg is not on PATH; install it or convert to .ogg yourself")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    # ffmpeg's built-in vorbis encoder only takes 2 channels, and titles are played
    # non-positionally anyway, so mono sources are upmixed rather than rejected.
    encoder = (["-c:a", "libvorbis"] if has_libvorbis()
               else ["-c:a", "vorbis", "-strict", "experimental", "-ac", "2"])
    command = ["ffmpeg", "-v", "error", "-y", "-i", source, *encoder,
               "-q:a", str(quality), "-ar", "44100", target]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        fail("ffmpeg failed: " + result.stderr.strip())


def has_libvorbis():
    result = subprocess.run(["ffmpeg", "-v", "error", "-encoders"], capture_output=True, text=True)
    return " libvorbis " in result.stdout


def audio_duration(path):
    if not shutil.which("ffprobe"):
        return None
    result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                             "-of", "default=noprint_wrappers=1:nokey=1", path],
                            capture_output=True, text=True)
    try:
        return float(result.stdout.strip())
    except ValueError:
        return None


# --- zip and server wiring --------------------------------------------------

def build(config, quiet=False):
    source = pack_dir(config)
    if not os.path.isdir(source):
        fail("pack directory is missing: " + source)
    write_mcmeta(config)
    target = zip_path(config)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for root, _, files in os.walk(source):
            for name in sorted(files):
                if name == ".DS_Store":
                    continue
                full = os.path.join(root, name)
                archive.write(full, os.path.relpath(full, source))
    digest = sha1(target)
    if not quiet:
        print("zip:  " + target)
        print("sha1: " + digest)
    return digest


def sha1(path):
    digest = hashlib.sha1()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install(config, digest=None):
    """Points server.properties at the freshly built zip."""
    path = resolve(config, "server_properties")
    if not path or not os.path.exists(path):
        return False
    digest = digest or sha1(zip_path(config))
    url = config["base_url"].rstrip("/") + "/" + os.path.basename(zip_path(config))
    values = {
        "resource-pack": url,
        "resource-pack-sha1": digest,
        "resource-pack-id": str(uuid.uuid5(uuid.NAMESPACE_URL, url)),
        "resource-pack-prompt": '{"text":"ucucraft resource pack"}',
        "require-resource-pack": "false",
    }
    lines = open(path).read().split("\n")
    seen = set()
    for index, line in enumerate(lines):
        key = line.split("=", 1)[0]
        if key in values:
            lines[index] = key + "=" + values[key]
            seen.add(key)
    lines.extend(key + "=" + value for key, value in values.items() if key not in seen)
    open(path, "w").write("\n".join(lines))
    return True


def set_country_sound(config, country, key):
    """Writes titles.sounds.by-country in the Countries config, keeping its comments."""
    path = resolve(config, "countries_config")
    if not path or not os.path.exists(path):
        return False
    lines = open(path).read().split("\n")
    entry = "      %s: %s" % (country, key) if key else None

    start = next((i for i, line in enumerate(lines) if line.startswith("    by-country:")), None)
    if start is None:
        return False
    if lines[start].strip().endswith("{}"):
        lines[start] = "    by-country:"

    end = start + 1
    while end < len(lines) and (lines[end].startswith("      ") or not lines[end].strip()):
        end += 1

    body = [line for line in lines[start + 1:end]
            if line.strip() and line.split(":")[0].strip().lower() != country.lower()]
    if entry:
        body.append(entry)
    if not body:
        lines[start] = "    by-country: {}"
    lines[start + 1:end] = body
    open(path, "w").write("\n".join(lines))
    return True


# --- commands ---------------------------------------------------------------

def cmd_add_sound(config, args):
    if not os.path.exists(args.audio):
        fail("no such file: " + args.audio)
    name = args.key or slug(args.country or os.path.splitext(os.path.basename(args.audio))[0])
    folder = args.folder or config["sound_folder"]
    event = "%s.%s" % (folder, name)
    relative = "%s/%s.ogg" % (folder, name)
    target = os.path.join(assets_dir(config), "sounds", relative)

    convert_audio(args.audio, target, args.quality or config["quality"])
    sounds = read_sounds(config)
    sounds[event] = {
        "category": args.category or config["sound_category"],
        "sounds": [{"name": "%s:%s" % (config["namespace"], relative[:-4]), "stream": False}],
    }
    write_sounds(config, sounds)

    full_key = "%s:%s" % (config["namespace"], event)
    seconds = audio_duration(target)
    print("added %s -> %s%s" % (full_key, os.path.relpath(target, HERE),
                                " (%.1fs)" % seconds if seconds else ""))

    if args.country:
        if set_country_sound(config, args.country, full_key):
            print("mapped country '%s' to %s" % (args.country, full_key))
        else:
            print("could not reach the Countries config; add it by hand:")
            print("  titles.sounds.by-country.%s: %s" % (args.country, full_key))
    finish(config, args)


def cmd_add_texture(config, args):
    if not os.path.exists(args.image):
        fail("no such file: " + args.image)
    relative = args.path if args.path.endswith(".png") else args.path + ".png"
    target = os.path.join(assets_dir(config), "textures", relative)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(args.image, target)
    print("added texture %s:%s" % (config["namespace"], relative))
    finish(config, args)


def resolve_event(sounds, config, key):
    """Accepts 'ucucraft:area.foo', 'area.foo' or plain 'foo'."""
    event = key.split(":")[-1]
    if event in sounds:
        return event
    qualified = "%s.%s" % (config["sound_folder"], event)
    if qualified in sounds:
        return qualified
    matches = [name for name in sounds if name.rsplit(".", 1)[-1] == event]
    return matches[0] if len(matches) == 1 else event


def cmd_remove(config, args):
    sounds = read_sounds(config)
    removed = False
    event = resolve_event(sounds, config, args.key)
    if event in sounds:
        for entry in sounds[event].get("sounds", []):
            name = entry["name"].split(":")[-1] if isinstance(entry, dict) else str(entry)
            path = os.path.join(assets_dir(config), "sounds", name + ".ogg")
            if os.path.exists(path):
                os.remove(path)
        del sounds[event]
        write_sounds(config, sounds)
        removed = True
        print("removed " + event)
    if args.country and set_country_sound(config, args.country, None):
        print("cleared the sound of country '%s'" % args.country)
        removed = True
    if not removed:
        fail("nothing named " + args.key)
    finish(config, args)


def cmd_list(config, args):
    sounds = read_sounds(config)
    if sounds:
        print("sounds:")
        for event, entry in sorted(sounds.items()):
            names = ", ".join(e["name"] if isinstance(e, dict) else str(e)
                              for e in entry.get("sounds", []))
            print("  %s:%s  [%s]  %s" % (config["namespace"], event,
                                         entry.get("category", "master"), names))
    else:
        print("sounds: none")

    textures = os.path.join(assets_dir(config), "textures")
    found = []
    for root, _, files in os.walk(textures):
        for name in sorted(files):
            if name.endswith(".png"):
                found.append(os.path.relpath(os.path.join(root, name), textures))
    print("textures: " + (", ".join(found) if found else "none"))

    zipped = zip_path(config)
    if os.path.exists(zipped):
        print("zip: %s (%.1f KB, sha1 %s)" % (os.path.basename(zipped),
                                              os.path.getsize(zipped) / 1024.0, sha1(zipped)))


def cmd_build(config, args):
    detected = detect_pack_format(config)
    if detected and detected != config["pack_format"]:
        print("note: server reports pack_format %d, config says %d; using the server's value"
              % (detected, config["pack_format"]))
        config["pack_format"] = detected
    digest = build(config)
    if not args.no_install and install(config, digest):
        print("server.properties updated; restart the server to hand out the new pack")


def cmd_serve(config, args):
    port = args.port or config["serve_port"]
    print("serving %s on http://127.0.0.1:%d (ctrl-c to stop)" % (HERE, port))
    subprocess.run([sys.executable, "-m", "http.server", str(port),
                    "--bind", "127.0.0.1", "--directory", HERE])


def finish(config, args):
    """Every mutating command rebuilds and re-points the server unless told not to."""
    if args.no_build:
        print("skipped the rebuild; run 'packctl.py build' when done")
        return
    digest = build(config, quiet=True)
    print("built %s (sha1 %s)" % (os.path.basename(zip_path(config)), digest))
    if not args.no_install and install(config, digest):
        print("server.properties updated; restart the server to hand out the new pack")


def main():
    config = load_config()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    subparsers = parser.add_subparsers(dest="command", required=True)

    def with_common(sub):
        sub.add_argument("--no-build", action="store_true", help="do not rebuild the zip")
        sub.add_argument("--no-install", action="store_true",
                         help="do not touch server.properties")
        return sub

    add = with_common(subparsers.add_parser("add-sound", help="add or replace a sound"))
    add.add_argument("audio", help="source audio (mp3, wav, ogg, ...)")
    add.add_argument("--country", help="country that gets this sound on entry")
    add.add_argument("--key", help="sound name; defaults to the country or file name")
    add.add_argument("--folder", help="folder inside the pack, default 'area'")
    add.add_argument("--category", help="sound category, default 'ambient'")
    add.add_argument("--quality", type=int, help="ogg quality 0-10, default 5")
    add.set_defaults(func=cmd_add_sound)

    texture = with_common(subparsers.add_parser("add-texture", help="add a texture file"))
    texture.add_argument("image", help="source .png")
    texture.add_argument("path", help="path inside textures/, e.g. item/banner.png")
    texture.set_defaults(func=cmd_add_texture)

    remove = with_common(subparsers.add_parser("remove", help="remove a sound"))
    remove.add_argument("key", help="sound key, with or without the namespace")
    remove.add_argument("--country", help="also clear this country's mapping")
    remove.set_defaults(func=cmd_remove)

    listing = subparsers.add_parser("list", help="show what the pack contains")
    listing.set_defaults(func=cmd_list)

    build_parser = subparsers.add_parser("build", help="rebuild the zip and print its sha1")
    build_parser.add_argument("--no-install", action="store_true",
                              help="do not touch server.properties")
    build_parser.set_defaults(func=cmd_build)

    serve = subparsers.add_parser("serve", help="host the zip for the server to fetch")
    serve.add_argument("--port", type=int)
    serve.set_defaults(func=cmd_serve)

    args = parser.parse_args()
    args.func(config, args)


if __name__ == "__main__":
    main()
