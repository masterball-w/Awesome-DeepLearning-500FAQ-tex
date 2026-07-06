#!/usr/bin/env python3
"""
将HTML章节文件转换为单个LaTeX文档，然后编译为PDF。
使用CTeX文档类（需xelatex编译）以支持中文。

v4 - 修复表格溢出、行间公式、内嵌图片问题
"""

import os
import re
import glob
import subprocess
import html
import sys
import base64

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

from bs4 import BeautifulSoup, NavigableString, Tag

WORK_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_TEX = os.path.join(WORK_DIR, "DeepLearning_500FAQ.tex")
OUTPUT_PDF = os.path.join(WORK_DIR, "DeepLearning_500FAQ.pdf")
IMG_DIR = os.path.join(WORK_DIR, "tex_images")

# 图片计数器
_image_counter = [0]


def preprocess_raw_dollar_math(html_content):
    """
    预处理HTML中的原始 $$...$$ display math（非MathJax形式）。
    某些章节的display math直接以 $$...$$ 写在HTML中，
    且公式内容可能被分割在多个HTML元素中。
    这里将它们合并并替换为 \[...\]。
    """
    # 策略：在原始HTML文本级别找到 $$...$$ 对，
    # 合并其中的内容（移除HTML标签），替换为 \[...\]
    
    def merge_dollar_math(m):
        inner = m.group(1)
        # 移除所有HTML标签
        inner = re.sub(r'<[^>]+>', '', inner)
        # 移除HTML实体
        inner = html.unescape(inner)
        # 清理多余空白，保留换行
        inner = re.sub(r'[ \t]+', ' ', inner)
        inner = inner.strip()
        if inner:
            return f'\n\\[\n{inner}\n\\]\n'
        return ''
    
    # 匹配 $$...$$ (非贪婪)
    html_content = re.sub(
        r'\$\$(.*?)\$\$',
        merge_dollar_math,
        html_content,
        flags=re.DOTALL
    )
    
    return html_content


def _has_display_math_env(formula):
    """检测公式是否已经包含display级数学环境（这些环境本身已是数学模式，不能再被\\[...\\]包裹）"""
    # eqnarray, align, gather, multline, split 等"独立"数学环境（带*表示无编号）
    return bool(re.search(
        r'\\begin\{(eqnarray|align|gather|multline|flalign|alignat)\*?\}', formula
    ))


def _has_nested_math_env(formula):
    """检测公式是否包含需要外层包裹的嵌套环境（aligned, array, cases等）"""
    return bool(re.search(
        r'\\begin\{(aligned|gathered|array|cases|pmatrix|bmatrix|vmatrix|Vmatrix|matrix|smallmatrix|split)\}', formula
    ))


def _wrap_chinese_in_text(formula):
    """将公式中的中文部分包裹在\\text{}中，使其能在数学模式下显示"""
    return re.sub(r'([\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+)', r'\\text{\1}', formula)


def _replace_unicode_math_symbols(formula):
    """
    将公式中的Unicode数学符号替换为对应的LaTeX命令。
    这些符号在xelatex数学模式中可能无法正确显示。
    """
    replacements = {
        '\u2208': r'\in',          # ∈
        '\u2209': r'\notin',        # ∉
        '\u2200': r'\forall',       # ∀
        '\u2203': r'\exists',       # ∃
        '\u2204': r'\nexists',      # ∄
        '\u2211': r'\sum',          # ∑
        '\u220f': r'\prod',         # ∏
        '\u222b': r'\int',          # ∫
        '\u222c': r'\iint',         # ∬
        '\u222d': r'\iiint',        # ∭
        '\u222e': r'\oint',         # ∮
        '\u2264': r'\leq',          # ≤
        '\u2265': r'\geq',          # ≥
        '\u2260': r'\neq',          # ≠
        '\u2261': r'\equiv',        # ≡
        '\u2262': r'\nequiv',       # ≢
        '\u2263': r'\equiv',        # ≣
        '\u2192': r'\to',           # →
        '\u2190': r'\leftarrow',    # ←
        '\u2194': r'\leftrightarrow', # ↔
        '\u21d2': r'\Rightarrow',   # ⇒
        '\u21d0': r'\Leftarrow',    # ⇐
        '\u21d4': r'\Leftrightarrow', # ⇔
        '\u00b1': r'\pm',           # ±
        '\u2213': r'\mp',           # ∓
        '\u00d7': r'\times',        # ×
        '\u00f7': r'\div',          # ÷
        '\u22c5': r'\cdot',         # ⋅
        '\u221e': r'\infty',        # ∞
        '\u2202': r'\partial',      # ∂
        '\u2207': r'\nabla',        # ∇
        '\u221a': r'\sqrt',         # √ (需要特殊处理，后接{}
        '\u222a': r'\cup',          # ∪
        '\u2229': r'\cap',          # ∩
        '\u2282': r'\subset',       # ⊂
        '\u2283': r'\supset',       # ⊃
        '\u2286': r'\subseteq',     # ⊆
        '\u2287': r'\supseteq',     # ⊇
        '\u2205': r'\emptyset',     # ∅
        '\u2227': r'\wedge',        # ∧
        '\u2228': r'\vee',          # ∨
        '\u00ac': r'\neg',          # ¬
        '\u27e8': r'\langle',       # ⟨
        '\u27e9': r'\rangle',       # ⟩
        '\u22ef': r'\cdots',        # ⋯
        '\u22ee': r'\vdots',        # ⋮
        '\u22f1': r'\ddots',        # ⋱
        '\u2234': r'\therefore',    # ∴
        '\u2235': r'\because',      # ∵
        '\u2248': r'\approx',       # ≈
        '\u2243': r'\simeq',        # ≃
        '\u223c': r'\sim',          # ∼
        '\u224d': r'\cong',         # ≍
        '\u2259': r'\hat',          # ≙ (近似)
        '\u2295': r'\oplus',        # ⊕
        '\u2296': r'\ominus',       # ⊖
        '\u2297': r'\otimes',       # ⊗
        '\u2298': r'\oslash',       # ⊘
        '\u2299': r'\odot',         # ⊙
        '\u25a0': r'\blacksquare',  # ■
        '\u25a1': r'\square',       # □
        '\u25b3': r'\triangle',     # △
        '\u25bd': r'\bigtriangledown', # ▽
        '\u2605': r'\star',         # ★
        '\u2606': r'\ast',          # ☆
        '\u2a7d': r'\leqslant',     # ⩽
        '\u2a7e': r'\geqslant',     # ⩾
        # 全角符号替换为半角（数学模式中无法显示全角符号）
        '\uff08': '(',              # （
        '\uff09': ')',              # ）
        '\uff0c': ',',              # ，
        '\uff1a': ':',              # ：
        '\uff1b': ';',              # ；
        '\uff1d': '=',              # ＝
        '\uff0b': '+',              # ＋
        '\uff0d': '-',              # －
        '\uff5b': '{',              # ｛
        '\uff5d': '}',              # ｝
        '\uff3b': '[',              # ［
        '\uff3d': ']',              # ］
        '\uff5c': '|',              # ｜
    }
    for unicode_char, latex_cmd in replacements.items():
        # 如果替换后LaTeX命令后面紧跟字母，需要添加空格分隔
        # 用 lambda 避免替换字符串中的反斜杠被当作正则转义
        formula = re.sub(
            re.escape(unicode_char) + r'(?=[a-zA-Z])',
            lambda m: latex_cmd + ' ',
            formula
        )
        formula = formula.replace(unicode_char, latex_cmd)
    # 特殊处理 √: \sqrt 后面需要 {}
    formula = re.sub(r'\\sqrt\s*([^{])', r'\\sqrt{\1}', formula)
    # 移除零宽空格 (U+200B)
    formula = formula.replace('\u200b', '')
    return formula


def _process_formula(formula, is_display):
    """
    根据公式内容决定如何包裹。
    is_display=True 时为display math，否则为inline math。
    返回替换字符串。
    """
    formula = formula.strip()
    formula = _replace_unicode_math_symbols(formula)
    if _has_display_math_env(formula):
        # 已含display环境（如eqnarray/align），直接使用
        return f'\n{formula}\n'
    if is_display:
        if _has_nested_math_env(formula) or '\\left' in formula or '\\right' in formula:
            return f'\n\\[\n{formula}\n\\]\n'
        return f'\n\\[\n{formula}\n\\]\n'
    else:
        if _has_nested_math_env(formula) or '\\left' in formula or '\\right' in formula:
            return f'\n\\[\n{formula}\n\\]\n'
        if re.search(r'[\u4e00-\u9fff]', formula):
            formula = _wrap_chinese_in_text(formula)
        return f'${formula}$'


def process_math_in_soup(soup):
    """
    在BeautifulSoup DOM中处理MathJax数学公式：
    - 替换 <span class="mathjax"> 为内联公式 $...$
    - 替换 display math div 为 \[...\]
    - 若公式本身已含display级环境（eqnarray/align等），不再用\\[...\\]包裹

    注意：HTML中display math的script是MathJax_SVG_Display的兄弟节点（在div.mathjax内），
    而非子节点，因此需要从div.mathjax-container/div.mathjax层级查找。
    """
    # 第1步：处理所有带math/tex脚本的容器（优先处理display math）
    # 直接查找所有script[type*=math/tex]，根据type判断inline/display
    processed_scripts = set()
    for script in soup.find_all('script', type=re.compile(r'math/tex')):
        if id(script) in processed_scripts:
            continue
        is_display = 'mode=display' in (script.get('type', '') or '')
        formula = script.get_text().strip()
        if not formula:
            processed_scripts.add(id(script))
            continue
        replacement = _process_formula(formula, is_display)

        # 查找最外层容器并替换整个容器
        # 层级结构: div.mathjax-container > div.mathjax > [MathJax_Preview, MathJax_SVG_Display, script]
        # 或: span.mathjax > [MathJax_Preview, MathJax_SVG, script]
        container = script
        for cls in ('mathjax-container', 'mathjax'):
            parent = script.find_parent('div', class_=cls)
            if parent:
                container = parent
                break
        # span.mathjax 用于inline math
        if container is script:
            span_parent = script.find_parent('span', class_='mathjax')
            if span_parent:
                container = span_parent

        container.replace_with(replacement)
        processed_scripts.add(id(script))

    # 第2步：清理残留的MathJax_SVG_Display div（图片容器）
    for display_div in soup.find_all('div', class_='MathJax_SVG_Display'):
        display_div.decompose()

    # 第3步：清理残留的MathJax元素
    for tag in soup.find_all('span', class_='MathJax_Preview'):
        tag.decompose()
    for tag in soup.find_all('span', class_='MathJax_SVG'):
        tag.decompose()
    for tag in soup.find_all('img', class_='svg-image'):
        tag.decompose()

    # 第4步：清理空的mathjax容器div
    for tag in soup.find_all('div', class_='mathjax'):
        if not tag.get_text(strip=True):
            tag.decompose()
    for tag in soup.find_all('div', class_='mathjax-container'):
        if not tag.get_text(strip=True):
            tag.decompose()
    # 清理空的mathjax span
    for tag in soup.find_all('span', class_='mathjax'):
        if not tag.get_text(strip=True):
            tag.decompose()

    return soup


def detect_image_format(raw_bytes):
    """通过文件头魔数检测图片格式"""
    if raw_bytes[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if raw_bytes[:2] == b'\xff\xd8':
        return 'jpg'
    if raw_bytes[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    if raw_bytes[:2] in (b'BM',):
        return 'bmp'
    if raw_bytes[:4] == b'RIFF' and raw_bytes[8:12] == b'WEBP':
        return 'webp'
    return None


def _convert_gif_to_png(src_path, dst_path):
    """将GIF转换为PNG（取第一帧）。需要PIL/Pillow支持。成功返回True。"""
    try:
        from PIL import Image
        with Image.open(src_path) as im:
            # 若为动图，取第一帧
            im.seek(0)
            im.convert('RGBA').save(dst_path, 'PNG')
        return True
    except Exception:
        return False


def _convert_image_to_png(src_path, dst_path):
    """将任意格式（GIF/WebP/BMP等）图片转换为PNG。成功返回True。"""
    try:
        from PIL import Image
        with Image.open(src_path) as im:
            # 若为动图，取第一帧
            try:
                im.seek(0)
            except Exception:
                pass
            im.convert('RGBA').save(dst_path, 'PNG')
        return True
    except Exception:
        return False


def process_images_in_soup(soup, html_dir):
    """
    处理HTML中的图片：
    - base64图片：提取并保存到 img_dir，替换为 \\includegraphics
    - 相对/绝对路径图片：检查是否存在，存在则复制引用
    - 不存在的图片：添加占位文字
    """
    for img_tag in soup.find_all('img'):
        src = img_tag.get('src', '')
        alt = img_tag.get('alt', '')
        
        if not src:
            img_tag.decompose()
            continue
        
        # base64图片
        if src.startswith('data:image/'):
            try:
                # 提取base64数据
                header, data = src.split(',', 1)
                
                # SVG跳过（通常是MathJax公式图）
                if 'svg' in header.lower():
                    img_tag.decompose()
                    continue
                
                raw = base64.b64decode(data)

                # 通过魔数检测真实格式
                ext = detect_image_format(raw)
                if ext is None:
                    img_tag.decompose()
                    continue

                os.makedirs(IMG_DIR, exist_ok=True)
                _image_counter[0] += 1

                # GIF/WebP/BMP需转换为PNG（graphicx不支持这些格式）
                if ext in ('gif', 'webp', 'bmp'):
                    fname = f'img_{_image_counter[0]:04d}.png'
                    fpath = os.path.join(IMG_DIR, fname)
                    # 先存原始图片到临时文件
                    tmp_orig = os.path.join(IMG_DIR, f'_tmp_{_image_counter[0]:04d}.{ext}')
                    with open(tmp_orig, 'wb') as f:
                        f.write(raw)
                    converted = _convert_image_to_png(tmp_orig, fpath)
                    try:
                        os.remove(tmp_orig)
                    except OSError:
                        pass
                    if not converted:
                        # 转换失败，跳过该图片
                        img_tag.replace_with(f'\n[图片: {ext.upper()}转换失败]\n')
                        continue
                else:
                    fname = f'img_{_image_counter[0]:04d}.{ext}'
                    fpath = os.path.join(IMG_DIR, fname)
                    with open(fpath, 'wb') as f:
                        f.write(raw)

                # 检查是否在表格单元格内
                parent = img_tag.parent
                in_table = False
                while parent:
                    if parent.name in ('td', 'th', 'table'):
                        in_table = True
                        break
                    parent = parent.parent

                if in_table:
                    # 表格中：裸 \includegraphics，不包裹 figure
                    # tabularx的X列中\linewidth=列宽，0.9可填满单元格
                    img_tag.replace_with(
                        f'\\includegraphics[width=0.9\\linewidth]{{tex_images/{fname}}}'
                    )
                else:
                    img_tag.replace_with(
                        f'\n\\begin{{figure}}[H]\n'
                        f'\\centering\n'
                        f'\\includegraphics[width=0.85\\textwidth]{{tex_images/{fname}}}\n'
                        f'\\end{{figure}}\n'
                    )
            except Exception:
                img_tag.decompose()
            continue
        
        # 外部URL
        if src.startswith('http://') or src.startswith('https://'):
            img_tag.replace_with(f'\n[图片: {src}]\n')
            continue
        
        # 本地路径 - 尝试查找
        local_path = os.path.join(html_dir, src)
        # 也尝试相对于工作目录
        if not os.path.exists(local_path):
            local_path = os.path.join(WORK_DIR, src)
        
        if os.path.exists(local_path):
            try:
                os.makedirs(IMG_DIR, exist_ok=True)
                _image_counter[0] += 1
                ext = os.path.splitext(local_path)[1].lstrip('.') or 'png'
                # GIF/WebP/BMP需转换为PNG（graphicx不支持这些格式）
                if ext.lower() in ('gif', 'webp', 'bmp'):
                    fname = f'img_{_image_counter[0]:04d}.png'
                    dest = os.path.join(IMG_DIR, fname)
                    if not _convert_image_to_png(local_path, dest):
                        img_tag.replace_with(f'\n[图片: {ext.upper()}转换失败 {os.path.basename(src)}]\n')
                        continue
                else:
                    fname = f'img_{_image_counter[0]:04d}.{ext}'
                    dest = os.path.join(IMG_DIR, fname)
                    import shutil
                    shutil.copy2(local_path, dest)

                # 检查是否在表格单元格内
                parent = img_tag.parent
                in_table = False
                while parent:
                    if parent.name in ('td', 'th', 'table'):
                        in_table = True
                        break
                    parent = parent.parent

                if in_table:
                    img_tag.replace_with(
                        f'\\includegraphics[width=0.9\\linewidth]{{tex_images/{fname}}}'
                    )
                else:
                    img_tag.replace_with(
                        f'\n\\begin{{figure}}[H]\n'
                        f'\\centering\n'
                        f'\\includegraphics[width=0.85\\textwidth]{{tex_images/{fname}}}\n'
                        f'\\end{{figure}}\n'
                    )
            except Exception:
                img_tag.replace_with(f'\n[图片: {src}]\n')
        else:
            # 图片不存在，添加占位文字
            img_name = os.path.basename(src)
            img_tag.replace_with(f'\n[图片: {img_name}]\n')
    
    return soup


def get_text_with_inline(elem):
    """
    从元素中提取文本，保留内联格式标记和数学公式。
    将 <strong>/<b> → \\textbf{...}
    将 <em>/<i> → \\textit{...}
    将 <code> → \\texttt{...}
    将 <br> → 换行符
    移除 <img>
    转义LaTeX特殊字符（保留$...$和\\[...\\]公式内内容）
    """
    if elem is None:
        return ""
    
    clone = BeautifulSoup(str(elem), 'lxml')
    
    for tag_name, latex_cmd in [('strong', 'textbf'), ('b', 'textbf'), ('em', 'textit'), ('i', 'textit')]:
        for tag in clone.find_all(tag_name):
            text = tag.get_text().strip()
            tag.replace_with(f'\\{latex_cmd}{{{text}}}')
    
    for tag in clone.find_all('code'):
        text = tag.get_text().strip()
        tag.replace_with(f'\\texttt{{{text}}}')
    
    for tag in clone.find_all('br'):
        tag.replace_with('\n')
    
    for tag in clone.find_all('img'):
        tag.decompose()
    
    text = clone.get_text()
    text = html.unescape(text)
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    
    text = escape_latex_special(text)
    
    return text.strip()


def escape_latex_special(text):
    """
    转义LaTeX特殊字符，但保护数学公式、verbatim环境、includegraphics等命令。
    不重复转义已转义的字符（如 \\& 不会再被转义为 \\\\&）。
    """
    math_blocks = []

    def save_verb(m):
        math_blocks.append(m.group(0))
        return f'<<<VERB{len(math_blocks)-1}>>>'
    text = re.sub(r'\\begin\{verbatim\}.*?\\end\{verbatim\}', save_verb, text, flags=re.DOTALL)

    def save_figure(m):
        math_blocks.append(m.group(0))
        return f'<<<FIG{len(math_blocks)-1}>>>'
    text = re.sub(r'\\begin\{figure\}.*?\\end\{figure\}', save_figure, text, flags=re.DOTALL)

    def save_includegraphics(m):
        math_blocks.append(m.group(0))
        return f'<<<INC{len(math_blocks)-1}>>>'
    text = re.sub(r'\\includegraphics(?:\[[^\]]*\])?\{[^}]*\}', save_includegraphics, text)

    def save_dmath(m):
        math_blocks.append(m.group(0))
        return f'<<<DMATH{len(math_blocks)-1}>>>'
    text = re.sub(r'\\\[.*?\\\]', save_dmath, text, flags=re.DOTALL)

    # 保护独立数学环境（eqnarray/align/gather/multline/flalign/alignat）
    # 这些环境本身已是数学模式，其中的 & _ ^ 等不应被转义
    def save_dispenv(m):
        math_blocks.append(m.group(0))
        return f'<<<DISPENV{len(math_blocks)-1}>>>'
    text = re.sub(
        r'\\begin\{(eqnarray|align|gather|multline|flalign|alignat)\*?\}.*?\\end\{\1\*?\}',
        save_dispenv, text, flags=re.DOTALL
    )

    def save_imath(m):
        math_blocks.append(m.group(0))
        return f'<<<IMATH{len(math_blocks)-1}>>>'
    text = re.sub(r'\$[^$]*?\$', save_imath, text)

    # 转义特殊字符，但不重复转义已转义的字符
    # 通过统计前面的反斜杠数量判断：奇数=已转义，偶数=未转义
    def _escape_char(text, char, replacement):
        def repl(m):
            backslashes = m.group(1)
            if len(backslashes) % 2 == 1:
                # 奇数个反斜杠，字符已被转义，保持不变
                return m.group(0)
            # 偶数个反斜杠（含0），字符未转义，添加转义
            return backslashes + replacement
        return re.sub(r'(\\*)' + re.escape(char), repl, text)

    text = _escape_char(text, '&', r'\&')
    text = _escape_char(text, '%', r'\%')
    text = _escape_char(text, '#', r'\#')
    text = _escape_char(text, '_', r'\_')
    text = _escape_char(text, '~', r'\textasciitilde{}')
    text = _escape_char(text, '^', r'\^{}')

    # 恢复
    for i, block in enumerate(math_blocks):
        text = text.replace(f'<<<DMATH{i}>>>', block)
        text = text.replace(f'<<<IMATH{i}>>>', block)
        text = text.replace(f'<<<DISPENV{i}>>>', block)
        text = text.replace(f'<<<VERB{i}>>>', block)
        text = text.replace(f'<<<FIG{i}>>>', block)
        text = text.replace(f'<<<INC{i}>>>', block)

    return text


def _process_cell_math(v):
    """
    处理表格单元格中的数学公式：
    1. 把 \\[...\\] 转换为 $...$（tabular单元格不支持display math）
    2. 提取 $...$ 数学块为占位符，保护其内容不被转义
    返回 (处理后的v, math_blocks_list, needs_parbox)
    """
    # 1. 将 \[...\] 转换为 $...$（单元格内只能用行内公式）
    v = re.sub(
        r'\\\[\s*(.*?)\s*\\\]',
        lambda m: '$' + m.group(1).strip() + '$',
        v,
        flags=re.DOTALL
    )

    # 2. 提取 $...$ 数学块，保护其内容
    math_blocks = []

    def save_inline_math(m):
        content = m.group(1)
        # 移除数学块内的空行（数学模式不允许段落分隔）
        content = re.sub(r'\n\s*\n+', ' ', content)
        # 压缩多余空白
        content = re.sub(r'\s+', ' ', content).strip()
        math_blocks.append(content)
        return f'<<<MATH{len(math_blocks) - 1}>>>'

    v = re.sub(r'\$([^$]*?)\$', save_inline_math, v, flags=re.DOTALL)

    # 2b. 提取 \includegraphics 命令，保护路径中的下划线不被转义
    graphics_blocks = []

    def save_includegraphics(m):
        graphics_blocks.append(m.group(0))
        return f'<<<INC{len(graphics_blocks) - 1}>>>'

    v = re.sub(r'\\includegraphics(?:\[[^\]]*\])?\{[^}]*\}', save_includegraphics, v)

    # 3. 转义非数学内容中的特殊字符
    v = v.replace('&', r'\&')
    v = v.replace('%', r'\%')
    v = v.replace('#', r'\#')
    v = v.replace('_', r'\_')
    v = v.replace('~', r'\textasciitilde{}')

    # 3b. 恢复 \includegraphics 命令
    for i, block in enumerate(graphics_blocks):
        v = v.replace(f'<<<INC{i}>>>', block)

    # 4. 恢复数学块
    needs_parbox = False
    for i, block in enumerate(math_blocks):
        placeholder = f'<<<MATH{i}>>>'
        restored = f'${block}$'
        v = v.replace(placeholder, restored)
        # 若数学块内含 & 或 \\（如矩阵/对齐环境），tabular会与之冲突
        # 需要用 \parbox 包裹使单元格成为分组
        if '&' in block or r'\\' in block:
            needs_parbox = True

    # 5. 处理未闭合的 $（源数据偶有此问题）
    if v.count('$') % 2 != 0:
        v = v + '$'

    return v, math_blocks, needs_parbox


def render_table(elem):
    """渲染HTML表格为LaTeX tabular/tabularx（宽表自适应宽度）"""
    rows = elem.find_all('tr')
    if not rows:
        return ''

    first = rows[0]
    ncols = len(first.find_all(['th', 'td']))
    if ncols == 0:
        return ''

    # 根据列数选择策略（tabularx的X列自动换行且总宽=\textwidth，不会溢出）
    if ncols <= 5:
        # tabularx 自适应：X列会自动换行且总宽=\textwidth，不会溢出
        # 使用 >{\centering\arraybackslash}X 列规范：
        #   \centering 使单元格内容居中（含图片）
        #   \arraybackslash 恢复 \\ 为行分隔符（\centering 会破坏 \\，导致 \hline 的 Misplaced \noalign 错误）
        spec = '|>{\\centering\\arraybackslash}X|' * ncols
        latex_open = f'\\begin{{tabularx}}{{\\textwidth}}{{{spec}}}\n\\hline\n'
        latex_close = f'\\end{{tabularx}}\n'
    else:
        # 宽表（>5列）：缩放到页面宽度
        spec = '|' + 'c|' * ncols
        latex_open = f'\\begin{{adjustbox}}{{width=\\textwidth}}\n\\begin{{tabular}}{{{spec}}}\n\\hline\n'
        latex_close = f'\\end{{tabular}}\n\\end{{adjustbox}}\n'

    latex = latex_open
    for row in rows:
        cells = row.find_all(['th', 'td'])
        vals = []
        for cell in cells:
            v = cell.get_text().strip()
            v = html.unescape(v)
            v, math_blocks, needs_parbox = _process_cell_math(v)
            if needs_parbox:
                # 用 parbox 包裹，使 & 和 \\ 在数学环境中正常工作
                v = f'\\parbox{{\\linewidth}}{{\\centering {v}}}'
            elif '\\includegraphics' in v:
                # 图片单元格：列规范已含 \centering，无需额外添加
                pass
            vals.append(v)
        latex += ' & '.join(vals) + ' \\\\\n\\hline\n'
    
    latex += latex_close
    return latex


def html_to_latex(soup):
    """将处理后的BeautifulSoup DOM转换为LaTeX"""
    
    preview_div = soup.find('div', class_='preview')
    if not preview_div:
        preview_div = soup.find('body')
    if not preview_div:
        return ""
    
    latex_lines = []
    
    def process(elem):
        if elem is None:
            return
        
        if isinstance(elem, NavigableString):
            text = str(elem).strip()
            if text:
                # 转义LaTeX特殊字符，但保护已有的LaTeX命令（includegraphics、数学公式等）
                latex_lines.append(escape_latex_special(text))
            return
        
        if not isinstance(elem, Tag):
            return
        
        tag = elem.name
        classes = elem.get('class', [])
        cls = ' '.join(classes) if classes else ''
        
        if tag in ['head', 'style', 'script', 'meta', 'link']:
            return
        if 'xsj_anchor' in cls or 'blank_anchor' in cls:
            return
        if tag == 'div' and 'toc' in cls:
            return
        
        # 标题
        if tag == 'h1':
            t = escape_latex_special(elem.get_text().strip())
            if t:
                latex_lines.append(f'\n\\chapter{{{t}}}\n')
            return
        if tag == 'h2':
            t = escape_latex_special(elem.get_text().strip())
            if t:
                latex_lines.append(f'\n\\section{{{t}}}\n')
            return
        if tag == 'h3':
            t = escape_latex_special(elem.get_text().strip())
            if t:
                latex_lines.append(f'\n\\subsection{{{t}}}\n')
            return
        if tag == 'h4':
            t = escape_latex_special(elem.get_text().strip())
            if t:
                latex_lines.append(f'\n\\subsubsection{{{t}}}\n')
            return
        if tag in ('h5', 'h6'):
            t = escape_latex_special(elem.get_text().strip())
            if t:
                latex_lines.append(f'\n\\textbf{{{t}}}\n')
            return
        
        # 段落
        if tag == 'p':
            t = get_text_with_inline(elem)
            if t:
                latex_lines.append(f'\n{t}\n')
            return
        
        # 递归div/span
        if tag in ('div', 'span'):
            for child in elem.children:
                process(child)
            return
        
        # 列表
        if tag == 'ul':
            items = []
            for li in elem.find_all('li', recursive=False):
                ti = get_text_with_inline(li)
                if ti:
                    items.append(ti)
            if items:
                latex_lines.append('\\begin{itemize}')
                for it in items:
                    latex_lines.append(f'\\item {it}')
                latex_lines.append('\\end{itemize}')
            return
        
        if tag == 'ol':
            items = []
            for li in elem.find_all('li', recursive=False):
                ti = get_text_with_inline(li)
                if ti:
                    items.append(ti)
            if items:
                latex_lines.append('\\begin{enumerate}')
                for it in items:
                    latex_lines.append(f'\\item {it}')
                latex_lines.append('\\end{enumerate}')
            return
        
        # 引用
        if tag == 'blockquote':
            latex_lines.append('\\begin{quote}')
            for child in elem.children:
                process(child)
            latex_lines.append('\\end{quote}')
            return
        
        # 代码块
        if tag == 'pre':
            code_text = elem.get_text().strip()
            latex_lines.append('\\begin{verbatim}')
            latex_lines.append(code_text)
            latex_lines.append('\\end{verbatim}')
            return
        
        # 行内
        if tag == 'code':
            t = elem.get_text().strip()
            if t:
                latex_lines.append(f'\\texttt{{{t}}}')
            return
        if tag in ('strong', 'b'):
            t = elem.get_text().strip()
            if t:
                latex_lines.append(f'\\textbf{{{t}}}')
            return
        if tag in ('em', 'i'):
            t = elem.get_text().strip()
            if t:
                latex_lines.append(f'\\textit{{{t}}}')
            return
        
        # 表格（使用新的渲染函数）
        if tag == 'table':
            tlatex = render_table(elem)
            if tlatex:
                latex_lines.append(tlatex)
            return
        
        # 分隔线
        if tag == 'hr':
            latex_lines.append('\\bigskip\\hrule\\bigskip')
            return
        
        # 图片（已由process_images_in_soup预处理）
        if tag == 'img':
            return
        
        # 图容器
        if 'story_image' in cls or 'story_image_container' in cls:
            for child in elem.children:
                process(child)
            return
        
        # 默认递归
        for child in elem.children:
            process(child)
    
    for child in preview_div.children:
        process(child)
    
    result = '\n'.join(latex_lines)
    result = re.sub(r'\n{4,}', '\n\n\n', result)
    # 修复：移除行内数学公式中的空行（LaTeX不允许$...$中有段落分隔）
    result = re.sub(r'\$\s*\n\s*\n\s*', '$ ', result)
    result = re.sub(r'\s*\n\s*\n\s*\$', ' $', result)
    return result


def build_tex_document(content):
    preamble = r"""% !TEX program = xelatex
\documentclass[12pt,a4paper,openany]{ctexbook}

\usepackage[top=2.5cm, bottom=2.5cm, left=2.5cm, right=2.5cm]{geometry}

% 数学
\usepackage{amsmath,amssymb,amsthm}
\usepackage{bm}
\allowdisplaybreaks

% 图片
\usepackage{graphicx}
\usepackage{float}

% 表格
\usepackage{array}
\usepackage{booktabs}
\usepackage{longtable}
\usepackage{tabularx}
\usepackage{adjustbox}

% 链接
\usepackage[colorlinks=true,linkcolor=blue,urlcolor=blue]{hyperref}

% 代码
\usepackage{fancyvrb}
\usepackage{listings}

% 页眉页脚
\usepackage{fancyhdr}
\pagestyle{fancy}
\fancyhf{}
\fancyhead[LE,RO]{\leftmark}
\fancyhead[RE,LO]{深度学习500问}
\fancyfoot[CE,CO]{\thepage}

\setcounter{secnumdepth}{-2}
\setcounter{tocdepth}{3}

\title{\Huge\textbf{深度学习500问}}
\author{编辑整理}
\date{\today}

\begin{document}

\maketitle
\thispagestyle{empty}

\tableofcontents
\newpage

"""

    postamble = r"""
\end{document}
"""
    return preamble + content + postamble


def compile_latex():
    tex_filename = os.path.basename(OUTPUT_TEX)
    print("使用: xelatex (支持中文)")
    
    for run in range(2):
        print(f"  [第{run+1}次编译]")
        result = subprocess.run(
            ['xelatex', '-interaction=nonstopmode', '-synctex=1', tex_filename],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            cwd=WORK_DIR,
            timeout=600
        )
        
        if result.stdout:
            errors = [l.strip() for l in result.stdout.split('\n') if l.startswith('!')]
            if errors:
                print(f"  [WARN] {len(errors)} 个编译错误")
                for e in errors[:8]:
                    print(f"    {e}")
        
        if os.path.exists(OUTPUT_PDF):
            print(f"  [OK] PDF已更新")
        else:
            print(f"  [ERROR] PDF未生成")
            log_file = OUTPUT_TEX.replace('.tex', '_compile.log')
            with open(log_file, 'w', encoding='utf-8') as f:
                f.write(result.stdout or '')
                f.write('\n\n=== STDERR ===\n')
                f.write(result.stderr or '')
            print(f"  日志: {log_file}")
            return False
    return os.path.exists(OUTPUT_PDF)


def _remove_blank_lines_in_inline_math(tex):
    """
    移除 $...$ 行内数学环境和 \\[...\\] display数学环境内的空行（段落分隔）。
    数学模式不允许段落分隔，否则会编译错误。
    使用字符级扫描，正确配对 $...$ 和 \\[...\\]。
    """
    result = []
    i = 0
    n = len(tex)
    while i < n:
        # 检测 \[...\] display math - 移除内部空行
        if tex[i:i+2] == '\\[':
            end = tex.find('\\]', i + 2)
            if end != -1:
                content = tex[i + 2:end]
                # 移除空行（段落分隔），压缩多余空白
                if '\n' in content and re.search(r'\n\s*\n', content):
                    content = re.sub(r'\n\s*\n+', ' ', content)
                    content = re.sub(r'\s+', ' ', content).strip()
                result.append('\\[' + content + '\\]')
                i = end + 2
                continue
        # 检测 $...$ inline math - 移除内部空行
        if tex[i] == '$':
            # 找到匹配的关闭 $（不允许多个$在同一对中）
            j = i + 1
            while j < n:
                if tex[j] == '$':
                    break
                # 跳过转义字符 \$
                if tex[j] == '\\' and j + 1 < n:
                    j += 2
                    continue
                j += 1
            if j < n:
                # 找到配对的 $，提取内容并压缩空行
                content = tex[i + 1:j]
                # 仅当内容含空行时才处理
                if '\n' in content and re.search(r'\n\s*\n', content):
                    content = re.sub(r'\n\s*\n+', ' ', content)
                    content = re.sub(r'\s+', ' ', content).strip()
                result.append('$' + content + '$')
                i = j + 1
                continue
        result.append(tex[i])
        i += 1
    return ''.join(result)


def _fix_mixed_display_math(tex):
    """
    修复含中文文本和嵌套$的 \\[...\\] 公式。
    原始HTML数据中，部分display math环境错误地包含了中文文本和嵌套的$...$，
    导致编译错误（Display math should end with $$、Bad math environment delimiter等）。
    只处理同时含中文和嵌套$的情况（避免误改含中文变量名的公式如 P_{青绿|是}）。
    处理策略：以第一个中文字符为界，前面是公式部分（移除嵌套$），后面是文本部分。
    """
    def fix_match(m):
        content = m.group(1)
        # 只处理同时含中文和嵌套$的公式
        if not (re.search(r'[\u4e00-\u9fff]', content) and content.count('$') > 0):
            return m.group(0)
        # 含中文和嵌套$，需要拆分
        match = re.search(r'[\u4e00-\u9fff]', content)
        idx = match.start()
        formula_part = content[:idx].rstrip()
        text_part = content[idx:]
        # 移除公式部分中的嵌套 $（\[...\] 已是数学模式，不需要 $...$）
        formula_part = formula_part.replace('$', '')
        # 清理尾部换行和空白
        formula_part = formula_part.rstrip()
        if formula_part:
            return f'\\[{formula_part}\\]\n{text_part}'
        else:
            return text_part

    return re.sub(r'\\\[(.*?)\\\]', fix_match, tex, flags=re.DOTALL)


def _has_raw_chinese(content):
    """检测公式中是否有 \\text{} 外的裸中文"""
    cleaned = re.sub(r'\\text\{[^}]*\}', '', content)
    return bool(re.search(r'[\u4e00-\u9fff]', cleaned))


def _wrap_chinese_in_math_envs(tex):
    """
    在数学环境中将中文包裹在 \\text{} 中，使其能正确显示。
    处理 \\[...\\] 和 align/eqnarray/gather/multline/flalign 环境。
    只处理不含 \\text 的公式（避免重复包裹）。
    """
    def wrap_content(content):
        if re.search(r'[\u4e00-\u9fff]', content) and '\\text' not in content:
            return _wrap_chinese_in_text(content)
        return content

    # 处理 \[...\]
    tex = re.sub(
        r'\\\[(.*?)\\\]',
        lambda m: '\\[' + wrap_content(m.group(1)) + '\\]',
        tex,
        flags=re.DOTALL
    )

    # 处理 align/eqnarray/gather/multline/flalign 环境
    for env in ['align', 'eqnarray', 'gather', 'multline', 'flalign']:
        pattern = re.compile(r'(\\begin\{' + env + r'\*?\})(.*?)(\\end\{' + env + r'\*?\})', re.DOTALL)
        tex = pattern.sub(
            lambda m: m.group(1) + wrap_content(m.group(2)) + m.group(3),
            tex
        )

    return tex


def _wrap_wide_display_math(tex):
    """
    将 \[...\] display math 包裹在 adjustbox 中（max width=\\textwidth），
    使过宽的公式自动缩放到页面宽度，不会超出右边界。
    跳过含 display 级环境（align/eqnarray/gather等）的公式，这些环境不能放在 $...$ 中。
    """
    result = []
    i = 0
    n = len(tex)
    while i < n:
        if tex[i:i+2] == '\\[':
            end = tex.find('\\]', i + 2)
            if end != -1:
                content = tex[i + 2:end].strip()
                # 跳过含 display 级环境的公式（这些环境不能放在 $...$ 中）
                if re.search(r'\\begin\{(eqnarray|align|gather|multline|flalign|alignat|equation)\*?\}', content):
                    result.append('\\[' + content + '\\]')
                    i = end + 2
                    continue
                # 跳过含嵌套 $ 的公式（说明原始数据混合了公式和文本，不能简单用 $...$ 包裹）
                if content.count('$') > 0:
                    result.append('\\[' + content + '\\]')
                    i = end + 2
                    continue
                # 跳过含裸中文的公式（\text{} 中的中文可以，$...$ 中允许 \text{}）
                if _has_raw_chinese(content):
                    result.append('\\[' + content + '\\]')
                    i = end + 2
                    continue
                # 移除 \tag{...} 命令（在 $...$ 中不允许，且不使用公式编号）
                content = re.sub(r'\\tag\{[^}]*\}', '', content)
                # 移除尾部 \\（gathered 中末尾 \\ 会导致错误）
                content = re.sub(r'\\\\\s*$', '', content).strip()
                # 包裹在 adjustbox 中，max width 使过宽公式自动缩放
                if '\\\\' in content:
                    # 含换行符的多行公式，用 gathered 环境包裹后 adjustbox 缩放
                    # gathered 在 $...$ 中是安全的（amsmath 设计用于数学模式）
                    result.append(
                        '\n\\begin{adjustbox}{max width=\\textwidth,center}\n'
                        '$\\displaystyle \\begin{gathered}\n' + content + '\n\\end{gathered}$\n'
                        '\\end{adjustbox}\n'
                    )
                else:
                    result.append(
                        '\n\\begin{adjustbox}{max width=\\textwidth,center}\n'
                        '$\\displaystyle ' + content + '$\n'
                        '\\end{adjustbox}\n'
                    )
                i = end + 2
                continue
        result.append(tex[i])
        i += 1
    return ''.join(result)


def _postprocess_tex(tex):
    """
    对生成的TeX文本进行后处理，修复常见的LaTeX问题：
    1. 移除$...$和\\[...\\]数学环境内的空行（数学模式不允许段落分隔）
    2. 把已被\\[...\\]包裹的display级环境（eqnarray/align/gather等）解套
    3. 修复\\left{ -> \\left\\{ 等缺少转义的大括号
    4. 修复源HTML中的MathJax排版错误（\\w_ -> w_ 等）
    5. 修复 \\left 与 \\right 之间的段落分隔
    6. 修复意外双反斜杠的LaTeX命令
    7. 转换Markdown语法（![alt](path)、**bold**）
    8. 修复未闭合的大括号（如\\sum{）
    9. 修复\\texttt{...}内的空行问题
    10. 转义文本中的\\digit（如\\001）为\\textbackslash
    """
    # 1. 移除 $...$ 和 \[...\] 内的空行（使用字符级扫描，正确配对）
    tex = _remove_blank_lines_in_inline_math(tex)

    # 2. 把 \[\n\begin{eqnarray}...\end{eqnarray}\n\] 解套为 \begin{eqnarray}...\end{eqnarray}
    #    因为 eqnarray/align/gather 等本身已是display数学环境，不能再被 \[...\] 包裹
    def _unwrap_display_env(m):
        inner = m.group(1).strip()
        if re.search(r'\\begin\{(eqnarray|align|gather|multline|flalign|alignat)\*?\}', inner):
            return f'\n{inner}\n'
        return m.group(0)
    tex = re.sub(r'\\\[\s*(.*?)\s*\\\]', _unwrap_display_env, tex, flags=re.DOTALL)

    # 3. 修复 \left{ → \left\{ (缺少转义的大括号)
    tex = tex.replace(r'\left{', r'\left\{')
    tex = tex.replace(r'\right{', r'\right\{')

    # 4. 修复 \left 和 \right 之间不可有空白段落分隔
    tex = re.sub(r'(\\left[^\\]*?)\s*\n\s*\n\s*', r'\1 ', tex)
    tex = re.sub(r'(\\right[^\\\n]*?)\s*\n\s*\n\s*', r'\1 ', tex)

    # 5. 修复意外双反斜杠的LaTeX命令 (\\command -> \command)
    tex = re.sub(r'\\(\\[a-zA-Z]+)', r'\1', tex)

    # 6. 修复源代码中已知的错误命令（源自原始HTML的MathJax排版错误）
    tex = tex.replace(r'\w_', 'w_')
    tex = tex.replace(r'\x_', 'x_')

    # 7. 转换Markdown图片语法 ![alt](path) → [图片: path]
    tex = re.sub(r'!\[[^\]]*\]\(([^)]+)\)', r'[图片: \1]', tex)

    # 8. 转换Markdown粗体语法 **text** → \textbf{text}（在verbatim环境外）
    #    先保护verbatim环境
    verb_blocks = []
    def save_verb(m):
        verb_blocks.append(m.group(0))
        return f'<<<VB{len(verb_blocks)-1}>>>'
    tex = re.sub(r'\\begin\{verbatim\}.*?\\end\{verbatim\}', save_verb, tex, flags=re.DOTALL)
    tex = re.sub(r'\*\*(.+?)\*\*', r'\\textbf{\1}', tex)
    for i, block in enumerate(verb_blocks):
        tex = tex.replace(f'<<<VB{i}>>>', block)

    # 9. 修复 \texttt{...} 内的空行（\texttt不支持段落分隔）
    #    将 \texttt{...} 内的空行替换为空格
    def _fix_texttt_blanks(m):
        content = m.group(1)
        content = re.sub(r'\n\s*\n+', ' ', content)
        content = re.sub(r'\s+', ' ', content).strip()
        return f'\\texttt{{{content}}}'
    tex = re.sub(r'\\texttt\{((?:[^{}]|\{[^}]*\})*)\}', _fix_texttt_blanks, tex, flags=re.DOTALL)

    # 10. 转义文本中的 \digit（如 \001）为 \textbackslash digit
    #     LaTeX会将 \0 解释为控制序列，需要转义反斜杠
    #     保护verbatim环境不被修改
    verb_blocks2 = []
    def save_verb2(m):
        verb_blocks2.append(m.group(0))
        return f'<<<VB2{len(verb_blocks2)-1}>>>'
    tex = re.sub(r'\\begin\{verbatim\}.*?\\end\{verbatim\}', save_verb2, tex, flags=re.DOTALL)

    def _escape_backslash_digit(m):
        return r'\textbackslash{}' + m.group(1)
    # 仅在非数学、非命令的文本中转义 \digit
    # 保护已有的LaTeX命令（\command）
    tex = re.sub(r'\\(\d)', _escape_backslash_digit, tex)

    for i, block in enumerate(verb_blocks2):
        tex = tex.replace(f'<<<VB2{i}>>>', block)

    # 11. 修复未闭合的大括号（如 \sum{ 在公式末尾缺少 }）
    #     检测 $...$ 内的 \sum{、\frac{、\hat{ 等未闭合情况
    #     注意：\{ 和 \} 是转义的字面量大括号，不计入分组深度
    def _count_unbalanced_braces(content):
        """统计未配对的分组大括号数量，跳过 \{ \} 等转义大括号"""
        depth = 0
        i = 0
        n = len(content)
        while i < n:
            # 跳过转义字符 \{ \} \\ 等
            if content[i] == '\\' and i + 1 < n:
                i += 2
                continue
            if content[i] == '{':
                depth += 1
            elif content[i] == '}':
                depth -= 1
                if depth < 0:
                    depth = 0
            i += 1
        return depth

    def _fix_unclosed_braces_inline(m):
        content = m.group(1)
        depth = _count_unbalanced_braces(content)
        if depth > 0:
            content = content + '}' * depth
        return '$' + content + '$'

    # 修复 $...$ 内的未闭合大括号
    tex = re.sub(r'\$([^$]*?)\$', _fix_unclosed_braces_inline, tex, flags=re.DOTALL)

    # 修复 \[...\] 内的未闭合大括号
    def _fix_unclosed_braces_display(m):
        content = m.group(1)
        depth = _count_unbalanced_braces(content)
        if depth > 0:
            content = content + '}' * depth
        return '\\[' + content + '\\]'

    tex = re.sub(r'\\\[(.*?)\\\]', _fix_unclosed_braces_display, tex, flags=re.DOTALL)

    # 12. 移除所有 \tag{...} 命令（不使用公式编号，且 \tag 在很多环境中不合法）
    tex = re.sub(r'\\tag\{[^}]*\}', '', tex)

    # 13. 移除多余的 \begin{equation}...\end{equation} 环境标签
    #     equation 环境不能嵌套在 \[...\] 中，也不能放在 adjustbox 的 $...$ 中
    #     所有 display math 已被 \[...\] 包裹，equation 标签是多余的
    tex = re.sub(r'\\begin\{equation\*?\}', '', tex)
    tex = re.sub(r'\\end\{equation\*?\}', '', tex)

    # 14. 修复空的 array 列规范 \begin{array}{} -> \begin{array}{l}
    #     HTML原始数据中部分 array 环境的列规范为空，导致编译错误
    tex = re.sub(r'\\begin\{array\}\{\s*\}', r'\\begin{array}{l}', tex)

    # 15. 修复 \boldsymbol 后面缺少花括号的情况（单字符参数）
    #     \boldsymbol w -> \boldsymbol{w}（更安全，避免下标/上标中的解析问题）
    tex = re.sub(r'\\boldsymbol\s+([a-zA-Z])(?![a-zA-Z0-9])', r'\\boldsymbol{\1}', tex)
    #     修复下标/上标中的 \boldsymbol{...} -> {\boldsymbol{...}}
    #     _\boldsymbol{w} 在 LaTeX 中会报 Missing { 错误，需要 _{\boldsymbol{w}}
    tex = re.sub(r'([_\^])\\boldsymbol\{([^}]*)\}', r'\1{\\boldsymbol{\2}}', tex)

    # 16. 修复含中文文本的 \[...\] 公式（原始数据混合了公式和文本）
    #     将公式部分和中文文本部分拆分，避免编译错误
    tex = _fix_mixed_display_math(tex)

    # 17. 将数学环境中的中文包裹在 \text{} 中，使其能正确显示
    #     处理 \[...\] 和 align/eqnarray 等环境中的中文
    tex = _wrap_chinese_in_math_envs(tex)

    # 18. 修复 \mathop{\arg\max} -> \arg\max（避免 Missing { 错误）
    tex = re.sub(r'\\mathop\{\\arg\\max\}', r'\\arg\\max', tex)

    # 19. 将 \[...\] display math 包裹在 adjustbox 中，使过宽公式自动缩放到页面宽度
    tex = _wrap_wide_display_math(tex)

    return tex


def main():
    print("=" * 60)
    print("HTML -> LaTeX -> PDF 转换工具 v4")
    print("=" * 60)
    
    # 清理旧的图片目录
    import shutil
    if os.path.exists(IMG_DIR):
        shutil.rmtree(IMG_DIR)
    os.makedirs(IMG_DIR, exist_ok=True)
    _image_counter[0] = 0
    
    html_files = sorted(glob.glob(os.path.join(WORK_DIR, "*.html")))
    html_files = [f for f in html_files if not os.path.basename(f).startswith('convert')]
    html_files = [f for f in html_files if 'output' not in os.path.basename(f)]
    html_files = [f for f in html_files if 'debug' not in os.path.basename(f)]
    html_files = [f for f in html_files if 'check_' not in os.path.basename(f)]
    html_files = [f for f in html_files if '_preprocessed' not in f]
    
    print(f"\n找到 {len(html_files)} 个HTML章节文件")
    
    all_chapters = []
    
    for i, fpath in enumerate(html_files, 1):
        fname = os.path.basename(fpath)
        print(f"\n[{i}/{len(html_files)}] {fname}")
        
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # 预处理：处理原始 $$...$$ display math
            content = preprocess_raw_dollar_math(content)
            
            # 移除零宽空格(U+200B)，它们会导致LaTeX编译错误
            content = content.replace('\u200b', '')
            
            # 移除style和link标签
            content = re.sub(r'<style[^>]*>.*?</style>', '', content, flags=re.DOTALL)
            content = re.sub(r'<link[^>]*/?>', '', content)
            
            soup = BeautifulSoup(content, 'lxml')
            
            # DOM中处理数学公式
            process_math_in_soup(soup)
            
            # 处理图片
            html_dir = os.path.dirname(fpath)
            process_images_in_soup(soup, html_dir)
            
            # 转换为LaTeX
            latex = html_to_latex(soup)
            
            if latex.strip():
                all_chapters.append(latex)
                print(f"  [OK] {len(latex)} 字符")
            else:
                print(f"  [WARN] 内容为空")
        except Exception as e:
            print(f"  [ERROR] {e}")
            import traceback
            traceback.print_exc()
    
    if not all_chapters:
        print("\n[ERROR] 无有效内容")
        return
    
    print(f"\n合并 {len(all_chapters)} 个章节...")
    full = '\n'.join(all_chapters)
    
    print("构建LaTeX文档...")
    tex = build_tex_document(full)
    
    # 后处理：修复常见的LaTeX问题
    tex = _postprocess_tex(tex)
    
    with open(OUTPUT_TEX, 'w', encoding='utf-8') as f:
        f.write(tex)
    print(f"[OK] TeX文件: {OUTPUT_TEX}")
    print(f"  大小: {len(tex):,} 字符")
    
    print(f"\n编译LaTeX -> PDF...")
    success = compile_latex()
    
    if success:
        size = os.path.getsize(OUTPUT_PDF)
        print(f"\n{'=' * 60}")
        print(f"[SUCCESS] PDF生成成功!")
        print(f"  路径: {OUTPUT_PDF}")
        print(f"  大小: {size:,} 字节 ({size/1024:.1f} KB)")
        print(f"{'=' * 60}")
    else:
        print(f"\n[ERROR] PDF未成功生成")
    
    # 清理辅助文件
    base = os.path.splitext(os.path.basename(OUTPUT_TEX))[0]
    for ext in ['.aux', '.log', '.out', '.toc', '.synctex.gz']:
        p = os.path.join(WORK_DIR, base + ext)
        if os.path.exists(p):
            try:
                os.remove(p)
            except:
                pass


if __name__ == '__main__':
    main()
