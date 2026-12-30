"""The figure for §6.1: what a censored reading is worth, against how many there are.

    cd <repo> && source ops/env.sh && .venv/bin/python tools/plot_censoring_response.py

One panel, eleven points, two fitted lines. Each point is a strain of the APEXgo external
panel: its share of readings that are ">64 uM" on the x axis, and on the y axis how much
better the treatment that keeps a censored reading as a BOUND scores than the two that do
not -- dropping the row, and collapsing the peptide to one minimum.

The figure exists because the average hides the result. Over all 1,430 readings the four
treatments are a draw; across strains spanning 18% to 98% censored the advantage rises with
the censoring rate, both slopes excluding zero. A reader who sees only the mean concludes
the censored channel does not matter, which is the opposite of what the data says.

Regenerates docs/images/what-a-bound-is-worth.png. Numbers come from the same functions
tools/measure_external_panel.py reports, so the figure and the table cannot disagree.
"""
import statistics
import sys

import numpy as np

sys.path.insert(0, "backend")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from amp.measure.baselines import (PER_READING_AS_BOUNDS, PER_READING_DROPPED, fit_baseline)
from amp.measure.censored import log_likelihood
from amp.measure.external import load_panel
from amp.measure.observations import MIC, RIGHT, load_observations
from amp.measure.splits import CALIBRATION, DEVELOPMENT, three_way
from runtime.project_paths import repo_root

INK = "#1b1b1f"
MUTED = "#6b6b76"
BOUNDS_VS_DROPPED = "#2f6f4f"
BOUNDS_VS_MINIMUM = "#8a5a2b"
GRID = "#e4e4ea"


def main() -> None:
    panel = load_panel()
    if not panel:
        raise SystemExit("the APEXgo panel is not installed")
    observations = load_observations(MIC)
    partition = three_way(observations)
    training = partition.select(observations, DEVELOPMENT)
    calibration = partition.select(observations, CALIBRATION)

    predictions = {}
    for treatment in (PER_READING_AS_BOUNDS, PER_READING_DROPPED, "A_minimum"):
        predictions[treatment] = fit_baseline(treatment, training).calibrate(
            calibration).predict(panel)

    strains = sorted({o.target_key for o in panel})
    share, over_dropped, over_minimum, labels = [], [], [], []
    for strain in strains:
        rows = [(index, o) for index, o in enumerate(panel) if o.target_key == strain]

        def mean_score(treatment):
            return statistics.fmean([
                log_likelihood(*o.log2_bounds(), predictions[treatment][index].mean,
                               predictions[treatment][index].sd) for index, o in rows])

        share.append(sum(1 for _, o in rows if o.channel == RIGHT) / len(rows))
        over_dropped.append(mean_score(PER_READING_AS_BOUNDS) - mean_score(PER_READING_DROPPED))
        over_minimum.append(mean_score(PER_READING_AS_BOUNDS) - mean_score("A_minimum"))
        organism, _, strain_name = strain.partition("|")
        genus, _, species = organism.partition(" ")
        labels.append(f"{genus[0]}. {species}")

    figure, axes = plt.subplots(figsize=(9.6, 5.4), dpi=200)
    figure.patch.set_facecolor("white")
    axes.set_facecolor("white")
    grid = np.linspace(0.1, 1.02, 50)

    for values, colour, name in ((over_minimum, BOUNDS_VS_MINIMUM, "against one minimum per peptide"),
                                 (over_dropped, BOUNDS_VS_DROPPED, "against dropping the censored row")):
        slope, intercept = np.polyfit(share, values, 1)
        correlation = float(np.corrcoef(share, values)[0, 1])
        axes.plot(grid, intercept + slope * grid, color=colour, linewidth=1.6, zorder=2)
        axes.scatter(share, values, s=46, color=colour, zorder=3, edgecolor="white",
                     linewidth=0.8,
                     label=f"{name}   slope {slope:+.3f}, r = {correlation:+.2f}")

    axes.axhline(0, color=MUTED, linewidth=0.9, linestyle=(0, (4, 3)), zorder=1)
    axes.grid(True, color=GRID, linewidth=0.7, zorder=0)
    axes.set_axisbelow(True)
    for position in ("top", "right"):
        axes.spines[position].set_visible(False)
    for position in ("left", "bottom"):
        axes.spines[position].set_color(GRID)

    # Only the two ends are named. Labelling all eleven put three E. coli strains and two
    # S. aureus strains on top of each other, which told a reader less than nothing.
    least, most = int(np.argmin(share)), int(np.argmax(share))
    for index, (offset, align) in ((least, ((6, 10), "left")), (most, ((-6, 10), "right"))):
        axes.annotate(f"{labels[index]}  {share[index]:.0%}",
                      (share[index], over_dropped[index]), textcoords="offset points",
                      xytext=offset, ha=align, fontsize=8.4, color=MUTED, style="italic")

    axes.set_xlabel("share of that strain's readings that are “>64 µM”",
                    fontsize=10.5, color=INK)
    axes.set_ylabel("advantage of keeping the bound\n(mean log predictive score)",
                    fontsize=10.5, color=INK)
    axes.set_title("What a censored reading is worth, against how many of them there are",
                   fontsize=12.5, color=INK, pad=14, loc="left")
    axes.set_xlim(0.10, 1.03)
    axes.xaxis.set_major_formatter(lambda value, _: f"{value:.0%}")
    axes.tick_params(colors=MUTED, labelsize=9)
    legend = axes.legend(loc="upper left", frameon=False, fontsize=9.2)
    for text in legend.get_texts():
        text.set_color(INK)

    note = ("APEXgo panel, 130 peptides × 11 strains, 1,430 readings. Our own catalogue "
            "is 2% censored, where the predicted advantage is +0.0005 —\nwhich is why the "
            "same question could not be answered at home. Over all 1,430 readings the four "
            "treatments are a draw.")
    figure.text(0.012, 0.015, note, fontsize=8.2, color=MUTED, va="bottom")
    figure.subplots_adjust(left=0.098, right=0.985, top=0.9, bottom=0.235)

    out = repo_root() / "docs" / "images" / "what-a-bound-is-worth.png"
    figure.savefig(out, facecolor="white")
    print(f"wrote {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
