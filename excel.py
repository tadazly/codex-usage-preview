"""无外部依赖的 Excel 导出，文本固定为 inlineStr，永不求值。"""
from io import BytesIO
import i18n
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml."
STYLE = f"""<styleSheet xmlns="{NS}">
<numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0.000000"/>
<numFmt numFmtId="165" formatCode="0.00%"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Microsoft YaHei"/></font>
<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Microsoft YaHei"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF00664B"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border/></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="5"><xf xfId="0"/><xf xfId="0" fontId="1" fillId="2" applyFill="1" applyFont="1"/>
<xf xfId="0" numFmtId="3" applyNumberFormat="1"/><xf xfId="0" numFmtId="164" applyNumberFormat="1"/>
<xf xfId="0" numFmtId="165" applyNumberFormat="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>"""


def sheet(rows, widths, styles, filtered=False):
    parts = [f'<worksheet xmlns="{NS}"><sheetViews><sheetView workbookViewId="0" showGridLines="0">'
             '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
             '</sheetView></sheetViews><sheetFormatPr defaultRowHeight="21"/><cols>']
    for i, w in enumerate(widths, 1):
        parts.append(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>')
    parts.append('</cols><sheetData>')
    for i, row in enumerate(rows, 1):
        parts.append(f'<row r="{i}">')
        for j, value in enumerate(row):
            ref = chr(65+j)+str(i)
            style = 1 if i == 1 else styles[j]
            if isinstance(value, (float,int)):
                parts.append(f'<c r="{ref}" s="{style}"><v>{value}</v></c>')
            else:
                parts.append(f'<c r="{ref}" s="{style}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        parts.append('</row>')
    parts.append('</sheetData>')
    if filtered:
        parts.append(f'<autoFilter ref="A1:{chr(64+len(widths))}{len(rows)}"/>')
    return ''.join(parts)+'</worksheet>'


def relationships(items):
    return f'<Relationships xmlns="{PACKAGE}">' + ''.join(
        f'<Relationship Id="rId{i}" Type="{REL}/{kind}" Target="{path}"/>'
        for i,(kind,path) in enumerate(items,1)) + '</Relationships>'


def metrics(row, fx):
    values = [row.get(k, 0) for k in ("count","read","write","normal","out","tokens")]
    fee = row.get("fee", 0)/1e7
    return values + [values[1]/max(1, values[5]-values[4]), fee, round(fee*fx,8), row.get("unpriced",0)]


def workbook(data, lang="zh"):
    def tr(text):
        return i18n.translate(text,lang)
    data = i18n.localized_report(data,lang)
    headers = ["请求","缓存读取","缓存写入","普通输入","输出","总 Token","缓存命中率","参考美元","参考人民币","未计价请求"]
    fx = data["fx"]
    values = metrics(data["total"], fx)
    summary = [["Codex 用量", "本地估算"], ["筛选",data["names"][data["key"]]],
               ["本机时间区间", data["start"]+" 至 "+data["end"]+"（含首尾秒）"],["生成时间",data["at"]],
               ["美元兑人民币",fx],["缓存写入时长",data["ttl"]]]
    summary += [[k, f"{v:.2%}" if k=="缓存命中率" else v] for k,v in zip(headers,values)]
    summary += [["说明","按已知模型的 OpenAI Standard 参考价折算，第三方及订阅实际扣费可能不同。"],
                ["索引警告",f'读取失败 {data["errors"]} 个文件，索引跳过 {data["skipped"]} 条异常记录。']]
    detail = [["日期","账号或服务商","会话类型","会话标题","会话 ID","模型"]+headers+["父会话标题","父会话 ID","推理等级","速度档位","服务商","归属依据"]]
    for r in data["rows"]:
        parent = data["threads"][r["thread"]]["parent"]
        parent_name = data["threads"][parent]["title"] if parent else ""
        detail.append([r[k] for k in ("day","key","role","title","thread","model")]+metrics(r,fx)
                      +[parent_name, parent or "",r["effort"] or tr("未知"),r["tier"] or tr("未知"),r["provider"],r["origin"]])
    if lang == "en":
        for row in summary:
            row[0] = tr(row[0])
        summary[0][1] = tr("本地估算")
        summary[2][1] = data["start"]+" to "+data["end"]+" (inclusive)"
        summary[-2][1] = tr(summary[-2][1])
        summary[-1][1] = f'Unreadable files: {data["errors"]}. Invalid records skipped: {data["skipped"]}.'
        detail[0] = [tr(label) for label in detail[0]]
    overview, details = tr("概览"), tr("用量明细")
    result = BytesIO()
    with ZipFile(result,"w",ZIP_DEFLATED) as z:
        files = {"workbook.xml":"sheet.main","styles.xml":"styles",
                 "worksheets/sheet1.xml":"worksheet","worksheets/sheet2.xml":"worksheet"}
        z.writestr("[Content_Types].xml",'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'+''.join(
            f'<Override PartName="/xl/{f}" ContentType="{MIME}{kind}+xml"/>' for f,kind in files.items())+'</Types>')
        z.writestr("_rels/.rels", relationships([("officeDocument","xl/workbook.xml")]))
        z.writestr("xl/workbook.xml",f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>'
            f'<sheet name="{overview}" sheetId="1" r:id="rId1"/><sheet name="{details}" sheetId="2" r:id="rId2"/>'
            '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",relationships([("worksheet","worksheets/sheet1.xml"),
            ("worksheet","worksheets/sheet2.xml"),("styles","styles.xml")]))
        z.writestr("xl/styles.xml",STYLE)
        z.writestr("xl/worksheets/sheet1.xml",sheet(summary,[24,88],[0,0]))
        z.writestr("xl/worksheets/sheet2.xml",sheet(detail,[16,28,16,48,44,24]+[18]*10+[48,44,16,16,24,16],
                                                   [0]*6+[2]*6+[4,3,3,2]+[0]*6,True))
    return result.getvalue()
