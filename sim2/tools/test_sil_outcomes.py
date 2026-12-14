#!/usr/bin/env python3
"""Verify expected failures never mask decoder or unrelated failures."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image

from sil import analysis
from sil import machine as sil_machine
from sil.machine import _graph_jobs, _jobs_condition
from sil.outcomes import ExpectedScenarioFailure, UnexpectedPass, classify_scenario
from test_sil import write_gantt_chart, write_job_graph


class OutcomeTests(unittest.TestCase):
    def test_lost_ride_pause_arrow_failures_are_narrow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reference = Image.open(Path(analysis.__file__).parent / "ref_lostride0.png").convert("RGB")

            def frame(number, arrows, size=(1920, 1248)):
                canvas = Image.new("RGB", size)
                for x in arrows:
                    canvas.paste(reference, (x, 480))
                path = root / f"video_{number}.png"
                canvas.save(path)
                return path

            good = frame(1247, [800])
            missing = frame(1248, [])
            good_after = frame(1249, [800])
            machine = SimpleNamespace(images={1247: good, 1248: missing, 1249: good_after}, output_dir=root)
            with self.assertRaises(ExpectedScenarioFailure) as error:
                analysis._check_lost_ride_arrow(machine, allow_jitter=True)
            self.assertEqual(error.exception.kind, "lost_ride_resume_broken_arrow")
            with self.assertRaises(AssertionError) as error:
                analysis._check_lost_ride_arrow(machine, allow_jitter=False)
            self.assertNotIsInstance(error.exception, ExpectedScenarioFailure)
            machine.images[1248] = frame(1248, [800, 1100])
            with self.assertRaises(ExpectedScenarioFailure):
                analysis._check_lost_ride_arrow(machine, allow_jitter=True)
            del machine.images[1248]
            with self.assertRaisesRegex(AssertionError, "missing video frame") as error:
                analysis._check_lost_ride_arrow(machine, allow_jitter=True)
            self.assertNotIsInstance(error.exception, ExpectedScenarioFailure)
            machine.images[1248] = missing
            machine.images[1249] = frame(1249, [], size=(100, 100))
            with self.assertRaisesRegex(AssertionError, "unsupported frame size") as error:
                analysis._check_lost_ride_arrow(machine, allow_jitter=True)
            self.assertNotIsInstance(error.exception, ExpectedScenarioFailure)
            machine.images = {1247: good, 1248: frame(1248, [800])}
            self.assertIsNone(analysis._check_lost_ride_arrow(machine, allow_jitter=True))

    def test_worker_does_not_hide_fmv_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_module = root / "sim" / "tools" / "sil" / "machine.py"
            fake_module.parent.mkdir(parents=True)

            def callback(machine):
                raise ExpectedScenarioFailure("addams_crazy_pause_timeout", "known timeout")

            def run_job(report):
                def fake_run(command, **kwargs):
                    if str(command[0]).endswith("compare_fmv"):
                        kwargs["stdout"].write(report)
                    return SimpleNamespace(returncode=0)
                with patch.object(sil_machine.subprocess, "run", side_effect=fake_run):
                    job = sil_machine.Machine().run_machine(callback, fmv_compare=True,
                        expected_failure="addams_crazy_pause_timeout", max_frames=1)
                    job.thread.join(timeout=10)
                    self.assertFalse(job.thread.is_alive())
                return _graph_jobs[job.job_id]["status"]

            with _jobs_condition:
                original_jobs = dict(_graph_jobs)
                _graph_jobs.clear()
            original_failed = sil_machine._job_failed
            try:
                with patch.object(sil_machine, "__file__", str(fake_module)), \
                     patch.object(sil_machine, "LOG_DIR", root / "logs"), \
                     patch.object(sil_machine, "alloc_machine", return_value=0), \
                     patch.object(sil_machine, "release_machine"):
                    sil_machine._job_failed = False
                    self.assertEqual(run_job("FMV_SUMMARY matched=20 different=0 errors=0\n"), "expected_failed")
                    self.assertFalse(sil_machine._job_failed)
                    self.assertEqual(run_job("FMV_SUMMARY matched=20 different=1 errors=0\n"), "failed")
                    self.assertTrue(sil_machine._job_failed)
            finally:
                sil_machine._job_failed = original_failed
                with _jobs_condition:
                    _graph_jobs.clear()
                    _graph_jobs.update(original_jobs)

    def test_only_the_expected_scenario_failure_is_accepted(self):
        expected = ExpectedScenarioFailure("addams_crazy_pause_timeout", "timecnt 794 too large")
        self.assertEqual(classify_scenario(expected.kind, expected), "expected_failed")
        with self.assertRaisesRegex(ValueError, "FMV comparison"):
            classify_scenario(expected.kind, expected, "FMV comparison: mismatched frame")
        with self.assertRaises(ExpectedScenarioFailure):
            classify_scenario("lost_ride_resume_broken_arrow", expected)
        with self.assertRaises(AssertionError):
            classify_scenario(expected.kind, AssertionError("unexpected error"))
        with self.assertRaises(UnexpectedPass):
            classify_scenario(expected.kind, None)
        self.assertEqual(classify_scenario(None, None), "complete")

    def test_addams_timeout_is_narrow_and_scans_remaining_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "stdout.log"
            log.write_text("MV_Pause\n" + "Time\n" * 351 + "MV_Pause\n")
            with self.assertRaises(ExpectedScenarioFailure) as error:
                analysis.check_addams_family_crazy_pause(SimpleNamespace(stdout_path=log))
            self.assertEqual(error.exception.kind, "addams_crazy_pause_timeout")
            log.write_text(log.read_text() + "desync_valid malformed\n")
            with self.assertRaises((IndexError, ValueError)):
                analysis.check_addams_family_crazy_pause(SimpleNamespace(stdout_path=log))

    def test_expected_failure_is_orange_in_both_graphs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with _jobs_condition:
                original = dict(_graph_jobs)
                _graph_jobs.clear()
                _graph_jobs[0] = dict(callback="scenario", disc="disc", script="event", stop="done",
                                      status="expected_failed", parent=None, error="known failure",
                                      started_at=1, finished_at=2, machine=0)
            try:
                write_job_graph(root / "graph.dot")
                write_gantt_chart(root / "gantt.svg")
                self.assertIn('#fdba74', (root / "graph.dot").read_text())
                self.assertIn('expected_failed', (root / "graph.dot").read_text())
                self.assertIn('#fb923c', (root / "gantt.svg").read_text())
                self.assertIn('expected_failed', (root / "gantt.svg").read_text())
            finally:
                with _jobs_condition:
                    _graph_jobs.clear()
                    _graph_jobs.update(original)


if __name__ == "__main__":
    unittest.main()
