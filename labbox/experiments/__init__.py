"""Task 3.7 — experiment cards and citation locating for LabBox.

The records themselves are task 3.6's: cards here project `ExperimentInfo` objects
from :mod:`labbox.extraction.models` and resolve their evidence against
:mod:`labbox.parsing.store`. Nothing in this package defines a second experiment
model, so a field's `evidence_ids` means the same thing on a card and in the index.

Public surface for the UI layer and the demo CLI:

    from labbox.experiments import build_card, build_reader, resolve_field

Layering inside the package, lowest first:

    provenance.py  field -> `EvidenceRef` resolution, locators, citation links
    store.py       box-scoped card repository, layered on `PaperStore`
    card.py        the card view-model rendered from a record
    reader.py      the paper reading view + evidence panel
    extract.py     rule-based records built from a paper's own spans (demo source)
    cli.py         command line demo, card/reader JSON export, citation lookup

Both screens are view-models, not markup: `ExperimentCard.to_dict()` and
`ReaderDocument.to_dict()` are what member A's frontend renders, and
`provenance.reader_url` is the navigation contract a "查看依据" click follows.
"""

from __future__ import annotations

from .card import (
    MISSING_SECTION,
    MISSING_VALUE,
    CardSection,
    CardValue,
    ExperimentCard,
    build_card,
    build_cards,
)
from .extract import extract_experiment
from .provenance import (
    RECORD_KEY,
    STATUS_NO_EVIDENCE,
    STATUS_RESOLVED,
    STATUS_UNRESOLVED,
    EvidenceRef,
    FieldEvidence,
    FieldNote,
    Locator,
    ids_of_field,
    reader_panel_url,
    reader_url,
    resolve_field,
)
from .reader import ReaderBlock, ReaderDocument, ReaderPage, build_reader, merge_notes
from .store import ExperimentStore, ExperimentStoreError

__all__ = [
    "CardSection",
    "CardValue",
    "EvidenceRef",
    "ExperimentCard",
    "ExperimentStore",
    "ExperimentStoreError",
    "FieldEvidence",
    "FieldNote",
    "Locator",
    "MISSING_SECTION",
    "MISSING_VALUE",
    "RECORD_KEY",
    "ReaderBlock",
    "ReaderDocument",
    "ReaderPage",
    "STATUS_NO_EVIDENCE",
    "STATUS_RESOLVED",
    "STATUS_UNRESOLVED",
    "build_card",
    "build_cards",
    "build_reader",
    "extract_experiment",
    "ids_of_field",
    "merge_notes",
    "reader_panel_url",
    "reader_url",
    "resolve_field",
]
