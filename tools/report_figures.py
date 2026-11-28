"""生成课程报告使用的可复现实验数据和印刷图表。"""
from pathlib import Path
from dataclasses import replace,asdict
import sys,json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy import signal
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modlab.core import Config,simulate
from modlab.experiments import channel_study,sync_study,phase_study,sampling_study,pulse_study,efficiency_study
from modlab.gui import PRESETS
from modlab.plots import _eye
OUT=ROOT/'docs/report-assets';OUT.mkdir(exist_ok=True)
plt.rcParams.update({'font.family':['Microsoft YaHei','DejaVu Sans'],'axes.unicode_minus':False,'font.size':10,'axes.titlesize':11,'axes.labelsize':10,'legend.fontsize':9,'figure.facecolor':'white','axes.spines.top':False,'axes.spines.right':False,'axes.grid':True,'grid.alpha':.2,'savefig.facecolor':'white'})
colors=['#087f8c','#3965ad','#c47c1d','#b94a61','#795a9c']
data={'default_config':asdict(Config()),'source_commit':'59a6725cd1516a9edf7417c746ebc7b98e12248c'}
def save(fig,name):
    fig.savefig(OUT/(name+'.png'),dpi=220,bbox_inches='tight',pad_inches=.12)
    plt.close(fig)
def scatter(ax,r,title):
    c=r.config;start=c.guard_symbols+c.pilot_symbols;count=min(1200,int(np.ceil(c.payload_bits/np.log2(c.order))));v=r.samples[start:start+count]
    ax.scatter(v.real,v.imag,s=3,alpha=.28,color=colors[0])
    ax.scatter(r.points.real,r.points.imag,s=28,facecolors='none',edgecolors=colors[2],linewidths=1)
    ax.set(title=title,xlabel='同相 I',ylabel='正交 Q');ax.set_aspect('equal',adjustable='box')
def record(r):return {'config':asdict(r.config),'metrics':r.metrics}
standard=simulate(Config());data['standard']=record(standard)
archived=json.loads((OUT/'data.json').read_text('utf8'))
ber=archived['ber'];data['ber']=ber
# 所有理论/Monte Carlo 点来自已验收导出，不重新抽样。
fig,ax=plt.subplots(figsize=(7,3.4),layout='constrained')
for name,color in zip(dict.fromkeys(x['name'] for x in ber),colors):
    rows=[r for r in ber if r['name']==name];x=np.array([r['ebn0_db'] for r in rows]);y=np.array([r['ber'] for r in rows]);lo=np.array([r['ci_low'] for r in rows]);hi=np.array([r['ci_high'] for r in rows]);nz=y>0
    ax.semilogy(x,[r['theory'] for r in rows],color=color,label=name)
    ax.errorbar(x[nz],y[nz],yerr=[y[nz]-lo[nz],hi[nz]-y[nz]],fmt='o',ms=3,color=color,capsize=2)
    ax.scatter(x[~nz],hi[~nz],marker='v',s=20,color=color)
ax.set(xlabel='每比特信噪比 Eb/N0 / dB',ylabel='比特误码率 BER',xlim=(0,18),ylim=(1e-6,1));ax.legend(ncol=3)
save(fig,'ber')
# 同一比特能量参照下三类星座
fig,axes=plt.subplots(1,3,figsize=(7,2.3),layout='constrained')
recs=[]
for ax,(fam,m) in zip(axes,[('ASK',4),('PSK',8),('QAM',16)]):
    r=simulate(Config(family=fam,order=m,noise_mode='Eb/N0',snr_db=12))
    scatter(ax,r,f'{m}-{fam}');recs.append(record(r))
data['constellations']=recs;save(fig,'constellations')
# 标准链路时域/眼图
fig,axes=plt.subplots(1,2,figsize=(7,2.65),layout='constrained')
r=standard;start=r.config.guard_symbols+r.config.pilot_symbols+4;pos=r.sample_positions[start:start+10];idx=np.arange(int(pos[0]-16),int(pos[-1]+16))
axes[0].plot((idx-pos[0])/16,r.matched[idx].real,color=colors[0],label='接收滤波 I')
axes[0].step(np.arange(10),r.symbols[start:start+10].real,where='mid',color=colors[2],label='发送符号 I',lw=1)
axes[0].scatter(np.arange(10),r.samples[start:start+10].real,s=13,color=colors[3],label='判决输入 I')
axes[0].set(xlabel='相对符号时刻 t/T',ylabel='幅度',title='16-QAM 标准链路');axes[0].legend(fontsize=7)
_eye(axes[1],r);axes[1].set_title('接收滤波输出眼图')
save(fig,'baseline')
# 带限四速率
results=channel_study(Config());data['channel']=[record(r) for r in results]
fig,axes=plt.subplots(2,2,figsize=(7,4),layout='constrained')
for ax,r in zip(axes.ravel(),results):
    _eye(ax,r);ax.set_title(f"{r.config.symbol_rate:g} Baud   BER = {r.metrics['ber']:.3g}")
save(fig,'channel')
# 同种子SNR改变，仅噪声幅度变化
rr=[simulate(Config(snr_db=db)) for db in (0,12)]
data['noise_eyes']=[record(r) for r in rr]
fig,axes=plt.subplots(1,2,figsize=(7,2.45),layout='constrained')
for ax,r in zip(axes,rr):
    _eye(ax,r);ax.set_title(f"采样 SNR = {r.config.snr_db:g} dB")
save(fig,'noise_eyes')
# 相位噪声
rr=phase_study(Config());data['phase']=[record(r) for r in rr]
fig,axes=plt.subplots(1,4,figsize=(7,2.05),layout='constrained')
for ax,r in zip(axes,rr): scatter(ax,r,f"{r.config.phase_noise_deg:g}°/√符号")
save(fig,'phase')
# 脉冲成型
rr=pulse_study(Config());data['pulse']=[record(r) for r in rr]
fig,axes=plt.subplots(1,2,figsize=(7,2.65),layout='constrained')
for r,color in zip(rr,colors):
    c=r.config;start=int((c.guard_symbols+c.pilot_symbols+4)*c.sps+(len(r.tx_taps)-1)/2);env=r.tx[start:start+16*c.sps]
    axes[0].plot(np.arange(len(env))/c.sps,np.unwrap(np.angle(env)),label=c.pulse,color=color)
    f,p=signal.welch(r.tx,fs=c.fs,nperseg=4096,return_onesided=False,detrend=False);ix=np.argsort(f)
    axes[1].plot(f[ix]/c.symbol_rate,10*np.log10(np.maximum(p[ix]/max(p),1e-12)),label=c.pulse,color=color)
axes[0].set(xlabel='相对符号时刻 t/T',ylabel='展开相位 / rad',title='相同 QPSK 序列')
axes[1].set(xlabel='归一化频率 f/Rs',ylabel='归一化 PSD / dB',xlim=(-3,3),ylim=(-85,3),title='矩形与 RRC 成型')
for ax in axes:ax.legend()
save(fig,'pulse')
# 采样重建
traces,pulses=sampling_study(Config());data['sampling']=[{k:float(t[k]) for k in ('factor','fs','alias_hz','rmse')} for t in traces]
fig,axes=plt.subplots(1,3,figsize=(7,2.3),layout='constrained')
for ax,t in zip(axes,traces):
    ax.plot(t['t']*1000,t['reference'],color='#aab7c0',label='原信号')
    ax.plot(t['t']*1000,t['reconstructed'],color=colors[0],label='sinc 重建')
    ax.scatter(t['sample_t']*1000,t['sample_y'],s=10,color=colors[2],label='样本')
    ax.set(title=f"Fs/f₀ = {t['factor']:g}",xlabel='时间 / ms',ylabel='幅度')
axes[0].legend(fontsize=7)
save(fig,'sampling')
# 同步
before,after=sync_study(Config());data['sync']=[record(before),record(after)]
assert np.array_equal(before.rx,after.rx)
fig,axes=plt.subplots(1,2,figsize=(7,2.7),layout='constrained')
scatter(axes[0],before,'同步前');scatter(axes[1],after,'同步后');save(fig,'sync')
# 多径均衡对
rr=[simulate(replace(Config(),**PRESETS[n])) for n in ['两径衰落 · 均衡前','两径衰落 · 均衡后']]
assert np.array_equal(rr[0].rx,rr[1].rx)
data['multipath']=[record(r) for r in rr]
fig,axes=plt.subplots(1,2,figsize=(7,2.7),layout='constrained')
for ax,r,title in zip(axes,rr,['均衡前','11 抽头均衡后']):scatter(ax,r,title)
save(fig,'multipath')
data['efficiency']=efficiency_study(Config())
data['seed_validation']=archived['seed_validation']
# 与保留的逐案例原始数据比对，避免随机样本发生无意变化。
for name in ['channel','sync','phase','pulse']:
    assert data[name]==archived[name],name
assert data['standard']['metrics']==json.loads((ROOT/'sample_outputs/standard_link/metrics.json').read_text('utf8'))
(OUT/'data.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
# interface.png 为最终界面实际截图，生成实验图时保留。
print('Report figures and numerical comparisons complete')
for key in ['channel','noise_eyes','phase','sampling']:
    print(key,data[key] if key=='sampling' else [v['metrics'] for v in data[key]])
