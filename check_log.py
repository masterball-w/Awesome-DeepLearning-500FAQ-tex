import sys; sys.stdout.reconfigure(encoding='utf-8',errors='replace')

log_path = r'd:/program/misc/Awesome-DeepLearning-500FAQ-master/DeepLearning-500FAQ-HTML-Version/DeepLearning_500FAQ.log'

# Binary inspection
with open(log_path, 'rb') as f:
    data = f.read()

print(f'File size: {len(data):,} bytes')
print(f'First 400 bytes:')
print(data[:400])
print()

# Find error-related text
for keyword in [b'Error', b'Missing', b'Undefined', b'Fatal', b'Output written']:
    idx = data.find(keyword)
    if idx >= 0:
        ctx = data[max(0,idx-20):idx+150]
        print(f'"{keyword.decode()}" at byte {idx}:')
        print(f'  {ctx}')
        print()

# Find ! lines (note: might be at start of line, not \n!)
lines = data.split(b'\n')
bang_lines = [(i, l) for i, l in enumerate(lines) if l.startswith(b'!')]
print(f'Lines starting with "!": {len(bang_lines)}')
for i, l in bang_lines[:5]:
    print(f'  Line {i+1}: {l[:120]}')

# Check for output
for l in lines:
    if b'Output written' in l:
        print(f'\nOutput: {l.decode(errors="replace")}')
