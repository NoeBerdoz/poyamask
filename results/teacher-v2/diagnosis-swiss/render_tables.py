"""Render the scored label, kind, metric, and epoch tables as Markdown."""

import json

from analyze import LOCKED, MATCHED, PUBLISHED, TEACHER, WIDE
from score_models import EPOCHS, OUT

SETS = ("t2-dev", "t1-swiss", "t1-openpii-1m")
DISPLAY = {
    LOCKED: "Screen 31 / 0.40",
    WIDE: "Screen 35 / 0.40",
    MATCHED: "Screen 35 / 0.50",
    TEACHER: "Teacher v1 35 / 0.50",
    PUBLISHED: "Published 42 / 0.50",
}
REFERENCES = (LOCKED, TEACHER, PUBLISHED)


def table(headers, rows):
    for row in (headers, ["---"] * len(headers), *rows):
        print("| " + " | ".join(str(value) for value in row) + " |")
    print()


def pair(group, model):
    return f"+{group[model]['model_only']} / −{group[model]['baseline_only']}"


def protected(group, model):
    return f"{group[model]['protected']:,}/{group['gold']:,}"


def recall(results):
    return f"{results['n_protected']:,}/{results['n_entities']:,}"


def precision(results):
    return f"{results['correct_chars']:,}/{results['predicted_chars']:,}"


def main():
    analysis = json.loads((OUT / "breakdown.json").read_text())
    table(
        ["Set", "Configuration", "Strict recall", "Character precision", "Gain / loss vs screen"],
        [
            [
                dataset,
                DISPLAY[model],
                recall(totals[model]),
                precision(totals[model]),
                pair(total_group, model) if model != LOCKED else "—",
            ]
            for dataset in SETS
            if dataset in analysis
            for totals in [analysis[dataset]["totals"]]
            for total_group in [collapse(analysis[dataset]["groups"]["kind"], totals)]
            for model in DISPLAY
            if model in totals
        ],
    )
    for dataset in SETS[:2]:
        if dataset not in analysis:
            continue
        for field in ("kind", "label"):
            print(f"### {dataset} by {field}\n")
            table(
                [
                    field.capitalize(),
                    *[DISPLAY[model] for model in REFERENCES],
                    "Screen misses",
                    "Teacher gain / loss",
                    "Published gain / loss",
                ],
                [
                    [
                        group_name,
                        *[protected(group, model) for model in REFERENCES],
                        group["gold"] - group[LOCKED]["protected"],
                        pair(group, TEACHER),
                        pair(group, PUBLISHED),
                    ]
                    for group_name, group in analysis[dataset]["groups"][field].items()
                ],
            )
    if all(dataset in analysis for dataset in SETS[:2]):
        if epochs := [
            name
            for name in EPOCHS
            if all(f"{name}-0.40" in analysis[dataset]["totals"] for dataset in SETS[:2])
        ]:
            print("### Round 3 at 31 prompts and 0.40\n")
            rows = []
            for name in epochs:
                model = f"{name}-0.40"
                dev, swiss = (analysis[dataset] for dataset in SETS[:2])
                rows.append(
                    [
                        name,
                        recall(dev["totals"][model]),
                        precision(dev["totals"][model]),
                        recall(swiss["totals"][model]),
                        precision(swiss["totals"][model]),
                        *[
                            protected(swiss["groups"]["kind"][kind], model)
                            for kind in ("AVS", "PHONE", "IBAN", "other")
                        ],
                    ]
                )
            table(
                [
                    "Epoch",
                    "T2-dev recall",
                    "T2-dev precision",
                    "Swiss-set recall",
                    "Swiss-set precision",
                    "AVS",
                    "Phone",
                    "IBAN",
                    "Other",
                ],
                rows,
            )

            table(
                ["Epoch", "T2-dev AVS", "Phone", "IBAN", "Other", "CSV"],
                [
                    [
                        name,
                        *[
                            protected(analysis["t2-dev"]["groups"]["kind"][kind], f"{name}-0.40")
                            for kind in ("AVS", "PHONE", "IBAN", "other")
                        ],
                        protected(analysis["t2-dev"]["groups"]["source"]["csv"], f"{name}-0.40"),
                    ]
                    for name in epochs
                ],
            )


def collapse(groups, models):
    return {
        name: {
            key: sum(group[name][key] for group in groups.values())
            for key in ("baseline_only", "model_only")
        }
        for name in models
    }


if __name__ == "__main__":
    main()
