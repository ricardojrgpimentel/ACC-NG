"""Stopping, restarting or uninstalling must leave the phone able to charge."""
import os
import unittest
from contract_cases import function, run, source

FILES = ('uninstall.sh', 'release-lock.sh')


def fixture(filename):
    return function(filename, 'ng_restore_charging').replace(
        '/sys/class/power_supply/', '"$TMPDIR"').replace(
        '/data/adb/vr25/acc-data/config.txt', '"$TMPDIR/config.txt"') + '\nmkdir battery usb\n'


class StopTests(unittest.TestCase):
    def test_both_scripts_use_the_same_functions(self):
        for name in ('ng_daemon_holders', 'stop_daemon_holders', 'ng_restore_charging'):
            self.assertEqual(function(FILES[0], name), function(FILES[1], name))

    def test_daemon_has_time_to_restore_charging_before_it_is_killed(self):
        for filename in FILES:
            # Seconds until the daemon exits and until it turns charging on.
            for needed, restored, expected in ((2, 2, '-TERM 101\n-TERM 7\nslept 2'),
                    (99, 5, '-TERM 101\n-TERM 7\n-KILL 101\nslept 5'),
                    (99, 0, '-TERM 101\n-TERM 7\n-KILL 101\nslept 3'),
                    (99, 99, '-TERM 101\n-TERM 7\n-KILL 101\nslept 8')):
                with self.subTest(filename=filename, needed=needed, restored=restored):
                    result = run(function(filename, 'stop_daemon_holders') + f'''
slept=0
echo battery/slate::1 > .ng-input-paused
sleep() {{ slept=$((slept + 1)); [ $slept -lt {restored} ] || rm -f .ng-input-paused; }}
kill() {{ echo "$*"; }}
pgrep() {{ [ "$*" = '-P 101' ]; echo 7 8; }}
cat() {{ case "$1" in /proc/7/comm) echo sleep;; *) echo sh;; esac; }}
ng_daemon_holders() {{ [ $slept -ge {needed} ] || echo 101; }}
stop_daemon_holders
echo "slept $slept"
''')
                    self.assertEqual({'code': 0, 'output': expected}, result)

    def test_daemon_cleans_up_when_its_wait_is_interrupted(self):
        accd = source('accd.sh')
        handler = next(line for line in accd.splitlines() if line.strip().endswith("' HUP INT TERM") and 'exxit' in line)
        shell = '/system/bin/sh' if os.environ.get('ACC_TEST_ADB_SERIAL') else 'bash'
        result = run("cat > daemon.sh <<'EOF'\nset -eu\nexxit() { trap - EXIT; trap '' HUP INT TERM; sleep 1; echo \"cleaned $1\"; exit $1; }\n"
                     'trap exxit EXIT\n' + handler + '\nwhile :; do sleep 9; done\nEOF\n' + shell + ''' daemon.sh > out 2>/dev/null &\npid=$!\nsleep 1\nkill -TERM $pid; kill -TERM $(pgrep -P $pid)\nwait $pid || echo $?\ncat out\n''')
        self.assertEqual({'code': 0, 'output': '143\ncleaned 143'}, result)

    def test_nothing_is_written_when_charging_is_not_paused(self):
        for filename in FILES:
            result = run(fixture(filename) + '''
echo 1 > battery/slate; echo 'battery/slate 0 1' > ch-switches
ng_restore_charging; cat battery/slate
''')
            self.assertEqual({'code': 0, 'output': '1'}, result)

    def test_interrupted_daemon_leaves_the_whole_switch_on(self):
        cases = {
            'automatic': ("echo 'chargingSwitch=()' > config.txt; printf '%s\\n' 'usb/other 1 0' 'battery/slate 0 1' > ch-switches", '0:9'),
            'configured group': ("echo 'chargingSwitch=(battery/slate 0 1 usb/limit 5::0 0::0 --)' > config.txt", '0:5 0'),
            'no configuration left': ("echo 'battery/slate 0 1 usb/limit 7 0' > ch-switches", '0:7'),
        }
        for filename in FILES:
            for name, (setup, expected) in cases.items():
                with self.subTest(filename=filename, name=name):
                    result = run(fixture(filename) + '''
echo 1 > battery/slate; echo 9 > usb/limit; echo 4 > usb/other
echo battery/slate::1 > .ng-input-paused
''' + setup + '''
ng_restore_charging
test ! -e .ng-input-paused
echo "$(cat battery/slate):$(cat usb/limit)"; test "$(cat usb/other)" = 4
''')
                    self.assertEqual({'code': 0, 'output': expected}, result)

    def test_unknown_control_is_reported_and_left_alone(self):
        for filename in FILES:
            result = run(fixture(filename) + '''
echo 1 > battery/slate; echo battery/slate::1 > .ng-input-paused
echo 'usb/other 1 0' > ch-switches
if ng_restore_charging; then echo restored; else echo failed; fi
cat battery/slate; test -f .ng-input-paused
''')
            self.assertEqual({'code': 0, 'output': 'failed\n1'}, result)


if __name__ == '__main__':
    unittest.main()
