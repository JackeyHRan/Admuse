"""Bash 的静态用途摘要；不执行命令，显示时只保留可识别的结构和安全参数。"""
from __future__ import annotations

import re
import shlex
from pathlib import PurePosixPath

_ASSIGN = re.compile(r'[A-Za-z_][A-Za-z0-9_]*=')
_PATH = re.compile(r'[A-Za-z0-9_./-]+\.(?:py|sh|js|mjs|ts|tsx|json|mp4|wav|png|jpg|html|csv)\Z')
_FLAG = re.compile(r'--?[A-Za-z][A-Za-z0-9_-]*\Z')
_PRIVATE = re.compile(r'(?i)(secret|token|password|passwd|credential|authorization|api[-_]?key|private|\.env|[.]pem|[.]key)')
_SAFE_VALUES = {'-o', '--output', '--file', '--data', '--workers', '--wait', '--timeout', '--fps', '--job', '--mode', '--shots'}
_VERBS = {'submit', 'collect', 'render', 'wait', 'status', 'check', 'compile', 'lookup', 'takes', 'pick', 'auth', 'explain', 'download', 'generate', 'full', 'image', 'video', 'tts'}


def bash_summary(command: str, *, depth=0) -> dict:
    if not command:
        return {'command': '', 'purpose': '命令未记录', 'scripts': [], 'segments': [], 'complex': False}
    if len(command) > 16000 or depth > 2:
        return {'command': '[复杂命令内容已隐藏]', 'purpose': '复杂命令，用途未确定', 'scripts': [], 'segments': [], 'complex': True}
    # 内嵌代码和 here-doc 的字面量可能包含任意内容，不向浏览器传送。
    if '<<' in command:
        prefix = command.split('<<', 1)[0]
        result = bash_summary(prefix, depth=depth + 1)
        result.update(command=result['command'] + ' << [内嵌代码已隐藏]', complex=True)
        result['purpose'] += ' / 内嵌脚本（未解析）'
        return result
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=';&|()<>' )
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return {'command': '[引号或语法复杂，原文已隐藏]', 'purpose': '未能静态解析', 'scripts': [], 'segments': [], 'complex': True}
    parts, current, operators, sequence = [], [], [], []
    for token in tokens:
        if token and all(c in ';&|()<>' for c in token):
            if current:
                sequence.append(len(parts))
                parts.append(current)
                current = []
            operators.append(token)
            sequence.append(token)
        else:
            current.append(token)
    if current:
        sequence.append(len(parts))
        parts.append(current)
    segments, scripts = [], []
    for words in parts:
        display, executable, purpose, previous = [], '', '其他命令（用途未确定）', ''
        script = ''
        index = 0
        while index < len(words):
            token = words[index]
            if _ASSIGN.match(token):
                display.append(token.split('=', 1)[0] + '=[已隐藏]')
                index += 1
                continue
            if token in ('env', 'timeout', 'nice', 'sudo') and not executable:
                display.append(token)
                index += 1
                continue
            if not executable and token.replace('.', '', 1).isdigit():
                display.append(token)
                index += 1
                continue
            if not executable:
                executable = PurePosixPath(token).name
                if re.fullmatch(r'[A-Za-z0-9_.-]+', executable) and not _PRIVATE.search(token):
                    display.append(executable)
                    if _PATH.fullmatch(token):
                        script = token
                else:
                    display.append('[命令已隐藏]')
            elif token == '-c' and executable in ('sh', 'bash', 'zsh') and index + 1 < len(words):
                nested = bash_summary(words[index + 1], depth=depth + 1)
                display.extend(['-c', shlex.quote(nested['command'])])
                scripts.extend(nested['scripts'])
                purpose = nested['purpose']
                index += 1
            elif token in ('-c', '-e', '--eval') and executable in ('python', 'python3', 'python3.12', 'node', 'ruby', 'perl'):
                display.extend([token, '[内嵌代码已隐藏]'])
                index += 1
                purpose = '内嵌脚本（未解析）'
            elif _PRIVATE.search(previous) or previous in ('-H', '--header', '-d', '--data-raw', '--data-binary', '-u', '--user'):
                display.append('[参数已隐藏]')
            elif _PATH.fullmatch(token) and not _PRIVATE.search(token) and (previous in _SAFE_VALUES or not previous.startswith('-')):
                display.append(token)
                if token.endswith(('.py', '.sh', '.js', '.mjs', '.ts')):
                    script = token
            elif _FLAG.fullmatch(token):
                display.append(token)
            elif token.startswith('-') and '=' in token and _FLAG.fullmatch(token.split('=', 1)[0]):
                flag, value = token.split('=', 1)
                display.append(flag + '=' + (value if flag in _SAFE_VALUES and re.fullmatch(r'[0-9.,-]+|full|generate|render', value) else '[已隐藏]'))
            elif token in _VERBS and not _PRIVATE.search(previous):
                display.append(token)
            elif previous in _SAFE_VALUES and re.fullmatch(r'[0-9.,-]+|J[0-9]+|[A-Z][0-9]+|full|generate|render', token):
                display.append(token)
            elif token.replace('.', '', 1).isdigit() and executable in ('sleep', 'timeout'):
                display.append(token)
            else:
                display.append('[参数已隐藏]')
            previous = token
            index += 1
        if script:
            scripts.append(script)
        if purpose == '其他命令（用途未确定）':
            if executable == 'vk' or script.endswith('/vk'):
                verb = next((t for t in words if t in _VERBS), '')
                purpose = {'render': '渲染 / 后期', 'submit': '提交生成', 'collect': '收集生成与检查', 'check': '生产检查', 'compile': '编译时间轴', 'lookup': '查询素材', 'takes': '查看生成版本', 'pick': '选用素材', 'wait': '等待任务'}.get(verb, 'videokit 生产命令')
            elif executable == 'ffmpeg':
                purpose = '媒体转码 / 合成 / 后期'
            elif executable == 'ffprobe':
                purpose = '读取媒体规格'
            elif executable in ('curl', 'wget'):
                purpose = '网络请求 / 下载'
            elif executable == 'sleep':
                purpose = '显式等待'
            elif executable in ('pytest',) or 'pytest' in words:
                purpose = '运行测试'
            elif executable in ('ls', 'cat', 'find', 'grep', 'rg', 'head', 'tail', 'pwd', 'stat'):
                purpose = '读取 / 搜索文件'
            elif script:
                purpose = '运行脚本（未分析脚本内容）'
        segments.append({'command': ' '.join(display), 'purpose': purpose})
    complex_ = bool(operators) or len(parts) > 1 or any('$(' in t or '\x00' in t for t in tokens)
    return {'command': ' '.join(segments[p]['command'] if isinstance(p, int) else p for p in sequence),
            'purpose': ' / '.join(dict.fromkeys(s['purpose'] for s in segments)) or '未能静态解析',
            'scripts': list(dict.fromkeys(scripts)), 'segments': segments, 'complex': complex_,
            'note': '静态命令结构推断；整次 Bash 调用计时，不伪造子命令耗时。参数值、内嵌代码与凭据隐藏。'}
