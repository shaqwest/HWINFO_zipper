from __future__ import annotations

import io

from parser_engine import sanitize_name  # noqa: E402

import matplotlib  # noqa: E402
matplotlib.use("Agg")  # force headless backend before importing pyplot
import matplotlib.pyplot as plt  # noqa: E402


def render_csv_graphs(
    parsed_data: dict,
    csv_stem: str,
    progress_cb: Callable[[int, int], None] | None = None,
) -> list[tuple[str, bytes]]:
    """Render each plot group as a stacked dark-themed JPEG.

    Args:
        parsed_data: Output of ``parse_hwinfo_csv``.
        csv_stem: Source CSV file stem (e.g. ``"hwinfo_export"``).
        progress_cb: Optional ``(idx, total)`` callback per group.

    Returns:
        ``[(filename, jpeg_bytes), ...]``. Each JPEG starts with
        ``0xFF 0xD8 0xFF``.
    """
    clean_stem = sanitize_name(csv_stem)
    df = parsed_data["df"]
    elapsed = parsed_data["elapsed_seconds"]
    plot_groups = parsed_data["plot_groups"]

    total_groups = len(plot_groups)
    results: list[tuple[str, bytes]] = []

    for idx, (group_name, cols) in enumerate(plot_groups, start=1):
        fig, axes = _build_group_figure(df, elapsed, cols, idx, total_groups)
        try:
            buf = io.BytesIO()
            fig.savefig(
                buf,
                format="jpeg",
                dpi=130,
                bbox_inches="tight",
                facecolor=fig.get_facecolor(),
            )
            results.append(
                (
                    _build_filename(clean_stem, idx, group_name),
                    buf.getvalue(),
                )
            )
        finally:
            plt.close(fig)

        if progress_cb is not None:
            progress_cb(idx, total_groups)

    return results


def _build_group_figure(
    df: "pd.DataFrame",
    elapsed: list[float],
    cols: list[str],
    idx: int,
    total_groups: int,
):
    """Create one stacked subplot per column, always returning a list of axes."""
    nrows = len(cols)
    fig, axes = plt.subplots(
        nrows=nrows,
        ncols=1,
        sharex=True,
        figsize=(11, max(2.6 * nrows, 3.5)),
    )
    if nrows == 1:
        axes = [axes]

    # Dark flat styling shared across every subplot.
    fig.set_facecolor("#1E1E1E")
    fig.suptitle(
        f"{idx}/{total_groups} Group: {sanitize_name(cols[0])}",
        color="#E5E7EB",
        fontsize=12,
        y=0.98,
    )

    for ax, col in zip(axes, cols):
        ax.set_facecolor("#1E1E1E")
        ax.grid(True, color="#333842", linewidth=0.8)
        ax.tick_params(
            colors="#E5E7EB",
            labelsize=9,
            which="both",
        )
        for spine in ax.spines.values():
            spine.set_color("#333842")

        ax.plot(
            elapsed,
            df[col].to_numpy(dtype=float),
            color="#9CA3AF",
            linewidth=1.3,
            label=col,
        )
        ax.set_title(
            f"Column: {col}",
            color="#E5E7EB",
            fontsize=10,
            pad=6,
        )
        ax.set_xlabel("Elapsed Time (s)", color="#E5E7EB", fontsize=9, labelpad=4)

    return fig, axes


def _build_filename(
    clean_stem: str,
    idx: int,
    group_name: str,
) -> str:
    return f"{clean_stem}_graph{idx:02d}_{sanitize_name(group_name)}.jpeg"