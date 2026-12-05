"""Attach native hyperlink relationships to exported source URL cells."""
import sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as ET
import openpyxl
S='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
P='{http://schemas.openxmlformats.org/package/2006/relationships}'
def add_links(path):
    path=Path(path);book=openpyxl.load_workbook(path,data_only=True)
    idx=book.sheetnames.index('Sources')+1
    values=[(c.coordinate,c.value) for row in book['Sources'] for c in row if isinstance(c.value,str) and c.value.startswith(('https://','http://'))]
    with ZipFile(path) as z:parts={n:z.read(n) for n in z.namelist()}
    target=f'xl/worksheets/sheet{idx}.xml';root=ET.fromstring(parts[target]);old=root.find(S+'hyperlinks')
    if old is not None:root.remove(old)
    links=ET.Element(S+'hyperlinks');rels=ET.Element(P+'Relationships',nsmap={None:P[1:-1]})
    for i,(coord,url) in enumerate(values,1):
        rid=f'sourceLink{i}';ET.SubElement(links,S+'hyperlink',ref=coord,attrib={R+'id':rid})
        ET.SubElement(rels,P+'Relationship',Id=rid,Type=R[1:-1]+'/hyperlink',Target=url,TargetMode='External')
    # OOXML hyperlinks precede page/print settings and drawings.
    before={S+x for x in ['printOptions','pageMargins','pageSetup','headerFooter','rowBreaks','colBreaks','customProperties','cellWatches','ignoredErrors','smartTags','drawing','legacyDrawing','legacyDrawingHF','picture','oleObjects','controls','webPublishItems','tableParts','extLst']}
    insertion=next((i for i,c in enumerate(root) if c.tag in before),len(root));root.insert(insertion,links)
    parts[target]=ET.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)
    parts[f'xl/worksheets/_rels/sheet{idx}.xml.rels']=ET.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
    with ZipFile(path,'w',ZIP_DEFLATED) as z:
        for n,v in parts.items():z.writestr(n,v)
    saved=openpyxl.load_workbook(path,data_only=True)
    assert all(saved['Sources'][coord].hyperlink.target==url for coord,url in values)
    print(f'Native source hyperlinks verified: {len(values)}')
if __name__=='__main__':add_links(sys.argv[1])
