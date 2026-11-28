"""以经过复核的实验数据生成中文课程报告，公式采用可编辑 OMML。"""
from pathlib import Path
from copy import deepcopy
import json, re
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from report_fonts import repair_report_fonts

ROOT=Path(__file__).resolve().parents[1]
ASSETS=ROOT/'docs/report-assets'
D=json.loads((ASSETS/'data.json').read_text(encoding='utf8'))
doc=Document()
sec=doc.sections[0]
sec.page_width=Inches(8.2677);sec.page_height=Inches(11.6929)
sec.top_margin=Inches(.72);sec.bottom_margin=Inches(.7)
sec.left_margin=Inches(.82);sec.right_margin=Inches(.82)
sec.header_distance=Inches(.3);sec.footer_distance=Inches(.3)
for name in ('Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3','Caption'):
    st=doc.styles[name];st.font.color.rgb=RGBColor(0,0,0)
    st.font.name='Times New Roman';st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
normal=doc.styles['Normal'];normal.font.size=Pt(11)
normal.paragraph_format.line_spacing=1.2
normal.paragraph_format.space_after=Pt(5)
normal.paragraph_format.widow_control=True
for name,size in [('Title',18),('Heading 1',14),('Heading 2',12),('Heading 3',11)]:
    st=doc.styles[name];st.font.size=Pt(size);st.font.bold=True
    st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'黑体')
    st.paragraph_format.space_before=Pt(10);st.paragraph_format.space_after=Pt(6)
    st.paragraph_format.keep_with_next=True
doc.styles['Subtitle'].font.italic=False
for border in doc.styles.element.xpath('.//w:pBdr'):
    border.getparent().remove(border)
doc.styles['Caption'].font.size=Pt(9)
doc.styles['Caption'].paragraph_format.space_after=Pt(7)
doc.styles['Caption'].paragraph_format.line_spacing=1.15
footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
for text,field in [('PAGE',True)]:
    r=footer.add_run()
    if field:
        f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),text);r._r.addnext(f)
    else:r.text=text
    r.font.size=Pt(9)
doc.core_properties.title='数字调制通信系统仿真实验报告'
doc.core_properties.subject='通信原理课程大作业'
doc.core_properties.author='贺博'
doc.core_properties.keywords='ASK PSK QAM 误码率 载波同步 定时同步'
doc.core_properties.comments=''
equations=Document(ASSETS/'equations.docx').element.xpath('.//m:oMath')
fig_no=0;table_no=0

def p(text,style=None):
    para=doc.add_paragraph(text,style)
    if style is None:para.paragraph_format.first_line_indent=Pt(22)
    return para
def head(text):return doc.add_heading(re.sub(r'^\d+\.\d+\s+', '', text),level=3)
def page(title):
    number=int(title.split()[0])
    label=title.split('  ',1)[1]
    groups={1:'二  系统原理',5:'三  程序实现',6:'四  实验过程与结果',14:'五  检查与问题处理',16:'六  实验总结',17:'七  AI辅助记录'}
    if number in groups:doc.add_heading(groups[number],level=1)
    if number not in (5,16,17):
        doc.add_heading(label,level=2)
def eq(n):
    para=doc.add_paragraph();para.alignment=WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.space_before=Pt(3);para.paragraph_format.space_after=Pt(8)
    para._p.append(deepcopy(equations[n-1]))
    para.paragraph_format.keep_with_next=True
def figure(name,caption,width=6.5):
    global fig_no
    fig_no+=1
    para=doc.add_paragraph();para.alignment=WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.space_after=Pt(2);para.paragraph_format.keep_with_next=True
    inline=para.add_run().add_picture(str(ASSETS/(name+'.png')),width=Inches(width))
    inline._inline.docPr.set('descr',caption)
    cap=doc.add_paragraph(f'图{fig_no}  {caption}','Caption');cap.alignment=WD_ALIGN_PARAGRAPH.CENTER
def table(headers,rows,widths,caption):
    global table_no
    table_no+=1
    cap=doc.add_paragraph(f'表{table_no}  {caption}','Caption');cap.paragraph_format.keep_with_next=True
    tab=doc.add_table(rows=1,cols=len(headers));tab.alignment=WD_TABLE_ALIGNMENT.CENTER;tab.autofit=False
    for col,w in zip(tab.columns,widths):col.width=Inches(w)
    for rowvals in [headers,*rows]:
        cells=tab.rows[0].cells if rowvals is headers else tab.add_row().cells
        ri=len(tab.rows)-1
        for i,(cell,val) in enumerate(zip(cells,rowvals)):
            cell.width=Inches(widths[i]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            pp=cell.paragraphs[0];pp.paragraph_format.space_after=Pt(2);pp.paragraph_format.space_before=Pt(2);pp.paragraph_format.line_spacing=1.05
            pp.alignment=WD_ALIGN_PARAGRAPH.LEFT if i==0 else WD_ALIGN_PARAGRAPH.CENTER
            rr=pp.add_run(str(val));rr.font.size=Pt(9.5);rr.font.bold=rowvals is headers
            tcpr=cell._tc.get_or_add_tcPr()
            sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'E5EDF3' if rowvals is headers else 'FFFFFF');tcpr.append(sh)
            mar=OxmlElement('w:tcMar')
            for s in ['top','left','bottom','right']:
                e=OxmlElement('w:'+s);e.set(qn('w:w'),'65');e.set(qn('w:type'),'dxa');mar.append(e)
            tcpr.append(mar)
        trpr=tab.rows[ri]._tr.get_or_add_trPr();trpr.append(OxmlElement('w:cantSplit'))
    tab.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
    for row in tab.rows[:-1]:
        for cell in row.cells:
            for para in cell.paragraphs:para.paragraph_format.keep_with_next=True
    borders=OxmlElement('w:tblBorders')
    for name in ['top','left','bottom','right','insideH','insideV']:
        x=OxmlElement('w:'+name);x.set(qn('w:val'),'single');x.set(qn('w:sz'),'4');x.set(qn('w:color'),'D9D9D9');borders.append(x)
    tab._tbl.tblPr.append(borders)
    spacer=doc.add_paragraph();spacer.paragraph_format.space_after=Pt(0);spacer.paragraph_format.line_spacing=Pt(8);spacer.add_run().font.size=Pt(1)
def fm(x):return f'{x:.6f}' if x else '0'
def sci(x):return f'{x:.3e}'
def metric_rows(entries,labels):
    return [[lab,r['metrics']['errors'],r['metrics']['bits'],fm(r['metrics']['ber']),f"{r['metrics']['evm_percent']:.2f}"] for lab,r in zip(labels,entries)]

# 报告直接进入实验内容，不设置独立封面、摘要或关键词。
title=doc.add_paragraph('数字调制通信系统仿真实验报告','Title')
title.alignment=WD_ALIGN_PARAGRAPH.CENTER
title.paragraph_format.space_after=Pt(8)
meta=doc.add_paragraph('光电2401  贺博    2026年11月')
meta.alignment=WD_ALIGN_PARAGRAPH.CENTER
meta.paragraph_format.space_after=Pt(12)
doc.add_heading('一  实验目的',level=1)
p('搭建支持 ASK、PSK 和 QAM 的数字调制仿真平台，观察时域波形、功率谱、星座图和眼图，比较调制阶数、噪声、信道带宽对传输性能的影响。通过成型、采样、同步和多径均衡实验，分析误码率、频谱效率与接收质量之间的关系。')

# 2
page('1  系统设计与评价指标')
p('通信链路由伪随机负载、CRC-32、比特填充、星座映射、成型滤波、信道与加性噪声、接收处理和判决组成。发送帧依次包含前保护段、训练序列、有效负载与校验字段、后保护段。接收端对齐滤波延迟，再按配置完成同步、抽样和均衡。')
table(['功能','实现范围'],[
['调制与映射','ASK 2/4/8 阶，PSK 2/4/8/16 阶，QAM 4/16/64 阶'],
['载频与符号率','100 Hz～10 kHz，10～1000 Baud'],
['噪声与成型','SNR 或 Eb/N0 取 0～30 dB，Rect / RC / RRC'],
['过采样与滤波跨度','每符号 8/16/32 点，跨度 8/12/16 个符号'],
['数据帧','负载 256～131072 bit，训练 64～1024 符号'],
['信道与接收','AWGN、带限 AWGN、固定两径，训练辅助同步与均衡']
],[1.35,5.25],'平台参数与功能范围')
p('设符号序列为 aₘ，每符号采样点数为 L，发送脉冲为 h[n]。离散成型脉冲按单位能量归一化，均匀输入下的星座平均符号能量取 Es=1。')
eq(1);eq(2)
p('复基带采样率由符号率决定。实带通波形在独立提高采样率后合成，避免高载频与低符号率组合下出现显示混叠。矩形脉冲用首零点带宽描述主瓣，RC/RRC 用理论带宽描述频谱支持区。载频等于半带宽时，名义正负频带边缘相接。')
eq(3)
p('BER 只统计有效负载比特。EVM 对承载有效负载的接收符号计算，最后一个混合承载负载和 CRC 或填充的符号整体计入。CRC 用于帧差错检测，误码统计直接比较发送与接收负载。')

# 3
page('2  调制映射与星座几何')
head('2.1  ASK 与 PSK')
p('ASK 采用严格递增的非负幅度。二阶默认幅度为 0 和 1，归一化后得到 OOK 星座 {0,√2}。自定义幅度按均匀输入平均能量归一化，因此整体等比例缩放不会改变归一化星座。增大阶数或使相邻幅度间隔缩小，会降低幅度判决裕量。')
eq(4)
p('PSK 将符号放在单位圆上，调制信息由相位表示。相邻星座点的角间距为 2π/M，最小距离为 2sin(π/M)。阶数增大时角间距减小，接收机对相位误差更敏感。界面支持映射旋转 θ₀，以及 Gray 和自然二进制标签。')
head('2.2  QAM 与比特标签')
p('方形 QAM 以两路正交幅度联合表示符号。下式中的 p、q 从 0 取到 √M−1。I/Q 两轴分别设置 Gray 或自然标签，再按比特组索引星座点。Gray 映射使最近邻符号通常只相差一个比特，从而减小最近邻判错造成的比特损失。')
eq(5)
figure('constellations','4-ASK、8-PSK 与 16-QAM 接收星座  Eb/N0=12 dB',6.5)
p('图中空心圆表示理想星座，散点表示判决前接收符号。ASK 的有效判决维度沿幅度轴，PSK 沿角度分布，QAM 同时使用 I/Q 平面。单位 Es 下，4-ASK、8-PSK 和 16-QAM 的最小距离分别为 0.5345、0.7654 和 0.6325。跨阶数的比特误码比较还需计入每符号比特数及标签距离。')


# 4
page('3  脉冲成型与噪声定义')
head('3.1  三种成型方式')
p('矩形脉冲发送端采用长度为 L 的单位能量矩形，接收端匹配积分。RC 采用单端升余弦发送滤波，接收端直接抽样并校准脉冲中心幅值。RRC 在收发两端分别使用单位能量根升余弦，理想级联满足升余弦 Nyquist 条件。')
eq(6)
p('式中 T=1/Rs，sinc(u)=sin(πu)/(πu)。实现对零点和分母为零处使用解析极限，并截取有限跨度。有限 RRC 截断会留下残余码间串扰。RC 单端直接抽样保留 Nyquist 零点，其噪声处理与 RRC 匹配接收不同。矩形脉冲的首零点带宽为 2Rs，旁瓣延伸到该带宽之外。')
head('3.2  复白噪声与两种信噪比')
p('加性噪声在信道作用之后、接收滤波之前加入。每个复数样本的噪声功率为 N0，实部和虚部方差各为 N0/2。Eb/N0 模式以发送星座 Es=1 为能量参照，令 k=log₂M。')
eq(7)
p('采样 SNR 模式先在信道输出的有效区间测量信号平均功率 P，再按目标 SNR 设置噪声。保护段和滤波瞬态从功率测量区间中排除。单位能量脉冲和零均值独立符号条件下，过采样带来如下换算。')
eq(8)
p('单极性 ASK 含非零均值，重叠成型脉冲的相关项会改变平均功率。实际界面按测得的 P 与设定的 N0 显示两种指标。标准 16-QAM 链路中 L=16、k=4，采样 SNR=12 dB 对应 Eb/N0=18.103 dB。带限或多径改变接收信号功率时，发送能量参照的 Eb/N0 与实际采样 SNR 分别计算。')
head('3.3  测量节点')
p('功率谱分别观察发送包络和信道输出。星座图取同步及均衡后的判决输入，眼图取接收滤波后的连续波形并位于均衡之前。保持这些处理节点一致，才能解释星座收敛、眼图变化和误码率之间的关系。')

# 5
page('4  接收同步与多径均衡方法')
head('4.1  训练辅助同步')
p('接收端已知帧起点和训练符号 pₘ。对候选定时偏移 τ 进行线性插值，得到训练抽样 yₘ(τ)，以归一化相干度联合估计频偏和定时。式中的 f 以每符号周期数表示，乘以 Rs 得到 Hz。')
eq(9)
p('定时粗搜索范围为 −0.25T～1.25T，共 49 个候选点。训练乘共轭后进行 8192 点 FFT，在 ±0.18Rs 内估计频偏，再通过局部优化细化频偏与定时。估计频偏在接收滤波前补偿，随后重新滤波并估计残余偏移。最终利用训练段复增益校准幅度与相位。')
p('估计函数仅使用接收波形、训练符号和采样信息。注入的频偏、相位与定时值用于构造信道和检验估计误差。实验采用一帧内恒定的频偏与定时偏移，接收时钟漂移取零。')
head('4.2  带限与两径信道')
p('带限信道使用 129 抽头 Kaiser 窗 FIR 低通，并按已知群延迟对齐。两径信道将直达波与回波相加，回波系数由幅度 ρ、相位 ψ 和时延 τₑ 决定。分数时延通过 65 抽头窗化 sinc 滤波实现，两径抽头能量归一化。')
eq(10)
p('两径参数在一帧内固定，形成频率选择性衰落。接收均衡器使用 11 个复数 FIR 抽头，按训练样本矩阵 X 和目标训练符号向量 p 求解正则化最小二乘。λ 取 10⁻³·tr(XᴴX)/11。训练段两端各排除 5 个符号，避免邻域越过训练边界。')
p('均衡器以当前符号前后各 5 个邻域样本进行离线分组处理。同步负责对齐载波与抽样位置，均衡负责减小多径引起的符号间耦合，判决采用归一化星座上的最小欧氏距离准则。')

head('4.3  接收实现复杂度')
p('本平台统一使用相干复基带接收与最小距离判决。对 N 个符号和 M 个星座点，通用判决需要 O(NM) 次距离计算。利用星座结构，ASK 可采用幅度门限，PSK 可采用角度分区，方形 QAM 可拆分为两轴门限。')
p('BPSK 的判决结构直接，QPSK 需要正交两路接收。高阶 PSK 对载波相位精度要求更高，高阶 QAM 同时要求幅度线性度、增益校准和相位精度。ASK 对增益变化敏感，本实验的 OOK 理论值对应相干接收。同步搜索、匹配滤波和多径均衡构成三类调制共有的处理开销。')

# 6
page('5  软件实现与交互展示')
p('系统以 Python 实现。NumPy 处理复数数组与随机序列，SciPy 完成卷积、FIR、重采样、频谱估计与数值优化，Matplotlib 绘制分析图，PySide6 提供桌面界面和 Qt Quick 3D 演示。')
figure('interface','通信系统主界面与标准链路观测',6.5)
table(['模块','职责'],[
['core.py','配置校验、帧构造、调制、信道、同步、均衡和指标'],
['experiments.py','误码率扫描与七类控制变量实验'],
['plots.py 与 plot_panel.py','绘图、数据点读数、缩放、单图浏览和导出'],
['gui.py','参数控件、工作线程、预设、配置与结果管理'],
['replay.py 与 Replay.qml','同一接收输入的同步前后动态轨迹和投影视图']
],[2,4.6],'软件模块分工')
p('参数变化后延迟 450 ms 合并触发计算，工作线程执行仿真，主界面保留响应。绘图支持滚轮缩放、拖动、框选、单图查看和实际样本读数。三维视图同时显示 I/Q/时间轨迹、星座投影和两路时域曲线，播放与逐符号定位共用接收数据。')
p('结果导出保存配置、指标、逐位比较、复数波形以及 PNG/SVG 图表。专项实验保存独立配置，便于区分主链路参数和专项固定条件。计算使用固定随机种子，相同配置可重复得到同一组数值。')

# 7
page('6  标准链路与帧结构实验')
table(['参数','设定'],[
['调制与映射','16-QAM，Gray 映射，旋转角 0°'],
['载频与符号率','4000 Hz，500 Baud'],
['成型与采样','RRC，α=0.35，每符号 16 点，跨度 12T'],
['噪声与信道','AWGN，采样 SNR=12 dB'],
['负载与训练','8192 bit，256 个训练符号'],
['保护与校验','前后各 24 符号，CRC-32 开启'],
['随机种子','2026']
],[2,4.6],'标准链路实验配置')
figure('baseline','标准链路的基带发送符号、接收波形及眼图',6.5)
p('标准帧包含 2048 个负载符号、8 个 CRC 符号、256 个训练符号和两端共 48 个保护符号，总计 2360 个符号。本例负载与校验长度恰好整除每符号 4 bit，填充长度为 0。')
m=D['standard']['metrics']
p(f"信息比特率为 {m['bit_rate']:.0f} bit/s，名义带宽为 {m['bandwidth_hz']:.0f} Hz，频谱效率为 {m['spectral_efficiency']:.4f} bit/s/Hz。净帧效率为 {100*m['frame_efficiency']:.2f}%，计入帧开销后的净负载速率为 {m['bit_rate']*m['frame_efficiency']:.2f} bit/s。")
p(f"8192 bit 负载中观测到 0 个错误，CRC 检查通过，EVM 为 {m['evm_percent']:.2f}%。接收抽样聚集在理想星座附近，眼图在判决时刻张开。该结果描述这帧数据的接收情况，高信噪比下的稀有错误通过长序列 BER 扫描与理论曲线分析。")

# 8
page('7  误码率与抗噪声性能')
p('误码率专项采用理想同步、匹配滤波抽样点上的 AWGN 模型，比较标准 OOK、BPSK、Gray QPSK、16-QAM 与 64-QAM。横轴为 Eb/N0，从 0 到 18 dB，每次增加 2 dB。每点累计达到 300 个误码或达到 240000 bit 后停止，记录误码数、比特数及 95% Wilson 区间。')
eq(11)
p('ASK 和方形 QAM 通过高斯判决区间的转移概率按标签 Hamming 距离加权求和。高阶 PSK 使用最近邻 BER 近似。图中的五种基准曲线使用解析值，圆点表示观测值，倒三角表示零误码点的 Wilson 上界。')
figure('ber','理想匹配抽样 AWGN 下的理论与 Monte Carlo BER',6.4)
selected=[r for r in D['ber'] if r['ebn0_db']==10]
table(['调制','误码数／比特数','观测 BER','理论 BER'],[[r['name'],f"{r['errors']} / {r['bits']}",sci(r['ber']),sci(r['theory'])] for r in selected],[1.05,1.85,1.85,1.85],'Eb/N0=10 dB 时的统计结果')
p('BPSK 与 Gray QPSK 的理论曲线重合，OOK 达到相同误码率需要约 3.01 dB 的额外比特能量。QAM 阶数增加时，单位平均能量下星座距离缩小，误码率上升。Wilson 区间用于显示有限样本波动，误码阈值停止规则存在停止效应，区间按常规二项近似解释。')

# 9
page('8  频谱效率与功率效率比较')
p('效率实验固定均匀输入 Es=1、Rs=500 Baud、滚降系数 α=0.35 和 Gray 映射，以 RC 理论带宽 B=675 Hz 计算频谱效率。相同 Es 与 Rs 对应相同名义发送功率，调制阶数通过每符号比特数改变信息速率。功率效率另以达到 BER=10⁻³ 所需的 Eb/N0 衡量。')
eq(12)
rows=[]
for r in D['efficiency']:
    rows.append([r['name'],r['bits_per_symbol'],f"{r['minimum_distance']:.4f}",f"{r['spectral_efficiency']:.4f}",f"{r['ebn0_at_1e3']:.2f}",'近似' if r['theory_kind']=='最近邻近似' else '解析'])
table(['调制','k','最小距离','效率\nbit/s/Hz','门限\ndB','计算'],rows,[1.1,.4,1.25,1.35,1.1,1.4],'固定带宽下的调制效率与 BER 门限')
head('8.1  ASK 幅度级别')
p('2-ASK、4-ASK 和 8-ASK 的最小距离依次为 1.4142、0.5345 和 0.2390，BER 门限由 9.80 dB 增加到 14.99 dB 和 20.00 dB。单极性 ASK 的能量包含均值对应的载波分量，幅度级别越密集，噪声越容易推动样本跨过相邻判决门限。')
head('8.2  PSK 与 QAM')
p('BPSK 和 Gray QPSK 的比特误码门限相同，QPSK 在相同 Rs 下传输两倍的比特数。16-PSK 和 16-QAM 的频谱效率相同，16-QAM 的门限低约 3.82 dB，其中 16-PSK 的数值来自最近邻近似。64-QAM 相对 16-QAM 的频谱效率提高 50%，门限增加约 4.25 dB。')
p('ASK 以幅度门限判决，PSK 以相位区域判决，方形 QAM 可分解为两轴幅度判决。高阶调制提高信息密度，同时增加幅相精度与同步要求。上述功率效率比较以相同 BER 和比特能量为条件，实际吞吐率还取决于帧开销。')

# 10
page('9  固定带宽信道与码间串扰')
p('保持 QPSK、RRC、α=0.35、Eb/N0=24 dB、负载 4096 bit 和种子 2026，固定低通信道截止频率为 180 Hz，仅将符号率依次设为 125、250、500 和 1000 Baud。噪声在低通滤波之后加入，接收端对齐已知群延迟。')
figure('channel','固定 180 Hz 低通信道下的四组接收眼图',6.4)
table(['Rs／Baud','名义半带宽／Hz','误码数／4096','BER','EVM／%'],[[f"{r['config']['symbol_rate']:g}",f"{r['metrics']['bandwidth_hz']/2:.3f}",r['metrics']['errors'],fm(r['metrics']['ber']),f"{r['metrics']['evm_percent']:.2f}"] for r in D['channel']],[1.1,1.6,1.4,1.25,1.15],'符号率变化下的带宽与接收性能')
p('125 Baud 和 250 Baud 时，名义半带宽分别为 84.375 Hz 和 168.750 Hz，主体频谱位于通带内，眼图张开。提高至 500 Baud 后，名义半带宽达到 337.5 Hz，部分频谱被抑制，EVM 上升至 43.42%。该帧负载仍观测到零误码，符号偏差已经从眼图和 EVM 中显现。')
p('1000 Baud 时误码数达到 887，BER 为 0.216553。限制带宽使发送脉冲在时间上展宽，邻近符号叠加导致码间串扰。固定比特能量参照下，带限引起的信号损耗还会降低实际接收采样 SNR，两者共同影响判决。')

# 11
page('10  加性噪声与相位噪声')
head('10.1  加性噪声对眼图的影响')
figure('noise_eyes','16-QAM 的采样 SNR 从 0 dB 提高至 12 dB',6.3)
p('两组实验使用标准链路配置和相同种子，仅调整噪声幅度。采样 SNR=0 dB 时，8192 bit 中有 229 个错误，BER 为 0.027954，EVM 为 24.73%。提高至 12 dB 后，本帧误码数为 0，EVM 降至 6.21%。眼图轨迹厚度缩小，判决时刻的幅度波动减小。')
head('10.2  相位随机游走对星座的影响')
figure('phase','16-QAM 的相位增量标准差依次为 0、1、3、8°/√符号',6.3)
table(['相位步长／°/√符号','误码数／4096','BER','EVM／%'],[[f"{r['config']['phase_noise_deg']:g}",r['metrics']['errors'],fm(r['metrics']['ber']),f"{r['metrics']['evm_percent']:.2f}"] for r in D['phase']],[2,1.7,1.45,1.35],'Eb/N0=22 dB 下的相位噪声结果')
p('相位噪声按 Wiener 随机游走累积，每采样点相位增量标准差为每符号步长除以 √L。该专项关闭同步，随着累积相位偏差增大，星座点沿弧线展开并跨越判决区域。幅度较大的外层 QAM 点在同一转角下产生更大的欧氏位移。')

# 12
page('11  成型频谱与采样定理')
figure('pulse','相同 QPSK 序列的相位轨迹与成型功率谱',6.4)
p('矩形发送脉冲在符号边界直接改变复包络，RRC 通过相邻脉冲叠加形成平滑过渡，并抑制带外旁瓣。两种波形使用相同符号序列和相同归一化能量。PSK 的符号相位取离散值，成型决定连续波形的过渡方式，零包络处的瞬时相位无定义。')
figure('sampling','4000 Hz 单音在三种采样率下的采样与 sinc 重建',6.4)
table(['Fs/f₀','采样率／Hz','折叠频率／Hz','重建 RMSE'],[[f"{r['factor']:g}",f"{r['fs']:.0f}",f"{r['alias_hz']:.0f}",f"{r['rmse']:.6f}"] for r in D['sampling']],[1.15,1.65,1.8,1.9],'有限 sinc 插值的采样实验结果')
p('采样率 5200 Hz 低于两倍信号频率，4000 Hz 单音折叠为 1200 Hz。采样率提高至 8800 Hz 和 32000 Hz 后，信号频率均正确恢复，重建误差分别为 0.015037 和 0.000263。有限 sinc 求和保留了截断误差。此实验独立展示带限单音的采样定理，通信链路采用每符号 8、16 或 32 点处理成型复包络。')

# 13
page('12  载波与定时同步实验')
p('采用 16-QAM、RRC、Rs=500 Baud、Eb/N0=20 dB、256 个训练符号和 8192 bit 负载。注入频偏 12.5 Hz、初始相位 38° 和定时偏移 0.37T。同步前后使用完全相同的接收波形，比较接收处理的影响。')
figure('sync','相同接收输入下的同步前后星座',6.4)
after=D['sync'][1]['metrics']
table(['参数','注入值','估计值','估计减注入'],[
['频偏／Hz','12.500000',f"{after['frequency_est_hz']:.6f}",f"{after['frequency_est_hz']-12.5:+.6f}"],
['相位／°','38.000000',f"{after['phase_est_deg']:.6f}",f"{after['phase_est_deg']-38:+.6f}"],
['定时／T','0.370000',f"{after['timing_est_symbols']:.6f}",f"{after['timing_est_symbols']-.37:+.6f}"]
],[1.4,1.65,1.7,1.75],'训练辅助估计值与注入值')
table(['接收状态','误码数','负载／bit','BER','EVM／%'],metric_rows(D['sync'],['同步前','同步后']),[1.3,1.05,1.3,1.65,1.2],'同步前后的接收指标')
p('频偏造成随时间累积的旋转，定时偏移使抽样离开最佳判决位置。估计后先在接收滤波前补偿载波，再校准抽样时刻和复增益，星座点重新集中到判决区域。估计频偏误差为 −0.003706 Hz，定时误差为 −0.002550T。')
p('补充使用种子 11、337 和 20261120，三帧同步前分别出现 3734、3717 和 3692 个错误，同步后均为 0，频偏估计误差均小于 0.003 Hz。该重复实验检验相同模型和参数下更换负载序列后的恢复效果。')

# 14
page('13  两径衰落与均衡实验')
p('采用标准 16-QAM 与 RRC 参数，设置回波幅度 ρ=0.65、回波时延 τₑ=T、相位 ψ=40°、Eb/N0=24 dB，开启训练辅助同步。比较中仅切换 11 抽头均衡器，两个接收过程使用相同的信道输出。')
eq(13)
p('两径频率响应由直达波和延迟回波的矢量和决定，各频率分量的增益和相位发生变化。在符号抽样点上，前后符号通过回波相互耦合，理想星座因而形成分散的簇。')
figure('multipath','固定两径信道中的均衡前后星座',6.4)
table(['接收状态','误码数','负载／bit','BER','EVM／%'],metric_rows(D['multipath'],['均衡前','均衡后']),[1.3,1.05,1.3,1.65,1.2],'两径链路的均衡效果')
p('均衡将 BER 从 0.167480 降至 0.001709，约降低 98 倍，EVM 从 53.32% 降至 16.49%。训练样本所估计的复数滤波器抵消了主要符号间耦合，接收簇回到对应星座区域附近。')
p('均衡后的 8192 bit 中仍有 14 个误码，CRC 检查未通过。有限抽头长度、训练估计误差和噪声共同决定剩余误差。该模型描述帧内静态两径频率选择性衰落，实验结论对应本表所列回波参数、训练长度及噪声条件。')

# 15
page('14  数值验证与结果复现')
head('14.1  算法与数据一致性')
p('程序以无噪声恢复、映射与反映射、滤波能量和延迟、理论 BER、随机种子重复性、同步估计、边界输入以及图形交互作为验证对象。完整测试共 160 项。两轮分别使用本机两个独立 Python 环境运行，160 项均通过，并实际运行 10 组预设和 7 类专项实验。')
p('对 13 组导出负载和复数符号重新计算误码数、BER 和 EVM，结果与界面指标一致。50 个 BER 点的 CSV 与 JSON 逐行一致，其中 30 个 OOK、BPSK 和 Gray QPSK 理论值通过 erfc 闭式公式独立核对。9 组效率数据按符号率与带宽重新计算。')
head('14.2  不同随机种子的统计核验')
p('在 Eb/N0=4 dB、矩形成型、每符号 8 点条件下，以种子 11、337 和 20261120 分别仿真 OOK、BPSK 和 Gray QPSK。每组发送 65536 bit，总计 589824 bit。理论 BER 分别为 0.056495、0.012501 和 0.012501。')
table(['种子','OOK BER','BPSK BER','QPSK BER'],[
[s,*[f"{next(r['observed'] for r in D['seed_validation']['ber'] if r['seed']==s and r['family']==f and r['order']==m):.6f}" for f,m in [('ASK',2),('PSK',2),('PSK',4)]]] for s in [11,337,20261120]],[1.4,1.7,1.7,1.8],'三个随机种子下的独立长序列实验')
p('以二项模型标准差计算观测误码数与理论均值的差异，九组结果的最大绝对标准化偏差为 2.63。不同负载与噪声序列得到的误码率围绕相同理论概率波动。')
head('14.3  复现步骤与运行环境')
p('运行环境为 Windows、Python 3.14.6、NumPy 2.5.4、SciPy 1.18.1、Matplotlib 3.11.2 和 PySide6 6.12.0。安装依赖后运行 main.py，选择预设或填写实验参数，运行链路或专项，再导出配置、计数和波形。')
p('项目地址：https://github.com/Huber666/digital-modulation-lab')
p('标准链路与各专项的配置在“实验过程与结果”中分别给出。相同配置与随机种子决定相同数值输出。图形可直接保存完整总览或当前缩放视图，实验解释须与输出中保存的配置对应。')

# 16
page('15  实现中的问题与解决方法')
head('15.1  采样信噪比与比特能量参照')
p('直接把波形采样 SNR 当作 Eb/N0 会使不同过采样倍数和不同阶数的比较混入比例差异。系统分别定义 P/N0 与 Es/(kN0)，显示实际测量值，并将 BER 专项统一到每比特能量参照。接收匹配滤波的噪声处理在链路模型中显式实现。')
head('15.2  极小误码概率的数值稳定性')
p('高信噪比时，两个接近 1 的正态累积概率相减会丢失尾部概率。ASK 与方形 QAM 的判决区间计算采用高斯对称性，将正半轴区间反射到负半轴后求差。OOK 与 Gray 4-QAM 在 0～24 dB 的多个点与独立 erfc 公式核对，相对容差取 3×10⁻¹³。')
head('15.3  滤波增益与处理节点')
p('RC 接收直接抽样需要校准发送脉冲的中心幅值。若原始滤波输出和校准数组共用存储，同步前显示数据会重复缩放。处理时先从原始输出提取抽样，随后各节点仅执行一次校准，并用无噪声参考符号逐点验证。')
p('短负载和非整符号长度下，CRC、填充与保护段容易进入 EVM 和眼图统计。实现按有效负载符号的上下界选取数据，保留最后一个混合承载符号，限定眼图的两符号窗口范围，避免把帧尾静默段计作接收性能。')
head('15.4  频谱分辨率与图形可读性')
p('高载频、低符号率时，实带通上采样后仍使用固定 4096 点 Welch 分段会降低窄带分辨率。改为保证至少覆盖 16 个符号周期后，在载频 10 kHz、符号率 10 Baud 的 OOK 工况下，频点间隔从 19.55 Hz 降为 0.625 Hz，13.5 Hz 的正频带内得到 21 个频点，载波峰位于 10000 Hz。')
p('界面在 1120×760 窗口中检查了坐标、图例和说明边界。通过调整画布最小高度、说明长度和行距，恢复被读数栏遮挡的横轴文字，并保持效率柱状图的有效绘图区。图表导出同时保留高清位图与矢量形式。')
head('15.5  公平比较与统计表达')
p('同步与均衡对比逐样本核对接收输入一致性，固定带宽实验只改变符号率。误码率图将零误码观测与统计上界分别表示，高阶 PSK 近似门限明确标注计算方法。每项结论对应具体模型、参数和样本长度。')

# 17
page('16  结论')
p('平台实现了 ASK、PSK 和 QAM 的多阶调制、脉冲成型、三类信道、帧结构、误码统计和交互观测，并完成训练辅助载波同步、定时同步及固定两径均衡。波形、功率谱、星座和眼图与接收处理节点对应，数值结果通过配置与随机种子复现。')
p('在理想相干 AWGN 与相同 Eb/N0 下，BPSK 和 Gray QPSK 的理论 BER 相同，OOK 达到相同 BER 需要约 3.01 dB 的额外比特能量。固定 Rs 和 α 时，提高阶数增加频谱效率，同时提高达到给定 BER 所需的 Eb/N0。64-QAM 相对 16-QAM 的效率提升 50%，BER=10⁻³ 的门限增加约 4.25 dB。')
p('固定信道截止频率时，符号率升高使发送频谱超出通带，接收眼图闭合，EVM 与 BER 增大。成型滤波约束带外能量，过采样保证复包络处理和独立带通展示的采样条件。相位随机游走导致星座沿角度扩散，幅相精度共同影响高阶调制的判决。')
p('同步实验将 8192 bit 中的误码数从 3760 降至 0，两径均衡实验将误码数从 1372 降至 14。两项结果表明，正确的载波与抽样对齐、针对信道的均衡处理，能够直接改善接收星座和负载恢复质量。')
# 18
page('17  AI辅助设计与学习记录')
head('17.1  AI参与的具体环节')
p('AI参与了任务梳理、通信模型与算法核对、程序实现、界面调整、实验验证和报告整理。以下结合实际完成过程补充具体使用情况。')
for _ in range(8):doc.add_paragraph().paragraph_format.space_after=Pt(9)
head('17.2  与AI交互的收获与心得')
p('与AI的交互围绕通信原理、仿真结果和界面使用展开。以下记录我对关键概念的理解、独立核验方法以及学习中的收获与体会。')
for _ in range(8):doc.add_paragraph().paragraph_format.space_after=Pt(9)

# 所有正文图像、公式和表格均包含在 DOCX 中。
output=ROOT/'_scratch/report_generated/数字调制通信系统仿真与分析报告.docx'
output.parent.mkdir(parents=True,exist_ok=True)
doc.save(output)
repair_report_fonts(output)
print(output)
print('paragraphs',len(doc.paragraphs),'tables',len(doc.tables),'figures',fig_no,'equations',len(doc.element.xpath('.//m:oMath')))
