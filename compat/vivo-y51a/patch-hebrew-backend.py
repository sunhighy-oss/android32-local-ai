"""Apply only to a copied / deployed Y51A core, never the sealed main source."""
from pathlib import Path
import argparse
import hashlib
import json
import time


def patch(s):
    if '# y51a-hebrew-v1' in s:
        return s
    replacements = [
        ('def llm(self, messages, cancel, vision=False):',
         'def llm(self, messages, cancel, vision=False, request_timeout=None, max_output_tokens=None, require_complete=False):'),
        ("        if not 60<=timeout<=1800:raise AssistantError('vision_timeout_s须在60到1800秒之间')",
         "        if request_timeout is not None and not vision:timeout=int(request_timeout)\n"
         "        if not 60<=timeout<=1800:raise AssistantError('模型等待时间须在60到1800秒之间')"),
        ("        if vision and not 32<=output_tokens<=256:raise AssistantError('vision_max_output_tokens须在32到256之间')",
         "        if vision and not 32<=output_tokens<=256:raise AssistantError('vision_max_output_tokens须在32到256之间')\n"
         "        if max_output_tokens is not None and not vision:\n"
         "            output_tokens=int(max_output_tokens)\n"
         "            if not 32<=output_tokens<=512:raise AssistantError('翻译输出长度无效')"),
        ("        text = json.loads(body)['choices'][0]['message'].get('content', '').strip()",
         "        choice=json.loads(body)['choices'][0]\n"
         "        if require_complete and choice.get('finish_reason')!='stop':\n"
         "            raise AssistantError('模型输出被截断或未正常结束，不能作为完整译文')\n"
         "        text = choice['message'].get('content', '').strip()"),
        ("    def translate(self,text,target,cancel,source='auto'):\n",
         "    def translate(self,text,target,cancel,source='auto'):\n"
         "        # y51a-hebrew-v1: scoped slow-device requests; keep other languages unchanged.\n"
         "        if self.translation_target(text,target)=='he':\n"
         "            from .y51a_hebrew_translation import translate\n"
         "            return translate(self,text,cancel,source)\n")
    ]
    for old, new in replacements:
        if s.count(old) != 1:
            raise ValueError('Unexpected Y51A source; refusing partial patch: ' + old[:80])
        s = s.replace(old, new)
    compile(s, '<patched-core>', 'exec')
    return s


def main():
    p = argparse.ArgumentParser()
    p.add_argument('core', type=Path)
    args = p.parse_args()
    core = args.core.resolve()
    if core == Path(__file__).resolve().parents[2] / 'assistant/core.py':
        raise SystemExit('Refusing to modify sealed main backend')
    before = core.read_bytes()
    result = patch(before.decode()).encode()
    backup = core.with_name('core.py.before-hebrew-' + time.strftime('%Y%m%d-%H%M%S'))
    if result != before:
        backup.write_bytes(before)
        core.write_bytes(result)
    print(json.dumps({'changed': result != before, 'backup': str(backup) if result != before else None,
                      'before_sha256': hashlib.sha256(before).hexdigest(),
                      'after_sha256': hashlib.sha256(result).hexdigest()}))


if __name__ == '__main__':
    main()
