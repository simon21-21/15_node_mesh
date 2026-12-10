"""Execute real C++ sensor decoding/serialization on a simulated Modbus bus."""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class SensorUnitsTests(unittest.TestCase):
    def test_longterm_checkpoint_roundtrip(self):
        compiler = shutil.which("cl") or shutil.which("clang++") or shutil.which("g++")
        if compiler is None:
            self.skipTest("A host C++ compiler is required for checkpoint execution")
        with tempfile.TemporaryDirectory() as directory:
            executable = pathlib.Path(directory) / "longterm_model.exe"
            source = str(ROOT / "tests/native/longterm_model.cpp")
            if pathlib.Path(compiler).stem.lower() == "cl":
                args = [compiler, "/nologo", "/std:c++17", "/EHsc", "/W4",
                        f"/I{ROOT / 'include'}", source, f"/Fe:{executable}"]
            else:
                args = [compiler, "-std=c++17", "-Wall", "-Wextra", "-I",
                        str(ROOT / "include"), source, "-o", str(executable)]
            build = subprocess.run(args, cwd=directory, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace")
            self.assertEqual(0, build.returncode, build.stdout + build.stderr)
            run = subprocess.run([str(executable)], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace")
            self.assertEqual(0, run.returncode, run.stdout + run.stderr)
            self.assertIn("tests passed", run.stdout)

    def test_oselm_expiry_and_single_baseline(self):
        compiler = shutil.which("cl") or shutil.which("clang++") or shutil.which("g++")
        if compiler is None:
            self.skipTest("A host C++ compiler is required")
        with tempfile.TemporaryDirectory() as directory:
            executable = pathlib.Path(directory) / "oselm_policy.exe"
            source = str(ROOT / "tests/native/oselm_policy.cpp")
            if pathlib.Path(compiler).stem.lower() == "cl":
                args = [compiler, "/nologo", "/std:c++17", "/EHsc", "/W4",
                        f"/I{ROOT / 'include'}", source, f"/Fe:{executable}"]
            else:
                args = [compiler, "-std=c++17", "-Wall", "-Wextra", "-I",
                        str(ROOT / "include"), source, "-o", str(executable)]
            build = subprocess.run(args, cwd=directory, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace")
            self.assertEqual(0, build.returncode, build.stdout + build.stderr)
            run = subprocess.run([str(executable)], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace")
            self.assertEqual(0, run.returncode, run.stdout + run.stderr)
            self.assertIn("tests passed", run.stdout)

    def test_modbus_sgf_frames(self):
        compiler = shutil.which("cl") or shutil.which("clang++") or shutil.which("g++")
        if compiler is None:
            self.skipTest("A host C++ compiler is required")
        with tempfile.TemporaryDirectory() as directory:
            executable = pathlib.Path(directory) / "modbus_frames.exe"
            sources = [str(ROOT / "tests/native/modbus_frames.cpp"),
                       str(ROOT / "src/ModbusRtuMaster.cpp"),
                       str(ROOT / "src/SensorDrivers.cpp")]
            if pathlib.Path(compiler).stem.lower() == "cl":
                args = [compiler, "/nologo", "/std:c++17", "/EHsc", "/W4",
                        "/D_CRT_SECURE_NO_WARNINGS", f"/I{ROOT / 'tests/native'}",
                        f"/I{ROOT / 'include'}", *sources, f"/Fe:{executable}"]
            else:
                args = [compiler, "-std=c++17", "-Wall", "-Wextra", "-I",
                        str(ROOT / "tests/native"), "-I", str(ROOT / "include"),
                        *sources, "-o", str(executable)]
            build = subprocess.run(args, cwd=directory, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace")
            self.assertEqual(0, build.returncode, build.stdout + build.stderr)
            run = subprocess.run([str(executable)], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace")
            self.assertEqual(0, run.returncode, run.stdout + run.stderr)
            self.assertIn("tests passed", run.stdout)

    def test_driver_and_wire_roundtrip(self):
        compiler = shutil.which("cl") or shutil.which("clang++") or shutil.which("g++")
        if compiler is None:
            self.skipTest("A host clang++/g++ is required for C++ unit verification")
        with tempfile.TemporaryDirectory() as directory:
            for legacy in (0, 1):
                with self.subTest(legacy=legacy):
                    executable = pathlib.Path(directory) / f"sensor_units_{legacy}.exe"
                    sources = [str(ROOT / "tests/native/sensor_units.cpp"),
                               str(ROOT / "src/SensorDrivers.cpp"),
                               str(ROOT / "src/AdaptiveAcquisition.cpp"),
                               str(ROOT / "src/VibrationControl.cpp"),
                               str(ROOT / "src/InclinationControl.cpp")]
                    if pathlib.Path(compiler).stem.lower() == "cl":
                        args = [compiler, "/nologo", "/std:c++17", "/EHsc", "/W4",
                                "/D_CRT_SECURE_NO_WARNINGS",
                                f"/DWTVB_LEGACY_UNITS={legacy}",
                                f"/I{ROOT / 'tests/native'}", f"/I{ROOT / 'include'}",
                                *sources, f"/Fe:{executable}"]
                    else:
                        args = [compiler, "-std=c++17", "-Wall", "-Wextra",
                                f"-DWTVB_LEGACY_UNITS={legacy}",
                                "-I", str(ROOT / "tests/native"),
                                "-I", str(ROOT / "include"), *sources,
                                "-o", str(executable)]
                    build = subprocess.run(args, cwd=directory, capture_output=True,
                                           text=True, encoding="utf-8", errors="replace")
                    self.assertEqual(0, build.returncode, build.stdout + build.stderr)
                    run = subprocess.run([str(executable)], capture_output=True,
                                         text=True, encoding="utf-8", errors="replace")
                    self.assertEqual(0, run.returncode, run.stdout + run.stderr)
                    self.assertIn("tests passed", run.stdout)
