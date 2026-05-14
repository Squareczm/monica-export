"""Convert Monica export markdown to formatted Word document."""
import re
from pathlib import Path
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

MD_PATH = Path(__file__).parent / 'monica_conversations_export.md'
DOCX_PATH = Path(__file__).parent / 'monica_conversations_export.docx'


def set_run_font(run, name='Microsoft YaHei', east_asia='微软雅黑'):
    run.font.name = name
    run.element.rPr.rFonts.set(qn('w:eastAsia'), east_asia)


def add_styled_paragraph(doc, text, style=None, bold=False, italic=False,
                         font_size=None, color=None, space_after=None):
    p = doc.add_paragraph(style=style)
    run = p.add_run(text)
    set_run_font(run)
    if bold:
        run.bold = True
    if italic:
        run.italic = True
    if font_size:
        run.font.size = Pt(font_size)
    if color:
        run.font.color.rgb = RGBColor(*color)
    if space_after is not None:
        p.paragraph_format.space_after = Pt(space_after)
    return p


def process_inline(text):
    """Strip markdown inline formatting, return (cleaned_text, is_bold, is_italic)."""
    bold = False
    italic = False
    if text.startswith('**') and text.endswith('**'):
        text = text[2:-2]
        bold = True
    if text.startswith('*') and text.endswith('*'):
        text = text[1:-1]
        italic = True
    return text, bold, italic


def convert():
    lines = MD_PATH.read_text('utf-8').splitlines()
    doc = Document()

    style = doc.styles['Normal']
    style.font.name = 'Microsoft YaHei'
    style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    style.font.size = Pt(10.5)
    style.paragraph_format.space_after = Pt(4)

    in_table = False
    table_rows = []
    in_code = False
    code_lines = []
    skip_separator = False

    i = 0
    while i < len(lines):
        line = lines[i]

        # Code blocks
        if line.strip().startswith('```'):
            if in_code:
                code_text = '\n'.join(code_lines)
                p = doc.add_paragraph()
                run = p.add_run(code_text)
                run.font.name = 'Consolas'
                run.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                run.font.size = Pt(9)
                run.font.color.rgb = RGBColor(40, 40, 40)
                p.paragraph_format.space_after = Pt(6)
                code_lines = []
                in_code = False
            else:
                in_code = True
            i += 1
            continue

        if in_code:
            code_lines.append(line)
            i += 1
            continue

        # Skip horizontal rules
        if line.strip() == '---':
            i += 1
            continue

        # Title (# heading)
        if line.startswith('# ') and not line.startswith('## '):
            title = line[2:].strip()
            p = doc.add_paragraph()
            run = p.add_run(title)
            set_run_font(run)
            run.bold = True
            run.font.size = Pt(20)
            run.font.color.rgb = RGBColor(0, 51, 102)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(12)
            i += 1
            continue

        # H2 (## heading) - conversation title
        if line.startswith('## ') and not line.startswith('### '):
            heading = line[3:].strip()
            if heading == '目录':
                doc.add_page_break()
                add_styled_paragraph(doc, heading, bold=True, font_size=16,
                                     color=(0, 51, 102), space_after=8)
            else:
                doc.add_page_break()
                add_styled_paragraph(doc, heading, bold=True, font_size=14,
                                     color=(0, 51, 102), space_after=6)
            i += 1
            continue

        # H3 (### heading) - message role
        if line.startswith('### '):
            role_text = line[4:].strip()
            if role_text.startswith('你'):
                add_styled_paragraph(doc, '👤 ' + role_text, bold=True, font_size=11,
                                     color=(0, 100, 0), space_after=2)
            elif role_text.startswith('AI'):
                add_styled_paragraph(doc, '🤖 ' + role_text, bold=True, font_size=11,
                                     color=(0, 51, 153), space_after=2)
            elif '错误' in role_text:
                add_styled_paragraph(doc, role_text, bold=True, font_size=11,
                                     color=(180, 0, 0), space_after=2)
            else:
                add_styled_paragraph(doc, role_text, bold=True, font_size=11,
                                     space_after=2)
            i += 1
            continue

        # Table
        if '|' in line and line.strip().startswith('|'):
            if not in_table:
                in_table = True
                table_rows = []
            cells = [c.strip() for c in line.strip().split('|')[1:-1]]
            if cells and not all(set(c) <= {'-', ':'} for c in cells):
                table_rows.append(cells)
            i += 1
            # Check if next line is still table
            if i < len(lines) and '|' in lines[i] and lines[i].strip().startswith('|'):
                continue
            else:
                # Flush table
                if table_rows:
                    num_cols = max(len(r) for r in table_rows)
                    tbl = doc.add_table(rows=len(table_rows), cols=num_cols)
                    tbl.alignment = WD_TABLE_ALIGNMENT.LEFT
                    tbl.style = 'Light Shading'
                    for ri, row_data in enumerate(table_rows):
                        for ci, cell_text in enumerate(row_data):
                            if ci < num_cols:
                                cell = tbl.cell(ri, ci)
                                cell.text = cell_text.strip('`')
                                for paragraph in cell.paragraphs:
                                    paragraph.paragraph_format.space_after = Pt(2)
                                    for run in paragraph.runs:
                                        run.font.size = Pt(9)
                in_table = False
                table_rows = []
            continue

        # Bullet list (TOC items)
        if re.match(r'^\d+\.\s', line):
            text = re.sub(r'^\d+\.\s', '', line).strip()
            text = text.replace('**', '')
            p = doc.add_paragraph(text, style='List Number')
            p.paragraph_format.space_after = Pt(2)
            for run in p.runs:
                run.font.size = Pt(9)
            i += 1
            continue

        # Metadata lines (- **key**: value)
        if line.startswith('- **'):
            text = line[2:].replace('**', '')
            add_styled_paragraph(doc, text, font_size=10, space_after=2)
            i += 1
            continue

        # Timestamp (*2026-...*)
        if line.startswith('*') and line.endswith('*') and not line.startswith('**'):
            ts = line.strip('*').strip()
            add_styled_paragraph(doc, ts, italic=True, font_size=9,
                                 color=(120, 120, 120), space_after=2)
            i += 1
            continue

        # Blockquote
        if line.startswith('> '):
            text = line[2:].strip()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.3)
            run = p.add_run(text)
            set_run_font(run)
            run.italic = True
            run.font.size = Pt(10)
            run.font.color.rgb = RGBColor(100, 100, 100)
            i += 1
            continue

        # Empty line
        if not line.strip():
            i += 1
            continue

        # Normal paragraph (message content)
        text = line.strip()
        if text.startswith('*(') and text.endswith(')*'):
            add_styled_paragraph(doc, text.strip('*'), italic=True, font_size=9,
                                 color=(150, 150, 150), space_after=4)
        else:
            p = doc.add_paragraph()
            run = p.add_run(text)
            set_run_font(run)
            run.font.size = Pt(10)
            p.paragraph_format.space_after = Pt(4)

        i += 1

    doc.save(str(DOCX_PATH))
    print(f'Saved: {DOCX_PATH}', flush=True)
    print(f'Size: {DOCX_PATH.stat().st_size:,} bytes', flush=True)


if __name__ == '__main__':
    convert()
