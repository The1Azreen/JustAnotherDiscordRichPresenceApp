"""Tests for the one-copy-at-a-time lock. Run with: python -m unittest discover tests"""
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.single_instance import SingleInstance  # noqa: E402


class SingleInstanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.instances = []

    def tearDown(self):
        for instance in self.instances:
            instance.release()
        self.tmp.cleanup()

    def instance(self):
        instance = SingleInstance(self.tmp.name)
        self.instances.append(instance)
        return instance

    def test_second_copy_is_refused_until_the_first_ends(self):
        first, second = self.instance(), self.instance()
        self.assertTrue(first.acquire())
        self.assertFalse(second.acquire())
        first.release()
        self.assertTrue(second.acquire())

    def test_second_copy_brings_the_first_one_forward(self):
        first, second = self.instance(), self.instance()
        self.assertTrue(first.acquire())
        shown = threading.Event()
        first.listen(shown.set)
        self.assertFalse(second.acquire())
        self.assertTrue(second.show_running_copy())
        self.assertTrue(shown.wait(5))

    def test_unreachable_copy_is_reported(self):
        self.assertFalse(self.instance().show_running_copy(timeout=0.5))  # no port file

    def test_lock_is_freed_when_the_holder_crashes(self):
        script = ("import os, sys; sys.path.insert(0, sys.argv[1]); from app.single_instance import SingleInstance; "
                  "lock = SingleInstance(sys.argv[2]); assert lock.acquire(); print('locked', flush=True); "
                  "sys.stdin.readline(); os._exit(1)")
        holder = subprocess.Popen([sys.executable, "-c", script, ROOT, self.tmp.name],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "locked")
            self.assertFalse(self.instance().acquire())
            holder.stdin.write("\n")
            holder.stdin.flush()
            holder.wait(10)  # exits without releasing anything, like a crash
        finally:
            if holder.poll() is None:
                holder.kill()
            holder.stdin.close()
            holder.stdout.close()
        self.assertTrue(self.instance().acquire())


class SecondLaunchTests(unittest.TestCase):
    """main() when a copy is already running: hand over and quit, without opening a window."""

    def launch(self, *args, reachable=True):
        import main
        cwd = os.getcwd()
        with mock.patch.object(main.single_instance.SingleInstance, "acquire", return_value=False), \
                mock.patch.object(main.single_instance.SingleInstance, "show_running_copy",
                                  return_value=reachable) as show, \
                mock.patch.object(main.sys, "argv", ["main.py", *args]), \
                mock.patch.object(main.tk, "Tk") as tk_root, \
                mock.patch.object(main.messagebox, "showinfo") as info, \
                mock.patch.object(main, "DiscordRPCApp") as app:
            try:
                main.main()
            finally:
                os.chdir(cwd)  # main() moves to the app folder
        app.assert_not_called()
        return show, tk_root, info

    def test_brings_the_running_copy_forward(self):
        show, tk_root, info = self.launch()
        show.assert_called_once()
        tk_root.assert_not_called()

    def test_sign_in_launch_leaves_the_running_copy_alone(self):
        show, _, _ = self.launch("--minimized")
        show.assert_not_called()

    def test_says_so_when_the_running_copy_does_not_answer(self):
        _, _, info = self.launch(reachable=False)
        self.assertIn("already running", info.call_args[0][1])


if __name__ == "__main__":
    unittest.main()
