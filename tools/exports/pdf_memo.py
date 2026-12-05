"""Render the canonical report's supplied research into a two-page memo."""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether
from reportlab.lib.units import inch

INK=colors.HexColor('#233B50')
BLUE=colors.HexColor('#336B87')
PALE=colors.HexColor('#EAF0F4')

def build_memo(data, destination):
    """data: {name,ticker,date,subtitle,metrics,valuation,sections,sources,limitations}."""
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name='MemoTitle',fontName='Helvetica-Bold',fontSize=21,leading=25,textColor=INK,spaceAfter=7))
    styles.add(ParagraphStyle(name='MemoSubtitle',fontName='Helvetica',fontSize=9,leading=12,textColor=BLUE,spaceAfter=10))
    styles.add(ParagraphStyle(name='MemoHead',fontName='Helvetica-Bold',fontSize=10,leading=13,textColor=INK,spaceBefore=11,spaceAfter=4))
    styles.add(ParagraphStyle(name='MemoBody',fontName='Helvetica',fontSize=9,leading=12.5,textColor=INK,spaceAfter=5,alignment=TA_LEFT))
    styles.add(ParagraphStyle(name='MemoSmall',fontName='Helvetica',fontSize=7.5,leading=10,textColor=INK,spaceAfter=4))
    def p(text,style='MemoBody'):
        return Paragraph(escape(str(text)).replace('\n','<br/>'),styles[style])
    def section(heading,text):
        return [p(heading,'MemoHead'),p(text)]
    def table(rows,widths=None):
        rows=[[p(x,'MemoSmall') for x in row] for row in rows]
        t=Table(rows,colWidths=widths,hAlign='LEFT',repeatRows=1)
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),PALE),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5),('LINEBELOW',(0,0),(-1,0),.5,BLUE),('LINEBELOW',(0,-1),(-1,-1),.3,colors.HexColor('#CBD5DF'))]))
        return t
    title=f"{data['name']} ({data['ticker']})"
    story=[p(title,'MemoTitle'),p(f"Equity research | {data['date']} | {data.get('subtitle','Annual financial snapshot and explicit operating scenarios')}",'MemoSubtitle')]
    if data.get('metrics'):
        story.append(table(data['metrics'],[2.15*inch,1.18*inch,1.18*inch,1.18*inch] if len(data['metrics'][0])==4 else None))
    sections=data['sections']
    first=data.get('page_break_after',4)
    for i,s in enumerate(sections):
        if i==first:
            story.extend([PageBreak(),p(f"{data['ticker']} | Investment judgment",'MemoTitle'),Spacer(1,10)])
        story.extend(section(s['heading'],s['text']))
        if s.get('table'): story.append(table(s['table']))
    if data.get('limitations'):
        story.extend(section('Scope and unresolved questions',data['limitations']))
    story.append(p('Sources','MemoHead'))
    for source in data.get('sources',[]):
        title=escape(str(source.get('title',source.get('id','Primary source'))))
        url=escape(str(source['url']),{'"':'&quot;'})
        story.append(Paragraph(f'<link href="{url}" color="#336B87">{title}</link>',styles['MemoSmall']))
    destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    def footer(canvas,doc):
        canvas.setStrokeColor(BLUE);canvas.setLineWidth(.35);canvas.line(45,41,567,41)
        canvas.setFont('Helvetica',7);canvas.setFillColor(INK)
        canvas.drawString(45,28,f"Dawa Tamang | {data['ticker']} | Financial assumptions are editable")
        canvas.drawRightString(567,28,f"{doc.page}")
    doc=SimpleDocTemplate(str(destination),pagesize=(612,792),rightMargin=45,leftMargin=45,topMargin=40,bottomMargin=52,title=f"{data['ticker']} Investment Research",author='Dawa Tamang')
    doc.build(story,onFirstPage=footer,onLaterPages=footer)

if __name__=='__main__':
    build_memo(json.loads(Path(sys.argv[1]).read_text()),sys.argv[2])
