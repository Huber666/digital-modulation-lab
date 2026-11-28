"""Make report fonts explicit and embed editable, complete Windows font faces.

Authoring dependency: fonttools. Embedded fonts stay inside the DOCX and
retain their original embedding permissions; no font is installed by this tool.
"""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import re
import uuid
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree
from fontTools.ttLib import TTFont

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
M = 'http://schemas.openxmlformats.org/officeDocument/2006/math'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
CT = 'http://schemas.openxmlformats.org/package/2006/content-types'
NS = {'w': W, 'm': M}
FONT_DIR = Path('C:/Windows/Fonts')
FACES = {
    'Times New Roman': [('Regular', 'times.ttf', -1), ('Bold', 'timesbd.ttf', -1),
                        ('Italic', 'timesi.ttf', -1), ('BoldItalic', 'timesbi.ttf', -1)],
    'SimSun': [('Regular', 'simsun.ttc', 0)],
    'SimHei': [('Regular', 'simhei.ttf', -1)],
    'Cambria Math': [('Regular', 'cambria.ttc', 1)],
}


def xml_bytes(root):
    return etree.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)


def fonts_for(rpr, latin='Times New Roman', east='SimSun'):
    rf = rpr.find(f'{{{W}}}rFonts')
    if rf is None:
        rf = etree.Element(f'{{{W}}}rFonts')
        rpr.insert(0, rf)
    rf.attrib.clear()
    for slot, name in [('ascii', latin), ('hAnsi', latin), ('cs', latin), ('eastAsia', east)]:
        rf.set(f'{{{W}}}{slot}', name)


def repair_report_fonts(path):
    path = Path(path)
    with ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    styles = etree.fromstring(files['word/styles.xml'])
    for rpr in styles.xpath('.//w:rPr', namespaces=NS):
        owner = rpr.getparent()
        style_id = owner.get(f'{{{W}}}styleId', '')
        fonts_for(rpr, east='SimHei' if style_id.startswith('Heading') or style_id == 'Title' else 'SimSun')
    files['word/styles.xml'] = xml_bytes(styles)

    for name in list(files):
        if not re.fullmatch(r'word/(document|header\d*|footer\d*)\.xml', name):
            continue
        root = etree.fromstring(files[name])
        for para in root.xpath('.//w:p', namespaces=NS):
            if ''.join(para.xpath('./w:r/w:t/text()', namespaces=NS)).strip() == '七  AI辅助记录':
                ppr = para.find(f'{{{W}}}pPr')
                if ppr is None:
                    ppr = etree.Element(f'{{{W}}}pPr'); para.insert(0, ppr)
                if ppr.find(f'{{{W}}}pageBreakBefore') is None:
                    etree.SubElement(ppr, f'{{{W}}}pageBreakBefore')
            style = para.find('w:pPr/w:pStyle', NS)
            sid = style.get(f'{{{W}}}val', '') if style is not None else ''
            east = 'SimHei' if sid.startswith('Heading') or sid == 'Title' else 'SimSun'
            for run in list(para.xpath('.//w:r', namespaces=NS)):
                # Ordinary text is split by script so Word cannot select a CJK
                # font for mathematical superscripts or Latin symbol characters.
                children = [x for x in run if x.tag != f'{{{W}}}rPr']
                if len(children) == 1 and children[0].tag == f'{{{W}}}t':
                    groups = []
                    for char in children[0].text or '':
                        cp = ord(char)
                        font = east if (0x2E80 <= cp <= 0x9FFF or 0xF900 <= cp <= 0xFFFF) else (
                            'Cambria Math' if (0x370 <= cp <= 0x3FF or 0x1D00 <= cp <= 0x22FF) else 'Times New Roman')
                        if groups and groups[-1][0] == font:
                            groups[-1][1] += char
                        else:
                            groups.append([font, char])
                    parent = run.getparent()
                    for font, text in groups:
                        new = deepcopy(run)
                        new.find(f'{{{W}}}t').text = text
                        new.find(f'{{{W}}}t').set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                        rpr = new.find(f'{{{W}}}rPr')
                        if rpr is None:
                            rpr = etree.Element(f'{{{W}}}rPr'); new.insert(0, rpr)
                        fonts_for(rpr, font, font)
                        parent.insert(parent.index(run), new)
                    if groups:
                        parent.remove(run)
                else:
                    rpr = run.find(f'{{{W}}}rPr')
                    if rpr is None:
                        rpr = etree.Element(f'{{{W}}}rPr'); run.insert(0, rpr)
                    fonts_for(rpr, east=east)
        for mr in root.xpath('.//m:r', namespaces=NS):
            rpr = mr.find(f'{{{W}}}rPr')
            if rpr is None:
                rpr = etree.Element(f'{{{W}}}rPr')
                index = 1 if len(mr) and mr[0].tag == f'{{{M}}}rPr' else 0
                mr.insert(index, rpr)
            fonts_for(rpr, 'Cambria Math', 'Cambria Math')
        files[name] = xml_bytes(root)

    # Legacy effect styles and numbering definitions can carry additional
    # theme references even when the visible paragraph styles are explicit.
    for name in list(files):
        if name.startswith('word/') and name.endswith('.xml'):
            root = etree.fromstring(files[name])
            for rf in root.xpath('.//w:rFonts', namespaces=NS):
                if any('Theme' in k for k in rf.attrib) or not set(rf.attrib.values()) <= set(FACES):
                    fonts_for(rf.getparent())
            files[name] = xml_bytes(root)

    # Remove theme-level references to fonts absent from the document package.
    theme = etree.fromstring(files['word/theme/theme1.xml'])
    for element in theme.iter():
        if 'typeface' in element.attrib:
            element.set('typeface', 'SimSun' if etree.QName(element).localname in ('ea', 'font') else 'Times New Roman')
    files['word/theme/theme1.xml'] = xml_bytes(theme)
    settings = etree.fromstring(files['word/settings.xml'])
    for tag in ('embedTrueTypeFonts', 'embedSystemFonts', 'saveSubsetFonts'):
        for old in settings.findall(f'{{{W}}}{tag}'):
            settings.remove(old)
        el = etree.SubElement(settings, f'{{{W}}}{tag}')
        el.set(f'{{{W}}}val', 'false' if tag == 'saveSubsetFonts' else 'true')
    files['word/settings.xml'] = xml_bytes(settings)
    table = etree.Element(f'{{{W}}}fonts', nsmap={'w': W, 'r': R})
    rels = etree.Element(f'{{{PKG}}}Relationships', nsmap={None: PKG})
    for family, faces in FACES.items():
        fe = etree.SubElement(table, f'{{{W}}}font', {f'{{{W}}}name': family})
        for variant, filename, number in faces:
            font = TTFont(FONT_DIR / filename, fontNumber=number)
            assert font['OS/2'].fsType & 0x0008, f'{family}: editable embedding not permitted'
            buf = BytesIO(); font.save(buf); font.close()
            data = bytearray(buf.getvalue())
            key = uuid.uuid5(uuid.NAMESPACE_URL, f'communication-report/{family}/{variant}')
            mask = key.bytes[::-1]
            for i in range(32):
                data[i] ^= mask[i % 16]
            basename = f'font{len(rels)+1}.odttf'
            rid = f'rId{len(rels)+1}'
            files['word/fonts/' + basename] = bytes(data)
            etree.SubElement(fe, f'{{{W}}}embed{variant}', {
                f'{{{R}}}id': rid, f'{{{W}}}fontKey': '{' + str(key).upper() + '}', f'{{{W}}}subsetted': 'false'})
            etree.SubElement(rels, f'{{{PKG}}}Relationship', {
                'Id': rid, 'Type': R + '/font', 'Target': 'fonts/' + basename})
    files['word/fontTable.xml'] = xml_bytes(table)
    files['word/_rels/fontTable.xml.rels'] = xml_bytes(rels)
    content = etree.fromstring(files['[Content_Types].xml'])
    if not any(x.get('Extension') == 'odttf' for x in content):
        etree.SubElement(content, f'{{{CT}}}Default', {'Extension': 'odttf', 'ContentType': 'application/vnd.openxmlformats-officedocument.obfuscatedFont'})
    files['[Content_Types].xml'] = xml_bytes(content)
    with ZipFile(path, 'w', ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)


if __name__ == '__main__':
    import sys
    repair_report_fonts(sys.argv[1])
