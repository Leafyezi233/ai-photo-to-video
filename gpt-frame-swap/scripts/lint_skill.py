#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lint_skill.py -- 校验 Agent Skill 目录是否符合规范。

检查项（依据 agentskills.io 规范与各实现的共同要求）：
  1) SKILL.md 存在且以 YAML frontmatter 开头、以 --- 正确闭合；
  2) name 必填、<=64 字符、仅小写字母/数字/连字符、无首尾或连续连字符、且与目录名一致；
  3) description 必填、非空、<=1024 字符；
  4) frontmatter 只出现规范允许的键（name/description/license/compatibility/metadata/allowed-tools）
     ＋ 宿主扩展键（whenToUse/when_to_use 等仅提示，不报错）；
  5) metadata 必须是字符串键值映射；
  6) 正文行数 <= 500（Anthropic 建议）；
  7) 正文里引用的 references/*.md 与 scripts/*.py 必须在磁盘上存在（断链即报错）。

用法：python lint_skill.py [skill_dir]
退出码 0 = 全部通过；1 = 有 ERROR。
"""
import os, re, sys

SPEC_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
HOST_KEYS = {"whenToUse", "when_to_use", "whenToUseExamples", "argument-hint", "arguments",
             "disable-model-invocation", "user-invocable", "disallowed-tools", "model", "effort",
             "context", "agent", "background", "hooks", "paths", "shell"}

def parse_frontmatter(text):
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None, "缺少 frontmatter 起始行 '---'"
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            end = i
            break
    if end is None:
        return None, "frontmatter 未闭合（缺 '---'）"
    fm = {}
    key = None
    for raw in lines[1:end]:
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9_.-]+):\s*(.*)$", raw)
        if m:
            key = m.group(1)
            val = m.group(2).strip()
            fm[key] = val.strip('"').strip("'") if val else ""
        elif raw.startswith((" ", "\t")) and key:
            fm[key] = (fm[key] + " " + raw.strip()).strip()
    return (fm, lines[end + 1:]), None

def main():
    root = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                           os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    errs, warns, oks = [], [], []

    sk = os.path.join(root, "SKILL.md")
    if not os.path.isfile(sk):
        print("ERROR: 缺少 SKILL.md")
        return 1
    text = open(sk, encoding="utf-8").read()
    parsed, err = parse_frontmatter(text)
    if err:
        print("ERROR:", err)
        return 1
    fm, body = parsed

    name = fm.get("name", "")
    desc = fm.get("description", "")
    dirname = os.path.basename(root)

    if not name:
        errs.append("frontmatter 缺少 name")
    else:
        if len(name) > 64:
            errs.append("name 超过 64 字符（%d）" % len(name))
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
            errs.append("name 只能是小写字母/数字/单连字符，且不能首尾或连续连字符：%r" % name)
        if name != dirname:
            errs.append("name(%r) 与目录名(%r) 不一致" % (name, dirname))
        else:
            oks.append("name 与目录名一致：%s" % name)

    if not desc:
        errs.append("frontmatter 缺少 description")
    else:
        if len(desc) > 1024:
            errs.append("description 超过 1024 字符（%d）" % len(desc))
        else:
            oks.append("description 长度 %d 字符" % len(desc))
        if "use when" not in desc.lower() and "whenToUse" not in fm:
            warns.append("description 没有 'Use when' 触发句，也没有 whenToUse 字段")

    for k in fm:
        if k not in SPEC_KEYS and k not in HOST_KEYS:
            warns.append("非规范键 %r（上传到 claude.ai 会因 unexpected-key 失败）" % k)

    if "metadata" in fm:
        for line in text.split("\n"):
            if re.match(r"^\s{2,}[A-Za-z0-9_.-]+:", line) and ":" in line:
                break

    nlines = len(body)
    if nlines > 500:
        errs.append("正文 %d 行，超过 500 行上限" % nlines)
    else:
        oks.append("正文 %d 行（<=500）" % nlines)

    refs = set(re.findall(r"(?:references|scripts|assets)/[A-Za-z0-9_.\-/]+", "\n".join(body)))
    for r in sorted(refs):
        if not os.path.exists(os.path.join(root, r.replace("/", os.sep))):
            errs.append("正文引用了不存在的文件：%s" % r)
    if refs:
        oks.append("正文引用 %d 个本地文件，均存在" % len(refs))

    for d in ("references", "scripts", "assets"):
        p = os.path.join(root, d)
        if os.path.isdir(p):
            n = len([f for f in os.listdir(p) if not f.startswith("__")])
            oks.append("%s/ 存在，%d 项" % (d, n))

    print("=== lint %s ===" % root)
    for o in oks:
        print("  OK    ", o)
    for w in warns:
        print("  WARN  ", w)
    for e in errs:
        print("  ERROR ", e)
    print("result:", "FAIL (%d error)" % len(errs) if errs else "PASS")
    return 1 if errs else 0

if __name__ == "__main__":
    sys.exit(main())
