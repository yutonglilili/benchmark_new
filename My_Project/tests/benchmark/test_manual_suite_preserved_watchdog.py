"""Real CPU subprocesses verify watchdog preservation without starting Isaac."""
import subprocess
import sys

from scripts.manual.run_manual_single_skill_suite import wait_for_worker


def test_preserved_timeout_allows_original_child_to_write_footer(tmp_path):
    footer = tmp_path / 'closed'
    child = subprocess.Popen([sys.executable, '-c',
        'import pathlib,sys,time;time.sleep(.15);pathlib.Path(sys.argv[1]).write_text("closed")',
        str(footer)], start_new_session=True)
    notifications = []
    rc, overrun = wait_for_worker(child, .01, preserve_running=True,
                                  on_overrun=lambda: notifications.append(child.poll()))
    assert (rc, overrun) == (0, True)
    assert notifications == [None]
    assert footer.read_text() == 'closed'


def test_preserved_normal_exit_does_not_report_timeout():
    child = subprocess.Popen([sys.executable, '-c', 'pass'], start_new_session=True)
    notifications = []
    assert wait_for_worker(child, 10, preserve_running=True,
                           on_overrun=lambda: notifications.append(True)) == (0, False)
    assert not notifications


def test_legacy_timeout_remains_explicitly_interrupted():
    child = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(10)'],
                             start_new_session=True)
    assert wait_for_worker(child, .01, preserve_running=False) == (-1, True)
    assert child.returncode < 0
