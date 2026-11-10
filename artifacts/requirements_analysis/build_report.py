from pathlib import Path
import re
import json
import html
import hashlib

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.platypus import (
    BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, PageBreak,
    LongTable, TableStyle, Flowable, KeepTogether, CondPageBreak
)
from reportlab.platypus.tableofcontents import TableOfContents


ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'docs/vkr/06_system_requirements'
OUT = ROOT / 'output/requirements'
OUT.mkdir(parents=True, exist_ok=True)
FONT = Path('C:/Windows/Fonts')
for name, filename in [('Arial', 'arial.ttf'), ('Arial-Bold', 'arialbd.ttf'),
                       ('Arial-Italic', 'ariali.ttf'), ('Arial-BoldItalic', 'arialbi.ttf')]:
    pdfmetrics.registerFont(TTFont(name, str(FONT / filename)))
pdfmetrics.registerFontFamily('Arial', normal='Arial', bold='Arial-Bold', italic='Arial-Italic', boldItalic='Arial-BoldItalic')

styles = getSampleStyleSheet()
styles.add(ParagraphStyle('ReportBody', fontName='Arial', fontSize=10, leading=14.4,
    textColor=colors.black, spaceAfter=6.2, allowWidows=0, allowOrphans=0))
styles.add(ParagraphStyle('ReportH1', fontName='Arial-Bold', fontSize=20, leading=25,
    spaceAfter=16, keepWithNext=True, textColor=colors.black))
styles.add(ParagraphStyle('ReportH2', fontName='Arial-Bold', fontSize=14, leading=18,
    spaceBefore=15, spaceAfter=9, keepWithNext=True, textColor=colors.black))
styles.add(ParagraphStyle('ReportH3', fontName='Arial-Bold', fontSize=11.7, leading=16,
    spaceBefore=12, spaceAfter=7, keepWithNext=True, textColor=colors.black))
styles.add(ParagraphStyle('ReportCell', fontName='Arial', fontSize=8.6, leading=12.2,
    spaceAfter=1, splitLongWords=True))
styles.add(ParagraphStyle('ReportCellHead', parent=styles['ReportCell'], fontName='Arial-Bold',
    textColor=colors.white, fontSize=8.7, leading=12.2))
styles.add(ParagraphStyle('ReportList', parent=styles['ReportBody'], leftIndent=15,
    firstLineIndent=-12, spaceAfter=4.8))
styles.add(ParagraphStyle('ReportSmall', parent=styles['ReportBody'], fontSize=9, leading=13,
    textColor=colors.HexColor('#333333')))

def inline(s):
    s = html.escape(s, quote=False)
    # Local links become readable labels in PDF; sources are listed in part 1.
    s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1', s)
    s = re.sub(r'`([^`]+)`', r'<font name="Arial">\1</font>', s)
    s = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', s)
    return s

class ProcessDiagram(Flowable):
    def __init__(self, width=490, height=125):
        super().__init__()
        self.width, self.height = width, height

    def draw(self):
        c = self.canv
        bw, gap, by, bh = (self.width - 40) / 3, 20, 40, 63
        labels = [('BP 01', 'Формирование', 'профессии'),
                  ('BP 02', 'План', 'сотрудника'),
                  ('BP 03', 'Контроль', 'и корректировка')]
        for i, lines in enumerate(labels):
            x = i * (bw + gap)
            c.setFillColor(colors.HexColor('#f3f4f5'))
            c.setStrokeColor(colors.HexColor('#b5b9bf'))
            c.roundRect(x, by, bw, bh, 4, fill=1, stroke=1)
            c.setFillColor(colors.black)
            for j, line in enumerate(lines):
                c.setFont('Arial-Bold' if j == 0 else 'Arial', 9.5 if j == 0 else 10)
                c.drawCentredString(x + bw / 2, by + bh - 17 - j*15, line)
            if i < 2:
                ax, ay = x+bw+2, by+bh/2
                c.setStrokeColor(colors.HexColor('#555555'))
                c.line(ax, ay, ax+gap-4, ay)
                c.line(ax+gap-4, ay, ax+gap-8, ay+3)
                c.line(ax+gap-4, ay, ax+gap-8, ay-3)
        c.setStrokeColor(colors.HexColor('#555555'))
        c.line(self.width - bw/2, by, self.width - bw/2, 21)
        c.line(self.width - bw/2, 21, bw+gap+bw/2, 21)
        c.line(bw+gap+bw/2, 21, bw+gap+bw/2, by-2)
        c.line(bw+gap+bw/2, by-2, bw+gap+bw/2-3, by-6)
        c.line(bw+gap+bw/2, by-2, bw+gap+bw/2+3, by-6)
        c.setFont('Arial', 8.5)
        c.drawCentredString(self.width*0.70, 8, 'Утверждение изменений оставшейся части')

PAGE_W, PAGE_H = A4
MARGIN = 47
WIDTH = PAGE_W - 2 * MARGIN

class Report(BaseDocTemplate):
    def __init__(self, filename):
        super().__init__(str(filename), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
            topMargin=45, bottomMargin=43,
            title='Система адаптации сотрудников Требования бизнес процессы и сценарии использования',
            author='', subject='Единая постановка по материалам обсуждения от 26 октября 2026 года')
        self.addPageTemplates(PageTemplate('normal', [Frame(MARGIN,43,WIDTH,PAGE_H-88,
            leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)], onPage=self.footer))
        self.heading_index = 0

    def footer(self, canvas, doc):
        canvas.saveState()
        canvas.setFont('Arial', 8)
        canvas.setFillColor(colors.HexColor('#666666'))
        canvas.drawString(MARGIN, 23, 'Система адаптации сотрудников')
        canvas.drawRightString(PAGE_W-MARGIN, 23, str(doc.page))
        canvas.restoreState()

    def afterFlowable(self, f):
        if isinstance(f, Paragraph) and f.style.name == 'ReportH1':
            text = f.getPlainText()
            key = 'part_' + hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text, key, level=0, closed=False)
            self.notify('TOCEntry', (0, text, self.page, key))

def table(rows):
    n = len(rows[0])
    # Widths follow the table's data rather than equal-width defaults.
    heads = ' '.join(rows[0])
    if rows[0][0] == 'ID' and n == 4:
        ratios = [.11, .34, .43, .12] if rows[0][-1] == 'Приоритет' else [.12,.30,.39,.19]
    elif rows[0][0] == 'ID' and n == 5:
        ratios = [.10,.31,.35,.15,.09]
    elif n == 4 and rows[0][0] == 'Требование':
        ratios = [.14,.14,.22,.50]
    elif n == 4 and rows[0][0] == 'Шаг':
        ratios = [.07,.34,.40,.19]
    elif n == 5:
        ratios = [.10,.30,.34,.17,.09]
    elif n == 4:
        ratios = [.20,.27,.21,.32]
    elif n == 3 and rows[0][0] == 'Шаг':
        ratios = [.08,.22,.70]
    elif n == 3:
        ratios = [.24,.37,.39]
    elif n == 2:
        ratios = [.25,.75]
    else:
        ratios = [1/n]*n
    cells = [[Paragraph(inline(s), styles['ReportCellHead'] if i==0 else styles['ReportCell'])
              for s in r] for i,r in enumerate(rows)]
    t = LongTable(cells, colWidths=[WIDTH*r for r in ratios], repeatRows=1, hAlign='LEFT',
        spaceBefore=4, spaceAfter=11)
    commands = [
        ('BACKGROUND',(0,0),(-1,0),colors.HexColor('#34383c')),
        ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f5f6f7')]),
        ('GRID',(0,0),(-1,-1),.45,colors.HexColor('#d9d9d9')),
        ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
        ('LEFTPADDING',(0,0),(-1,-1),6),('RIGHTPADDING',(0,0),(-1,-1),6),
        ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),
    ]
    t.setStyle(TableStyle(commands))
    return t

def add_markdown(text, story):
    lines=text.splitlines()
    i=0
    while i<len(lines):
        s=lines[i].strip()
        if not s:
            i+=1;continue
        if s.startswith('```'):
            i+=1
            while i<len(lines) and not lines[i].strip().startswith('```'):
                i+=1
            story.append(ProcessDiagram(WIDTH))
            i+=1;continue
        if s.startswith('|'):
            rows=[]
            while i<len(lines) and lines[i].strip().startswith('|'):
                r=[v.strip() for v in lines[i].strip().strip('|').split('|')]
                if not all(re.fullmatch(r':?-+:?',v or ' ') for v in r):
                    rows.append(r)
                i+=1
            if any(len(r)!=len(rows[0]) for r in rows):
                raise ValueError('Malformed table '+str(rows[0]))
            story.append(table(rows));continue
        m=re.match(r'^(#{1,3})\s+(.+)$',s)
        if m:
            level=len(m.group(1))
            if level==1: story.append(PageBreak())
            hstyle=styles['ReportH'+str(level)]
            # Keep a table header and its first row with the heading, but allow
            # the rest of a long table to use the current page.
            j=i+1
            while j<len(lines) and not lines[j].strip(): j+=1
            if level>1 and j<len(lines) and lines[j].strip().startswith('|'):
                story.append(CondPageBreak(105))
                hstyle=ParagraphStyle('TableHeading',parent=hstyle,keepWithNext=False)
            story.append(Paragraph(inline(m.group(2)),hstyle))
            i+=1;continue
        m=re.match(r'^(\d+\.|-)\s+(.+)$',s)
        if m:
            marker = '•' if m.group(1)=='-' else m.group(1)
            story.append(Paragraph(inline(marker+' '+m.group(2)),styles['ReportList']))
            i+=1;continue
        p=[s];i+=1
        while i<len(lines) and lines[i].strip() and not re.match(r'^(#|\||```|\d+\.\s|-\s)',lines[i].strip()):
            p.append(lines[i].strip());i+=1
        paragraph_text=' '.join(p)
        paragraph_style=styles['ReportBody']
        if paragraph_text.endswith(':'):
            paragraph_style=ParagraphStyle('ListLead',parent=paragraph_style,keepWithNext=True)
        story.append(Paragraph(inline(paragraph_text),paragraph_style))

parts=[
    ('01_requirements_and_processes.md','Часть 1 Требования и бизнес процессы'),
    ('02_core_topics_use_cases.md','Часть 2 Основные темы дипломов'),
    ('03_supporting_topics_use_cases.md','Часть 3 Поддерживающие темы дипломов'),
    ('04_traceability_and_acceptance.md','Часть 4 Трассировка и приёмка'),
]

story=[]
story.append(Spacer(1,26))
story.append(Paragraph('Система адаптации<br/>сотрудников',ParagraphStyle('CoverTitle',fontName='Arial-Bold',fontSize=29,leading=36,textColor=colors.black,spaceAfter=21)))
story.append(Paragraph('Требования бизнес процессы<br/>и сценарии использования',ParagraphStyle('CoverSub',fontName='Arial',fontSize=19,leading=26,textColor=colors.black,spaceAfter=20)))
story.append(Paragraph('26 октября 2026 года  ·  Версия 1.0', styles['ReportSmall']))
story.append(Spacer(1,17))
story.append(Paragraph('Единая постановка для команды дипломного проекта по системе геймификации и адаптации. Основа работы — три связанных процесса и общий план, к которому обращаются все модули.',styles['ReportBody']))
story.append(Spacer(1,10))
story.append(ProcessDiagram(WIDTH))
story.append(Spacer(1,10))
story.append(Paragraph('Пакет содержит 9 бизнес требований, 32 функциональных требования и 20 сценариев по пяти темам. Для требований указаны процессы, UC и проверяемые результаты. Прямые указания встречи отделены от проектных предложений.',styles['ReportBody']))
story.append(Paragraph('Основание — расшифровка встречи, три приложенных PDF, схема на доске и материалы репозитория. Целевые функции описаны отдельно от подтверждённых заготовок в коде.',styles['ReportBody']))
story.append(Spacer(1,14))
story.append(Paragraph('Содержание', styles['ReportH2']))
toc=TableOfContents()
toc.levelStyles=[ParagraphStyle('TocPart',fontName='Arial',fontSize=10,leading=16,leftIndent=0,firstLineIndent=0,spaceBefore=5,textColor=colors.black)]
story.append(toc)

combined=['# Система адаптации сотрудников','',
          'Требования, бизнес процессы и сценарии использования. Версия 1.0 от 26 октября 2026 года.','']
for filename,title in parts:
    text=(SRC/filename).read_text(encoding='utf-8')
    text=re.sub(r'^# .+$','# '+title,text,count=1,flags=re.M)
    combined.append(text)
    combined.append('\n')
    add_markdown(text,story)

master='\n'.join(combined)
master=master.replace('](01_requirements_and_processes.md)',']('+str(SRC/'01_requirements_and_processes.md').replace('\\','/')+')')
(OUT/'gamification_requirements_and_use_cases.md').write_text(master,encoding='utf-8')
pdf=OUT/'gamification_requirements_and_use_cases.pdf'
Report(pdf).multiBuild(story)

from pypdf import PdfReader
reader=PdfReader(pdf)
summary={'pages':len(reader.pages),'words':len(master.split()),'pdf_bytes':pdf.stat().st_size,
         'source_files':[x[0] for x in parts]}
(ROOT/'artifacts/requirements_analysis/build_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False))
