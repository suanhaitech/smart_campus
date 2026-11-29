"""共享调度图表输出，绘图依赖仅在调用时加载。"""


def plot_lines(series, path, *, xlabel, ylabel, title):
    from matplotlib.figure import Figure
    from matplotlib.font_manager import FontProperties, fontManager
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from campus_traffic.file_io import atomic_path

    figure = Figure(figsize=(9, 5.5))
    FigureCanvasAgg(figure)
    axis = figure.subplots()
    available = {font.name for font in fontManager.ttflist}
    family = next(
        (
            name
            for name in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC")
            if name in available
        ),
        "DejaVu Sans",
    )
    font = FontProperties(family=family)
    for label, x, y in series:
        axis.plot(x, y, label=label)
    axis.set(xlabel=xlabel, ylabel=ylabel, title=title)
    axis.grid(alpha=0.25)
    for label in (axis.xaxis.label, axis.yaxis.label, axis.title):
        label.set_fontproperties(font)
    if len(series) > 1:
        axis.legend(prop=font)
    figure.tight_layout()
    with atomic_path(path) as temporary:
        figure.savefig(temporary, format="png", dpi=160)
    figure.clear()
