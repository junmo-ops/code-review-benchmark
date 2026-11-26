"""Frozen LCR 2.x execution options shared by ordinary and multi-round runs."""
import os
import re
import subprocess


def _integer(env, name, default, minimum):
    value = int(env.get(name, default))
    if value < minimum:
        raise ValueError(f"{name} 必须 >= {minimum}")
    return value


def freeze_options(env=None):
    env = os.environ if env is None else env
    effort = env.get('BENCH_LCR_EFFORT', 'low')
    if effort not in {'low', 'medium', 'high'}:
        raise ValueError('BENCH_LCR_EFFORT 必须为 low、medium 或 high')
    tools = _integer(env, 'BENCH_LCR_MAX_TOOLS', 50, 0)
    if 0 < tools < 50:
        raise ValueError('LCR 工具上限只能为 0（模板默认）或 >= 50')
    cap = _integer(env, 'BENCH_LCR_CASE_TIMEOUT_SECONDS', 0, 0)
    stream = str(env.get('LCR_LLM_STREAM', 'false')).lower()
    if stream not in {'true', '1', 'yes', 'on', 'false', '0', 'no', 'off'}:
        raise ValueError('LCR_LLM_STREAM 必须为布尔值')
    return dict(effort=effort, max_tools=tools, stream=stream in {'true', '1', 'yes', 'on'},
                request_timeout_seconds=_integer(env, 'BENCH_LCR_REQUEST_TIMEOUT_SECONDS', 2700, 1),
                max_tokens_budget=_integer(env, 'BENCH_LCR_MAX_TOKENS_BUDGET', 0, 0),
                case_timeout_seconds=cap)


def command_options(options):
    flags = ['--effort', options['effort'], '--max-tools', str(options['max_tools']),
             '--request-timeout', str(options['request_timeout_seconds']) + 's',
             '--max-tokens-budget', str(options['max_tokens_budget'])]
    if not options['stream']:
        flags.append('--no-stream')
    return flags


def _inspect(binary, *args):
    try:
        result = subprocess.run([str(binary), *args], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError('本地 LCR 无法启动，请检查平台和执行权限') from error
    if result.returncode:
        raise ValueError(f"本地 LCR {' '.join(args)} 执行失败，请检查运行依赖")
    return (result.stdout + b'\n' + result.stderr).decode('utf-8', errors='replace')


def check_review_flags(binary):
    required = [flag for flag in command_options(freeze_options({})) if flag.startswith('--')]
    help_text = _inspect(binary, 'review', '--help')
    available = set(re.findall(r'^\s*(?:-\w,\s*)?(--[\w-]+)(?=[\s=,]|$)', help_text, re.MULTILINE))
    missing = [flag for flag in required if flag not in available]
    if missing:
        version = re.search(r'\b\d+\.\d+\.\d+[\w.+-]*', _inspect(binary, 'version'))
        label = version.group() if version else '版本未知'
        raise ValueError(f"本地 LCR（{label}）缺少测评参数 {', '.join(missing)}。"
                         f"请安装本机平台的 LCR 2.0.1 运行包后新建测评。当前程序：{binary}")


def case_timeout(options, file_count, timeout_minutes):
    if options.get('case_timeout_seconds', 0):
        return options['case_timeout_seconds']
    rounds = {'low': 1, 'medium': 2, 'high': 3}[options.get('effort', 'low')]
    # A group can degrade to one file. Grouping precedes group deadlines and
    # one HTTP call can take six attempts (five retries) in LCR 2.0.1.
    grouping = 6 * options.get('request_timeout_seconds', 2700) if file_count > 1 else 0
    return max(1, file_count) * timeout_minutes * 60 * rounds + grouping + 120


def patch_file_count(patch):
    return max(1, sum(line.startswith('diff --git ') for line in patch.splitlines()))
