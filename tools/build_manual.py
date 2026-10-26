"""使用项目标准库生成离线中文 HTML 手册，正文与 Markdown 同源。"""

from html import escape
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def build():
    source = (ROOT / "docs/使用手册.md").read_text(encoding="utf-8")
    lines = source.splitlines()
    body, toc = [], []
    list_open = False
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not re.match(r"\d+\. ", line) and list_open:
            body.append("</ol>")
            list_open = False
        if line.startswith("| "):
            rows = []
            while index < len(lines) and lines[index].strip().startswith("| "):
                rows.append(
                    [v.strip() for v in lines[index].strip().strip("|").split("|")]
                )
                index += 1
            body.append('<div class="table-scroll"><table><thead><tr>')
            body.extend("<th>" + escape(v) + "</th>" for v in rows[0])
            body.append("</tr></thead><tbody>")
            for row in rows[2:]:
                body.append(
                    "<tr>"
                    + "".join("<td>" + escape(v) + "</td>" for v in row)
                    + "</tr>"
                )
            body.append("</tbody></table></div>")
            continue
        if line.startswith("#"):
            heading = re.match(r"(#+) (.*)", line)
            level, title = len(heading[1]), heading[2]
            anchor = "section-" + str(index)
            body.append(f'<h{level} id="{anchor}">{escape(title)}</h{level}>')
            if level == 2:
                toc.append(f'<a href="#{anchor}">{escape(title)}</a>')
        elif line.startswith("!["):
            match = re.match(r"!\[(.*?)\]\((.*?)\)", line)
            body.append(
                f'<figure><img src="{escape(match[2])}" alt="{escape(match[1])}" loading="lazy"><figcaption>{escape(match[1])}</figcaption></figure>'
            )
        elif re.match(r"\d+\. ", line):
            if not list_open:
                body.append("<ol>")
                list_open = True
            body.append("<li>" + escape(re.sub(r"^\d+\. ", "", line)) + "</li>")
        elif line:
            body.append("<p>" + escape(line) + "</p>")
        index += 1
    if list_open:
        body.append("</ol>")
    style = """
    :root{color-scheme:light;font-family:'Microsoft YaHei','Segoe UI',sans-serif;color:#20354a;background:#edf2f7;line-height:1.85;scroll-behavior:smooth}
    *{box-sizing:border-box}body{margin:0}a{color:#086d7a;text-decoration:none}a:hover{text-decoration:underline}
    nav{position:fixed;left:0;top:0;bottom:0;width:270px;padding:30px 24px;background:#142c44;color:white;overflow:auto}
    nav strong{display:block;font-size:21px;line-height:1.5;margin-bottom:8px}nav p{font-size:13px;color:#c8d8e5;line-height:1.7}nav a{display:block;color:#deedf5;padding:7px 0;font-size:14px}nav a:hover{color:#7be3dd}
    main{max-width:1200px;margin:26px 30px 40px 300px;background:white;padding:40px 48px 60px;border-radius:12px;box-shadow:0 2px 20px #142c4409}
    h1{font-size:30px;line-height:1.5;color:#142c44;margin:0 0 22px}h2{font-size:23px;color:#152f48;margin:46px 0 15px;scroll-margin-top:24px}h3{font-size:18px;color:#1c4859;margin:26px 0 10px}p{margin:12px 0;font-size:15px}li{padding:3px 0;font-size:15px}
    table{border-collapse:collapse;width:100%;font-size:14px;line-height:1.7;margin:12px 0 20px}th,td{border:1px solid #d9e2e9;text-align:left;padding:10px 12px;vertical-align:top}th{background:#eaf2f6;color:#193d51;font-weight:700}tbody tr:nth-child(even){background:#f8fafc}.table-scroll{overflow:auto}
    figure{margin:25px 0}img{display:block;width:100%;height:auto;border:1px solid #d9e2e9;border-radius:5px;cursor:zoom-in}figcaption{text-align:center;color:#60758b;font-size:13px;margin-top:6px}
    .top{position:fixed;right:22px;bottom:20px;background:#087f8c;color:white;padding:8px 15px;border-radius:6px;border:none;cursor:pointer}.tip{color:#536e82;font-size:13px}
    @media(min-width:1550px){main{margin-left:320px;margin-right:auto}}
    @media(max-width:900px){nav{position:relative;width:auto;padding:20px 24px}nav a{display:inline-block;margin-right:18px}main{margin:15px;padding:25px 22px}h1{font-size:25px}}
    @media print{nav,.top,.tip{display:none}main{margin:0;padding:0;max-width:none;box-shadow:none}body,:root{background:white}h2,h3{break-after:avoid}tr,figure{break-inside:avoid}img{max-height:15cm;object-fit:contain}p,table{font-size:10pt}h1{font-size:20pt}}
    """
    html = (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>数字调制实验室说明与使用手册</title><style>'
        + style
        + "</style></head><body><nav><strong>数字调制实验室<br>说明与使用手册</strong><p>快速上手 · 曲线操作 · 参数定义<br>Ctrl+F 查找内容，点击图片查看原图</p>"
        + "".join(toc)
        + '</nav><main><p class="tip">离线使用 · 无需网络连接 · 支持浏览器查找和打印</p>'
        + "\n".join(body)
        + '</main><button class="top" onclick="window.scrollTo({top:0,behavior:\'smooth\'})">回到顶部</button><script>document.querySelectorAll("figure img").forEach(img=>{img.addEventListener("click",()=>window.open(img.src,"_blank","noopener"));});</script></body></html>'
    )
    (ROOT / "docs/使用手册.html").write_text(html, encoding="utf-8")
    print("MANUAL_BUILT", len(toc), "sections")


if __name__ == "__main__":
    build()
