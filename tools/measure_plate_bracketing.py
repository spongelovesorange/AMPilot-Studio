"""Does the order form's default top well actually reach the MICs it will be asked to measure?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_plate_bracketing.py

The pipeline predicts MIC in **uM**. The order form and the plate are in **ug/mL**. Nothing
converted between them, so a researcher could read a predicted MIC, plan a plate to the default
128 ug/mL top well, and not see that the two do not meet. When the top well sits below the MIC
the plate returns "> 128 ug/mL": a right-censored reading, which measures nothing except that
the answer is somewhere above where the plate stopped.

This is not hypothetical in this deployment. Of the real researcher-submitted measurements:

    dev runtime          6 of 18 rows right-censored (33%), at >128 and >256 ug/mL
    production runtime   1 of 2 rows right-censored, HC50 >100 uM

128 and 256 are this repository's OWN two defaults (synthesis_order.py and
material_and_approval.py). Researchers ran plates at the concentrations the tool suggested and a
third of their readings came back as bounds. The same repository then had to teach its HC50
regressor to survive 513 right-censored training labels, so it is manufacturing upstream exactly
the kind of record it pays to handle downstream.

What this script measures, and the conclusion it supports:

A fixed top well in ug/mL is a DIFFERENT molar ceiling for every peptide, because molarity
divides by mass. The same 128 ug/mL is about 85 uM for a 1500 Da peptide and about 28 uM for a
4500 Da one -- a three-fold difference in what the plate can see, decided by nothing but length.
So the answer is not a larger constant. There is no constant that is right for both, and the
check has to be made per candidate, against that candidate's own mass and its own prediction.

It trains nothing, writes no artifact, and reads only the labelled MIC corpus already in the
repository.
"""
import sys

sys.path.insert(0, "backend")
from amp.bench.translation_risk import ug_per_ml_to_micromolar
from amp.tools.predictor_training import catalog_records

# The two top wells this repository already defaults to, and a common larger one, so the table
# shows what raising the constant would and would not buy.
TOP_WELLS_UG_PER_ML = (128.0, 256.0, 512.0)
# Representative peptide masses. Not a claim about any distribution: they bracket the range an
# antimicrobial peptide of 12 to 40 residues actually occupies, so the mass dependence is
# visible rather than averaged away.
MASSES_DA = (1500, 2000, 2500, 3000, 3500, 4500)
QUANTILES = (0.25, 0.50, 0.75, 0.90, 0.95, 0.99)


def labelled_mic_micromolar():
    """The MIC labels the regressor trains on, in uM (TASKS['mic_regressor'] label is mic_uM)."""
    rows = catalog_records("mic_regressor")
    return sorted(row["_label"] for row in rows
                  if isinstance(row.get("_label"), (int, float)) and row["_label"] > 0)


def quantile(values, q):
    return values[min(int(q * len(values)), len(values) - 1)]


def main():
    values = labelled_mic_micromolar()
    print(f"MIC corpus: {len(values)} labelled rows, uM\n")
    print("  distribution")
    for q in QUANTILES:
        print(f"    p{int(q * 100):2d} = {quantile(values, q):9.2f} uM")
    print(f"    max  = {max(values):9.2f} uM\n")

    print("  what a fixed top well reaches, by peptide mass")
    print("    " + "MW (Da)".rjust(8)
          + "".join(f"{int(top)} ug/mL".rjust(18) for top in TOP_WELLS_UG_PER_ML))
    for mass in MASSES_DA:
        cells = []
        for top in TOP_WELLS_UG_PER_ML:
            ceiling = ug_per_ml_to_micromolar(top, mass)
            reached = sum(1 for v in values if v <= ceiling) / len(values)
            cells.append(f"{ceiling:6.1f} uM {100 * reached:4.1f}%".rjust(18))
        print(f"    {mass:8d}" + "".join(cells))

    print("\n  The percentage is the share of corpus MICs the plate could read at all; the rest"
          "\n  come back as bounds. It moves by ten points across this mass range at a fixed top"
          "\n  well, which is why the check belongs per candidate rather than in a constant.")


if __name__ == "__main__":
    main()
