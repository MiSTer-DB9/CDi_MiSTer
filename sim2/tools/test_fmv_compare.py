#!/usr/bin/env python3
"""Focused integration checks for the CPU FMV diagnostic."""
import shutil
import subprocess
import tempfile
import unittest
import re
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from sil.fmv_frames import frames_and_recent
from sil.machine import checkpoint_fmv_history, validate_fmv_summary

SIM = Path(__file__).resolve().parents[1]


class FmvComparisonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("ffmpeg") or not shutil.which("c++"):
            raise unittest.SkipTest("ffmpeg and c++ required")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.binary = cls.root / "compare"
        subprocess.run(["c++", "-std=c++17", "-O2", str(SIM / "tools/compare_fmv.cpp"),
                        str(SIM / "imgwrite.cpp"), "-lpng", "-o", str(cls.binary)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_compare_and_reject_ambiguous_frames(self):
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            root = Path(tmp)
            output, cpu = root / "output", root / "cpu"
            output.mkdir()
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=64x48:rate=25", "-frames:v", "8", "-c:v",
                            "mpeg1video", "-g", "12", "-bf", "2", "-f", "mpeg1video",
                            str(output / "fmv_m1v_00.bin")], check=True)
            log = root / "stderr.log"
            log.write_text("Writing to 0/fmv_m1v_00.bin\n")
            command = [self.binary, output, log, cpu]
            subprocess.run(command, check=True, capture_output=True, timeout=10)
            reference = root / "ffmpeg.bmp"
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(output / "fmv_m1v_00.bin"),
                            "-frames:v", "1", str(reference)], check=True)
            with Image.open(reference) as expected, Image.open(cpu / "fmv_00_000.bmp") as actual:
                difference = ImageChops.difference(expected.convert("RGB"), actual.convert("RGB"))
                self.assertLess(max(ImageStat.Stat(difference).mean), 5)
            identities = [("I", 0), ("B", 1), ("B", 2), ("P", 3), ("B", 4), ("B", 5)]
            lines = ["Writing to 0/fmv_m1v_00.bin"]
            for i, (kind, temporal) in enumerate(identities):
                name = f"fmv_00_{i:03}.bmp"
                shutil.copy(cpu / name, output / name)
                lines.append(f"FMV Writing 0/{name} at Fifo Level 0 at Frame Level 0 0 0 {kind} {temporal}")
            bmp = output / "fmv_00_002.bmp"
            data = bytearray(bmp.read_bytes()); data[-1] ^= 1; bmp.write_bytes(data)
            log.write_text("\n".join(lines) + "\n")
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("changed_pixels=1 max_channel_delta=1", result)
            self.assertIn("matched=5 unmatched_cpu=1 unmatched_fpga=1", result)
            # The unique surrounding metadata sequence can disambiguate a
            # repeated identity; the extra FPGA record remains unmatched.
            log.write_text(log.read_text() + lines[1] + "\n")
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("matched=5 unmatched_cpu=1 unmatched_fpga=2", result)
            self.assertIn("errors=0", result)  # Only trailing frames are unmatched.
            # A missing FPGA record leaves a hole in the CPU picture sequence.
            log.write_text("\n".join(lines[:3] + lines[4:]) + "\n")
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("ERROR: unmatched CPU frame between matches", result)
            self.assertIn("FMV_SUMMARY matched=4 different=0 errors=1", result)
            # Damaged metadata can leave an unmatched picture on both sides.
            bad = lines.copy()
            bad[3] = bad[3].rsplit(" ", 1)[0] + " 999"
            log.write_text("\n".join(bad) + "\n")
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("ERROR: unmatched CPU frame between matches", result)
            self.assertIn("ERROR: unmatched FPGA frame between matches", result)
            self.assertRegex(result, r"FMV_SUMMARY matched=4 different=0 errors=[2-9]\d*")
            (output / "fmv_m1v_00.bin").write_bytes(b"not an MPEG stream")
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("missing sequence header", result)

    def test_log_tracks_indexed_and_legacy_frames(self):
        log = self.root / "frames.log"
        log.write_text("FMV Writing 0/fmv_000.bmp at Fifo Level 0\n"
                       "Written video_005.png\n"
                       "FMV Writing 0/fmv_01_000.bmp at Fifo Level 0\n"
                       "Written video_006.bmp\n")
        frames, recent = frames_and_recent(log)
        self.assertEqual(frames, ["fmv_000.bmp", "fmv_01_000.bmp"])
        self.assertEqual(recent[5], (["fmv_000.bmp"], "png"))
        self.assertEqual(recent[6], (frames, "bmp"))

    def test_checkpoint_history_uses_exact_boundary_and_rejects_resets(self):
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            root = Path(tmp)
            parent = root / "parent.m1v"
            parent.write_bytes(b"\x00\x00\x01\xb3header\x00\x00\x01\x00picture")
            stream = root / "fmv_m1v_00.bin"
            stream.write_bytes(b"continuationEXTRA")
            log = root / "stderr.log"
            log.write_text("FMV checkpoint trace=0 bytes=12\n")
            history = checkpoint_fmv_history(root, log, root, parent)
            self.assertEqual(history.read_bytes(), parent.read_bytes() + b"continuation")
            log.write_text("FMV restart continued trace=0 bytes=0\nFMV checkpoint trace=0 bytes=12\n")
            self.assertIsNone(checkpoint_fmv_history(root, log, root, parent))
            log.write_text("FMV restart continued trace=0 bytes=4\nFMV checkpoint trace=0 bytes=12\n")
            self.assertIsNone(checkpoint_fmv_history(root, log, root, parent))
            log.write_text("FMV checkpoint trace=0 bytes=999\n")
            self.assertIsNone(checkpoint_fmv_history(root, log, root, parent))

    def test_decoder_uses_checkpoint_history(self):
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            root = Path(tmp)
            output, cpu = root / "output", root / "cpu"
            output.mkdir()
            stream = output / "fmv_m1v_00.bin"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=64x48:rate=25", "-frames:v", "8", "-c:v",
                            "mpeg1video", "-g", "12", "-bf", "2", "-f", "mpeg1video",
                            str(stream)], check=True)
            data = stream.read_bytes()
            history = root / "history.m1v"
            log = root / "stderr.log"
            log.write_text("Writing to 0/fmv_m1v_00.bin\n")
            subprocess.run([self.binary, output, log, cpu], check=True,
                           capture_output=True, timeout=10)
            for i, (kind, temporal) in enumerate([("I", 0), ("B", 1), ("B", 2), ("P", 3), ("B", 4)]):
                name = f"fmv_00_{i:03}.bmp"
                shutil.copy(cpu / name, output / name)
                with log.open("a") as f:
                    f.write(f"FMV Writing 0/{name} at Fifo Level 0 at Frame Level 0 0 0 {kind} {temporal}\n")
            history.write_bytes(data[:len(data)//2])
            stream.write_bytes(data[len(data)//2:])
            command = [self.binary, output, log, cpu, history]
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("using checkpoint history", result)
            self.assertIn("FMV_SUMMARY matched=5 different=0 errors=0", result)
            log.write_text(log.read_text() + "FMV restart continued trace=0 bytes=0\n")
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertNotIn("using checkpoint history", result)

    def test_summary_requires_enough_exact_matches(self):
        self.assertEqual(validate_fmv_summary("FMV_SUMMARY matched=20 different=0 errors=0\n", 0), 20)
        for report, status in [
            ("FMV_SUMMARY matched=19 different=0 errors=0\n", 0),
            ("FMV_SUMMARY matched=20 different=1 errors=0\n", 0),
            ("FMV_SUMMARY matched=20 different=0 errors=1\n", 0),
            ("FMV_SUMMARY matched=20 different=0 errors=0\n", 1),
            ("missing", 0),
        ]:
            with self.assertRaises(ValueError):
                validate_fmv_summary(report, status)

    def test_repeated_gops_compare_damaged_and_missing_middle_pictures(self):
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            root = Path(tmp)
            output, cpu = root / "output", root / "cpu"
            output.mkdir()
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=64x48:rate=25", "-frames:v", "60", "-c:v",
                            "mpeg1video", "-g", "12", "-bf", "2", "-f", "mpeg1video",
                            str(output / "fmv_m1v_00.bin")], check=True)
            log = root / "stderr.log"
            log.write_text("Writing to 0/fmv_m1v_00.bin\n")
            command = [self.binary, output, log, cpu]
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            all_records = re.findall(r'unmatched CPU "(fmv_\d+_\d+\.bmp)" type=(\d+) temporal=(\d+)', result)
            keys = [(kind, temporal) for _, kind, temporal in all_records]
            start = next((i for i in range(len(keys) - 24)
                          if any(keys[i:i+24] == keys[j:j+24]
                                 for j in range(len(keys)-23) if j != i)), None)
            self.assertIsNotNone(start, "generated stream must have repeated GOP metadata")
            records = all_records[start:start+24]
            lines = ["Writing to 0/fmv_m1v_00.bin"]
            for name, kind, temporal in records:
                shutil.copy(cpu / name, output / name)
                lines.append(f"FMV Writing 0/{name} at Fifo Level 0 at Frame Level 0 0 0 {'?IPB'[int(kind)]} {temporal}")
            log.write_text("\n".join(lines) + "\n")
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("unique image-supported offset", result)
            self.assertIn("FMV_SUMMARY matched=24 different=0 errors=0", result)
            damaged = output / records[12][0]
            original = damaged.read_bytes()
            changed = bytearray(original); changed[-1] ^= 1; damaged.write_bytes(changed)
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("FMV_SUMMARY matched=24 different=1 errors=0", result)
            damaged.write_bytes(original)
            log.write_text("\n".join(lines[:13] + lines[14:]) + "\n")
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            summary = re.search(r"FMV_SUMMARY matched=(\d+) different=(\d+) errors=(\d+)", result)
            self.assertIsNotNone(summary)
            self.assertGreater(int(summary[3]), 0)

            # A decoder restart can split a continuing elementary stream. The
            # second capture may use history only after independent exact
            # anchors establish continuity, and is still fully compared.
            source = (output / "fmv_m1v_00.bin").read_bytes()
            starts = [i for i in range(len(source)-3) if source[i:i+4] == b"\x00\x00\x01\x00"]
            split = starts[12]
            (output / "fmv_m1v_00.bin").write_bytes(source[:split])
            (output / "fmv_m1v_01.bin").write_bytes(source[split:])
            lines = ["Writing to 0/fmv_m1v_00.bin"]
            for index, (name, kind, temporal) in enumerate(all_records[:28]):
                capture = 0 if index < 4 else 1
                target = f"fmv_{capture:02}_{index:03}.bmp"
                if index == 4:
                    lines.append("Writing to 0/fmv_m1v_01.bin")
                shutil.copy(cpu / name, output / target)
                lines.append(f"FMV Writing 0/{target} at Fifo Level 0 at Frame Level 0 0 0 {'?IPB'[int(kind)]} {temporal}")
            log.write_text("\n".join(lines) + "\n")
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
            self.assertIn("testing verified history across restart", result)
            self.assertIn("FMV_SUMMARY matched=28 different=0 errors=0", result)


if __name__ == "__main__":
    unittest.main()
