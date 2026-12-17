"""Propagate a failed CLI stage without printing a second traceback or argv."""
import subprocess
import sys


def run_stage(main, *args):
    try:
        return main(*args)
    except subprocess.CalledProcessError as error:
        # Only the platform's own stages inherit the parent's output. A captured
        # failure (e.g. git) may be the only diagnostic, so keep its traceback.
        command = error.cmd
        if (not isinstance(command, (list, tuple)) or len(command) < 4
                or command[1] != '-m' or not isinstance(command[2], str)
                or not command[2].startswith(('suites.', 'scoring.', 'evaluators.'))
                or command[3] not in ('eval', 'report')
                or error.output is not None or error.stderr is not None):
            raise
        exit_child(error.returncode)


def exit_child(code):
    # A negative Popen return code means a signal. Never map it to success.
    if code < 0:
        print(f'停止：子进程被信号 {-code} 终止', file=sys.stderr, flush=True)
        code = 128 - code
    raise SystemExit(code if 0 < code < 256 else 1) from None
