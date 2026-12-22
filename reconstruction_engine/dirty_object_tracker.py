"""
GOMZI BOB PRO V22.0 — Dirty Object Tracker & Transactional Edit Engine.

Tracks per-object CLEAN / MODIFIED / CREATED / DELETED / PROTECTED / CONFLICTED
states, keeps an old-vs-new change journal, detects revision conflicts, and
supports atomic commit / rollback without rebuilding unrelated objects
(Prompt Sections 09 & 12).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class ObjectDirtyState(str, Enum):
    CLEAN = "CLEAN"
    MODIFIED = "MODIFIED"
    CREATED = "CREATED"
    DELETED = "DELETED"
    PROTECTED = "PROTECTED"
    CONFLICTED = "CONFLICTED"


@dataclass
class ChangeJournalEntry:
    object_id: str
    property_name: str
    old_value: Any
    new_value: Any
    revision: int


class RevisionConflictError(RuntimeError):
    """Raised when an edit targets a stale document revision."""


class ProtectedObjectError(PermissionError):
    """Raised when attempting to mutate a protected/locked source object."""


class DirtyObjectTracker:
    """Tracks incremental object edits with atomic commit and rollback."""

    def __init__(self, base_revision: int = 1) -> None:
        self.revision: int = base_revision
        self.states: Dict[str, ObjectDirtyState] = {}
        self.properties: Dict[str, Dict[str, Any]] = {}
        self.journal: List[ChangeJournalEntry] = []
        self._snapshot: Optional[Dict[str, Any]] = None

    def register_object(
        self,
        object_id: str,
        initial_properties: Dict[str, Any],
        protected: bool = False,
    ) -> None:
        self.properties[object_id] = copy.deepcopy(initial_properties)
        self.states[object_id] = (
            ObjectDirtyState.PROTECTED if protected else ObjectDirtyState.CLEAN
        )

    def begin_transaction(self) -> None:
        self._snapshot = {
            "revision": self.revision,
            "states": copy.deepcopy(self.states),
            "properties": copy.deepcopy(self.properties),
            "journal_len": len(self.journal),
        }

    def apply_edit(
        self,
        object_id: str,
        expected_revision: int,
        updates: Dict[str, Any],
    ) -> List[ChangeJournalEntry]:
        if expected_revision != self.revision:
            self.states[object_id] = ObjectDirtyState.CONFLICTED
            raise RevisionConflictError(
                f"Revision conflict on {object_id}: expected {expected_revision}, current {self.revision}"
            )
        if object_id not in self.properties:
            raise KeyError(f"Unknown object_id: {object_id}")
        if self.states.get(object_id) == ObjectDirtyState.PROTECTED:
            raise ProtectedObjectError(
                f"Object {object_id} is protected and cannot be mutated directly."
            )

        entries: List[ChangeJournalEntry] = []
        cur_props = self.properties[object_id]
        for key, new_val in updates.items():
            old_val = copy.deepcopy(cur_props.get(key))
            if old_val == new_val:
                continue
            cur_props[key] = copy.deepcopy(new_val)
            entry = ChangeJournalEntry(
                object_id=object_id,
                property_name=key,
                old_value=old_val,
                new_value=copy.deepcopy(new_val),
                revision=self.revision + 1,
            )
            self.journal.append(entry)
            entries.append(entry)

        if entries:
            self.states[object_id] = ObjectDirtyState.MODIFIED
        return entries

    def commit(self) -> int:
        self.revision += 1
        self._snapshot = None
        return self.revision

    def rollback(self) -> int:
        if self._snapshot is None:
            return self.revision
        self.revision = self._snapshot["revision"]
        self.states = self._snapshot["states"]
        self.properties = self._snapshot["properties"]
        self.journal = self.journal[: self._snapshot["journal_len"]]
        self._snapshot = None
        return self.revision

    def dirty_object_ids(self) -> List[str]:
        return [
            oid
            for oid, st in self.states.items()
            if st in (ObjectDirtyState.MODIFIED, ObjectDirtyState.CREATED, ObjectDirtyState.DELETED)
        ]
