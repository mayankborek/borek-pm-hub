from pathlib import Path
import json, re, html, unicodedata
import mistune
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer,
    PageBreak, NextPageTemplate, LongTable, TableStyle, KeepTogether)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT/'docs/audits/2026-12-24'
DEST = ROOT/'output/pdf/Borek-Flow-Platform-Audit-and-Backlog.pdf'
DEST.parent.mkdir(parents=True, exist_ok=True)
FONT = ROOT/'backend/app/assets/fonts'
pdfmetrics.registerFont(TTFont('Inter', str(FONT/'Inter-Regular.ttf')))
pdfmetrics.registerFont(TTFont('InterBold', str(FONT/'Inter-Bold.ttf')))
pdfmetrics.registerFontFamily('Inter', normal='Inter', bold='InterBold', italic='Inter', boldItalic='InterBold')
NAVY=colors.HexColor('#121936'); BLUE=colors.HexColor('#2859C5'); GRAY=colors.HexColor('#536078')
PALE=colors.HexColor('#F1F4FA'); LINE=colors.HexColor('#D7DEEB')
styles=getSampleStyleSheet()
styles.add(ParagraphStyle(name='BodyAudit', fontName='Inter', fontSize=9.5, leading=14,
    textColor=NAVY, spaceAfter=7, splitLongWords=True, allowWidows=0, allowOrphans=0))
styles.add(ParagraphStyle(name='H2Audit', parent=styles['BodyAudit'], fontName='InterBold',
    fontSize=19, leading=24, textColor=NAVY, spaceBefore=12, spaceAfter=14, keepWithNext=True))
styles.add(ParagraphStyle(name='H3Audit', parent=styles['BodyAudit'], fontName='InterBold',
    fontSize=12.5, leading=17, textColor=BLUE, spaceBefore=10, spaceAfter=7, keepWithNext=True))
styles.add(ParagraphStyle(name='CellAudit', parent=styles['BodyAudit'], fontSize=8.2, leading=11.6, spaceAfter=0))
styles.add(ParagraphStyle(name='HeadCellAudit', parent=styles['CellAudit'], fontName='InterBold', textColor=colors.white))
styles.add(ParagraphStyle(name='SmallAudit', parent=styles['BodyAudit'], fontSize=8, leading=11, textColor=GRAY))
styles.add(ParagraphStyle(name='CoverTitle', fontName='InterBold', fontSize=34, leading=42, textColor=NAVY, spaceAfter=20))
styles.add(ParagraphStyle(name='CoverSub', fontName='Inter', fontSize=15, leading=23, textColor=GRAY, spaceAfter=16))
styles.add(ParagraphStyle(name='LabelAudit', parent=styles['BodyAudit'], fontName='InterBold', fontSize=8,
    leading=11, textColor=BLUE, spaceBefore=7, spaceAfter=3, keepWithNext=True))
styles.add(ParagraphStyle(name='FindingTitle', parent=styles['H2Audit'], fontSize=22, leading=28))

def clean(s):
    s=unicodedata.normalize('NFC',s)
    return s.translate(str.maketrans({'\u2010':'-','\u2011':'-','\u2012':'-','\u2013':'-',
        '\u2014':' - ','\u2212':'-','\u2192':' -> ','\u2265':'>=','\u202f':' ','\u00a0':' '}))

def plain(tokens):
    return ''.join(t.get('raw','') if not t.get('children') else plain(t['children']) for t in tokens)

def inline(tokens):
    parts=[]
    for t in tokens:
        typ=t['type']; raw=html.escape(clean(t.get('raw','')))
        if typ=='text': parts.append(raw)
        elif typ=='strong': parts.append('<b>'+inline(t['children'])+'</b>')
        elif typ=='emphasis': parts.append('<i>'+inline(t['children'])+'</i>')
        elif typ=='codespan': parts.append('<font color="#2859C5">'+raw+'</font>')
        elif typ=='link':
            url=t.get('attrs',{}).get('url','')
            # Companion artifacts remain linked to their local source files.
            if not url.startswith(('http:','https:','file:')):
                if re.match(r'^[A-Za-z]:[/\\]',url):
                    url='file:///'+url.replace('\\','/')
                elif not url.startswith('#'):
                    url=(SOURCE/url).resolve().as_uri()
            if url.startswith('#'):parts.append(inline(t['children']))
            else:parts.append('<a href="'+html.escape(url,quote=True)+'" color="#2859C5">'+inline(t['children'])+'</a>')
        elif typ in ('softbreak','linebreak'): parts.append(' ' if typ=='softbreak' else '<br/>')
        elif 'children' in t:parts.append(inline(t['children']))
        else:parts.append(raw)
    return ''.join(parts)

def para(text,style='BodyAudit'):
    return Paragraph(text,styles[style])

def footer(canvas,doc):
    w,h=canvas._pagesize
    canvas.saveState()
    if doc.page>1:
        canvas.setStrokeColor(LINE);canvas.line(42,h-35,w-42,h-35)
        canvas.setFont('InterBold',8);canvas.setFillColor(NAVY)
        canvas.drawString(42,h-25,'BOREK FLOW')
        canvas.setFont('Inter',7.5);canvas.setFillColor(GRAY)
        canvas.drawRightString(w-42,h-25,'PLATFORM AUDIT / 24 DECEMBER 2026')
        canvas.line(42,36,w-42,36)
        canvas.drawString(42,23,'Source-based audit - no implementation changes')
        canvas.drawRightString(w-42,23,str(doc.page))
    canvas.restoreState()

class AuditDoc(BaseDocTemplate):
    def beforeDocument(self): self.heading_no=0
    def afterFlowable(self,f):
        if isinstance(f,Paragraph) and getattr(f,'outline_title',None):
            self.heading_no+=1;key='section-%s'%self.heading_no
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(f.outline_title,key,level=0,closed=False)
            if getattr(f,'toc_entry',False):self.notify('TOCEntry',(0,f.outline_title,self.page,key))

doc=AuditDoc(str(DEST),pagesize=A4,leftMargin=42,rightMargin=42,topMargin=52,bottomMargin=48,
    title='Borek Flow - Platform Audit and Improvement Backlog',author='Borek Flow platform review',
    subject='Role, UX, architecture and workflow audit; 37 prioritized findings',pageCompression=1)
for name,sz in [('Portrait',A4),('Landscape',landscape(A4))]:
    w,h=sz
    doc.addPageTemplates(PageTemplate(id=name,frames=[Frame(42,48,w-84,h-100,leftPadding=0,
        rightPadding=0,topPadding=0,bottomPadding=0)],onPage=footer,pagesize=sz))

story=[]
story += [Spacer(1,65),para('BOREK FLOW','H3Audit'),Spacer(1,16),
    para('Platform audit<br/>&amp; improvement backlog','CoverTitle'),
    para('Roles, responsibilities, user experience,<br/>workflows and technical readiness','CoverSub'),
    Spacer(1,30),para('24 December 2026','H3Audit'),
    para('Complete source-based report and 37 actionable backlog items. Includes responsibility and feature matrices, recent-change assessment, quick wins and a phased roadmap.'),
    Spacer(1,20),para('<b>1 Critical &nbsp; / &nbsp; 20 High &nbsp; / &nbsp; 16 Medium</b>','H3Audit'),
    Spacer(1,20),para('Review basis: local working tree, including pre-existing feature changes. No production data access, paid AI calls or application implementation changes. Rendered application UI and full regression testing remain outside this audit.','SmallAudit'),
    PageBreak()]
toc=TableOfContents()
toc.levelStyles=[ParagraphStyle(name='TOCAudit',fontName='Inter',fontSize=10,leading=15,
    leftIndent=0,firstLineIndent=0,textColor=NAVY,spaceBefore=7)]
story += [para('Contents','H2Audit'),toc,PageBreak()]

parser=mistune.create_markdown(renderer='ast',plugins=['table'])
ast=parser((SOURCE/'platform-audit.md').read_text(encoding='utf-8'))
ast=ast[next(i for i,t in enumerate(ast) if t['type']=='heading' and t['attrs']['level']==2):]

def table_of(token):
    rows=[]
    for part in token['children']:
        if part['type']=='table_head':rows.append(part['children'])
        else:rows.extend(r['children'] for r in part['children'])
    n=len(rows[0]);wide=n>=6
    width=(landscape(A4)[0] if wide else A4[0])-84
    if wide:
        widths=[width*.23]+[width*.77/(n-1)]*(n-1)
    elif n==2:widths=[width*.30,width*.70]
    elif n==3:widths=[width*.21,width*.39,width*.40]
    elif n==4:widths=[width*.16,width*.29,width*.29,width*.26]
    else:widths=[width/n]*n
    data=[[para(inline(cell.get('children',[])),'HeadCellAudit' if i==0 else 'CellAudit')
        for cell in row] for i,row in enumerate(rows)]
    table=LongTable(data,colWidths=widths,repeatRows=1,hAlign='LEFT',splitByRow=1)
    table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),NAVY),('VALIGN',(0,0),(-1,-1),'TOP'),
        ('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),
        ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),
        ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,PALE]),
        ('LINEBELOW',(0,0),(-1,0),.7,NAVY),('LINEBELOW',(0,1),(-1,-1),.35,LINE)]))
    story.extend([table,Spacer(1,12)])

current_template='Portrait'
def blocks(tokens,indent=0):
    global current_template
    for t in tokens:
        typ=t['type']
        if typ=='heading':
            level=t['attrs']['level']; text=plain(t['children'])
            if level==1:continue
            if level==2:
                target='Landscape' if text.startswith(('5. Responsibility','6. Feature')) else 'Portrait'
                if target!=current_template:
                    story.extend([NextPageTemplate(target),PageBreak()]);current_template=target
                elif story and not isinstance(story[-1],PageBreak):story.append(PageBreak())
                p=para(inline(t['children']),'H2Audit');p.outline_title=clean(text);p.toc_entry=True;story.append(p)
            else:story.append(para(inline(t['children']),'H3Audit'))
        elif typ in ('paragraph','block_text'):story.append(para(inline(t['children'])))
        elif typ=='table':table_of(t)
        elif typ=='list':
            ordered=t.get('attrs',{}).get('ordered',False)
            for i,item in enumerate(t['children'],1):
                ch=item.get('children',[])
                for j,b in enumerate(ch):
                    if b['type'] in ('paragraph','block_text'):
                        prefix=(str(i)+'. ' if ordered else '- ') if j==0 else ''
                        st=ParagraphStyle(name='ListAudit',parent=styles['BodyAudit'],leftIndent=12+indent,
                            firstLineIndent=-10 if j==0 else 0)
                        story.append(Paragraph(prefix+inline(b['children']),st))
                    else:blocks([b],indent+12)
        elif typ=='block_code':story.append(para(html.escape(clean(t.get('raw',''))).replace('\n','<br/>'),'SmallAudit'))
        elif typ=='block_quote':blocks(t['children'],indent+12)

blocks(ast)
story.append(PageBreak())
p=para('Detailed improvement backlog','H2Audit');p.outline_title='Detailed improvement backlog';p.toc_entry=True
story.extend([p,para('37 findings, with one finding per page. Each includes affected roles, behavior, problem, business value, frontend/backend work, dependencies, complexity, acceptance criteria and source references.'),
    para('<b>Complexity:</b> S = localized; M = coordinated components/services; L = cross-cutting policy/data work. Estimates are relative, not delivery commitments.'),
    para('<b>Evidence:</b> source-confirmed behavior is distinguished from recommendations and unverified runtime outcomes. No existing integration suite is reported as passing.'),Spacer(1,14)])
rows=json.loads((SOURCE/'improvement-backlog.json').read_text(encoding='utf-8'))
summary=[[para('Priority','HeadCellAudit'),para('Count','HeadCellAudit'),para('Meaning','HeadCellAudit')]]
for pri,meaning in [('Critical','Credible confidentiality or data-integrity exposure.'),('High','Core work blocked or essential information misleading.'),('Medium','Material daily friction, consistency or reliability.')]:
    summary.append([para(pri,'CellAudit'),para(str(sum(r['priority']==pri for r in rows)),'CellAudit'),para(meaning,'CellAudit')])
tab=LongTable(summary,colWidths=[90,55,A4[0]-229],repeatRows=1)
tab.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),NAVY),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8),('ROWBACKGROUNDS',(0,1),(-1,-1),[PALE,colors.white])]))
story.append(tab)
labels=[('current_behavior','Current behavior'),('problem','Identified problem'),('recommended_improvement','Recommended improvement'),
    ('user_business_value','User and business value'),('frontend_requirements','Frontend requirements'),('backend_requirements','Backend requirements'),
    ('dependencies','Dependencies'),('complexity','Implementation complexity'),('acceptance_criteria','Acceptance criteria'),('code_references','Code references')]
for r in rows:
    story.append(PageBreak())
    p=para(html.escape(r['id']+' / '+clean(r['module'])),'FindingTitle');p.outline_title=r['id']+' - '+clean(r['module']);story.append(p)
    story.append(para('<b>'+html.escape(r['priority']+' priority | '+r['category'])+'</b>','H3Audit'))
    story.append(para('<b>Affected roles:</b> '+html.escape(clean(r['roles']))))
    story.append(para(html.escape(clean(r['evidence_status'])),'SmallAudit'))
    for key,label in labels:
        story.append(para(label.upper(),'LabelAudit'))
        text=html.escape(clean(r[key]))
        if key=='code_references':text=text.replace('; ','<br/>')
        story.append(para(text,'SmallAudit' if key=='code_references' else 'BodyAudit'))

doc.multiBuild(story)
print(DEST)
