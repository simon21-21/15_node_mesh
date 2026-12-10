"""Keep the ESP32 GCC linker map path ASCII in a Windows Unicode project.

The Arduino framework expands BUILD_DIR to an absolute Unicode path. The
Windows ld.exe shipped with this toolchain cannot open that map filename,
although the same file is accessible using an ASCII path relative to the
project. This hook changes only the map argument, preserving its destination.
"""
import os

Import("env")  # noqa: F821 - exported by PlatformIO/SCons

if os.name == "nt":
    project_dir = env.subst("$PROJECT_DIR")  # noqa: F821
    map_file = os.path.join(env.subst("$BUILD_DIR"), env.subst("$PROGNAME") + ".map")  # noqa: F821
    try:
        map_argument = os.path.relpath(map_file, project_dir)
    except ValueError:  # A custom build directory can be on another drive.
        map_argument = map_file
    if not map_argument.isascii() and map_file.isascii():
        map_argument = map_file
    if not map_argument.isascii():
        raise RuntimeError("Use an ASCII build_dir name for the Windows ESP32 linker map")
    map_argument = map_argument.replace("\\", "/")
    original_flags = env.get("LINKFLAGS", [])  # noqa: F821
    fixed_flags = []
    for flag in original_flags:
        if str(flag).startswith(("-Wl,-Map=", "-Wl,--Map=")):
            fixed_flags.append('-Wl,-Map="%s"' % map_argument)
        else:
            fixed_flags.append(flag)
    env.Replace(LINKFLAGS=fixed_flags)  # noqa: F821
