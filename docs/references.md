# 参考资料与实现来源

实现依赖 NumPy、SciPy、Matplotlib、PySide6。未复制所调研通信项目的源代码；后续若引入，须记录文件、版本、修改与许可。

- CommPy：https://github.com/veeresht/CommPy，调制、成型和测试思路，BSD-3-Clause。
- scikit-dsp-comm：https://github.com/mwickert/scikit-dsp-comm，教学通信实验，BSD-2-Clause。
- PySDR：https://pysdr.org/，复基带、成型与同步教学说明，CC BY-NC-SA 4.0。
- Siggen：https://github.com/ronnymilleo/siggen，视图与实验流程参考，GPL-3.0；未引入其代码。
- SciPy：https://docs.scipy.org/doc/scipy/reference/signal.html，upfirdn、Welch、FIR、卷积与重采样。
- Qt for Python：https://doc.qt.io/qtforpython-6/，GUI、信号槽与工作线程。
- Matplotlib：https://matplotlib.org/stable/，嵌入 Qt、布局和图像导出。

参考许可适用于各自内容，不替代 Python 依赖的自身许可证。保留依赖许可文件。

- Wilson E B. Probable Inference, the Law of Succession, and Statistical Inference. Journal of the American Statistical Association, 1927, 22(158), 209–212. DOI: https://doi.org/10.1080/01621459.1927.10502953 ，误码率 Wilson 区间的统计方法来源。
