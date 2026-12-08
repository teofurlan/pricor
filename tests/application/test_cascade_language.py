from pricor.importing.application.cascade import ClassifierStage, run_cascade
from pricor.domain.profile import ColumnProfile, SheetProfile, profile_sheet
from pricor.shared.ports.column_classifier import ColumnClassification, ColumnRole


class _PlainClassifier:
    """Classifier without a `language` parameter (e.g. heuristics or Laya)."""

    def classify_column(
        self, column: ColumnProfile, sheet: SheetProfile | None = None
    ) -> ColumnClassification:
        return ColumnClassification(column.index, column.raw_header, ColumnRole.IGNORE, 0.2, "low")

    def classify_sheet(self, sheet: SheetProfile) -> list[ColumnClassification]:
        return [self.classify_column(c, sheet) for c in sheet.columns]


class _LanguageAwareClassifier:
    def __init__(self) -> None:
        self.seen_languages: list[str] = []

    def classify_column(
        self, column: ColumnProfile, sheet: SheetProfile | None = None, language: str = "en"
    ) -> ColumnClassification:
        self.seen_languages.append(language)
        return ColumnClassification(
            column.index, column.raw_header, ColumnRole.CODE, 0.9, f"lang={language}"
        )

    def classify_sheet(
        self, sheet: SheetProfile, language: str = "en"
    ) -> list[ColumnClassification]:
        self.seen_languages.append(language)
        return [
            ColumnClassification(c.index, c.raw_header, ColumnRole.CODE, 0.9, f"lang={language}")
            for c in sheet.columns
        ]


def test_run_cascade_forwards_language_only_to_language_aware_classifiers():
    sheet = profile_sheet([["Código"], ["A-1"], ["A-2"]])
    lang_clf = _LanguageAwareClassifier()
    stages = [
        ClassifierStage("plain", _PlainClassifier(), threshold=0.9),
        ClassifierStage("gemma", lang_clf, threshold=0.75),
    ]

    decisions, notices, _ = run_cascade(stages, sheet, language="es")

    assert not notices
    assert lang_clf.seen_languages == ["es"]
    assert decisions[0].proposals[-1].rationale == "lang=es"
