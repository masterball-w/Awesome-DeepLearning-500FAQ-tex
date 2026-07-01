"""Find unclosed $...$ inline math in the tex file."""
import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

tex_path = r'd:/program/misc/Awesome-DeepLearning-500FAQ-master/DeepLearning-500FAQ-HTML-Version/DeepLearning_500FAQ.tex'
with open(tex_path, 'r', encoding='utf-8') as f:
    text = f.read()

# Scan character by character
in_math = False
in_display = False
math_start_line = 1
line_num = 1
i = 0
n = len(text)
unclosed = []

while i < n:
    c = text[i]
    if c == '\n':
        line_num += 1
        i += 1
        continue

    # Check for \[...\] display math
    if text[i:i+2] == '\\[':
        if in_math:
            unclosed.append((math_start_line, line_num, 'inline math not closed when \\[ encountered'))
        in_display = True
        i += 2
        continue
    if text[i:i+2] == '\\]':
        in_display = False
        i += 2
        continue
    if in_display:
        i += 1
        continue

    # Check for \$ (escaped dollar)
    if text[i:i+2] == '\\$':
        i += 2
        continue

    # Check for $ (math delimiter)
    if c == '$':
        if in_math:
            in_math = False
        else:
            in_math = True
            math_start_line = line_num
        i += 1
        continue

    i += 1

# Report
if in_math:
    unclosed.append((math_start_line, line_num, 'inline math never closed (EOF)'))

print(f'Found {len(unclosed)} issues:')
for start, end, msg in unclosed[:30]:
    print(f'  Line {start}-{end}: {msg}')
    # Show context
    lines = text.split('\n')
    if start-1 < len(lines):
        print(f'    Content: {lines[start-1].rstrip()[:200]}')

# Also check for display math environments that might be mismatched
print('\n--- Checking for mismatched \\begin/\\end in math ---')
import re
begins = {}
ends = {}
for m in re.finditer(r'\\begin\{(\w+\*?)\}', text):
    env = m.group(1)
    begins[env] = begins.get(env, 0) + 1
for m in re.finditer(r'\\end\{(\w+\*?)\}', text):
    env = m.group(1)
    ends[env] = ends.get(env, 0) + 1

print('Environment counts (begin vs end):')
for env in sorted(set(list(begins.keys()) + list(ends.keys()))):
    b = begins.get(env, 0)
    e = ends.get(env, 0)
    if b != e:
        print(f'  MISMATCH: {env}: begin={b}, end={e}')
