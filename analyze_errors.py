"""
统计编译错误，逐行定位问题根源
"""
import subprocess, os, re, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

wd = os.path.dirname(os.path.abspath(__file__))
tex_file = os.path.join(wd, 'DeepLearning_500FAQ.tex')

# 1. 编译生成日志
print("=== 编译中... ===")
subprocess.run(['xelatex', '-interaction=nonstopmode', '-file-line-error', 'DeepLearning_500FAQ.tex'],
    capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=wd, timeout=300)

log_file = os.path.join(wd, 'DeepLearning_500FAQ.log')
with open(log_file, 'r', encoding='utf-8', errors='replace') as f:
    log_lines = f.readlines()

# 2. 解析错误
errors = []
current_error = None
for line in log_lines:
    if line.startswith('!'):
        if current_error:
            errors.append(current_error)
        current_error = {'type': line[2:].strip(), 'lines': [line], 'tex_line': None}
    elif line.startswith('l.') and current_error and current_error['tex_line'] is None:
        m = re.match(r'l\.(\d+)', line)
        if m:
            current_error['tex_line'] = int(m.group(1))
        current_error['lines'].append(line)
    elif current_error:
        current_error['lines'].append(line)
        if len(current_error['lines']) > 8:  # 截断，太多上下文没用
            errors.append(current_error)
            current_error = None

if current_error:
    errors.append(current_error)

print(f"\n=== 共 {len(errors)} 个编译错误 ===\n")

# 3. 按类型分组统计
from collections import Counter
type_counts = Counter()
for e in errors:
    t = e['type'].split('.')[0].strip()
    type_counts[t] += 1

print("--- 错误类型分布 ---")
for t, c in type_counts.most_common():
    print(f"  {c:3d}x  {t}")

# 4. 读取TeX源文件，定位每个错误的具体行内容
print(f"\n--- 每个错误的TeX源码定位（前20个）---")
with open(tex_file, 'r', encoding='utf-8') as f:
    tex_lines = f.readlines()

for i, e in enumerate(errors[:20]):
    ln = e['tex_line']
    if ln and 1 <= ln <= len(tex_lines):
        src = tex_lines[ln - 1].rstrip()[:150]
    else:
        src = '(line not found)'
    print(f"\n  [{i+1}] 行{ln}: {e['type'][:80]}")
    print(f"       源码: {src}")

# 5. 保存详细报告
report_path = os.path.join(wd, 'error_report.txt')
with open(report_path, 'w', encoding='utf-8') as f:
    f.write(f"编译错误报告 - 共 {len(errors)} 个\n")
    f.write("=" * 80 + "\n\n")
    f.write("--- 类型分布 ---\n")
    for t, c in type_counts.most_common():
        f.write(f"  {c:3d}x  {t}\n")
    f.write(f"\n--- 详细列表 ---\n")
    for i, e in enumerate(errors):
        ln = e['tex_line']
        if ln and 1 <= ln <= len(tex_lines):
            src = tex_lines[ln - 1].rstrip()[:200]
        else:
            src = '(N/A)'
        f.write(f"\n[{i+1}] 行{ln}: {e['type'][:100]}\n")
        f.write(f"  源码: {src}\n")

print(f"\n完整报告已保存到: {report_path}")
