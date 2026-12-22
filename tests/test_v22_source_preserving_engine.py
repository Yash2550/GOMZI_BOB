"""
GOMZI BOB PRO V22.0 — Source-Preserving Dependency Graph, Copy-on-Write & Dirty Tracker Tests.
"""

import pytest

from reconstruction_engine.dirty_object_tracker import (
    DirtyObjectTracker,
    ObjectDirtyState,
    ProtectedObjectError,
    RevisionConflictError,
)
from reconstruction_engine.object_dependency_graph import ObjectDependencyGraph


def test_shared_resource_detection_and_copy_on_write():
    g = ObjectDependencyGraph()
    g.register_resource("img_logo", "image", payload={"sha256": "abc123", "tint": "#000000"})
    g.link_object_resource("page1_logo", "img_logo")
    g.link_object_resource("page2_logo", "img_logo")

    assert g.is_shared_resource("img_logo") is True
    assert g.get_affected_objects("img_logo") == {"page1_logo", "page2_logo"}

    # Editing page1_logo clones the shared resource; page2_logo stays untouched
    new_rid = g.clone_resource_for_instance("img_logo", "page1_logo", updates={"tint": "#9BC028"})
    assert new_rid != "img_logo"
    assert g.resources["img_logo"].payload["tint"] == "#000000"
    assert g.resources[new_rid].payload["tint"] == "#9BC028"
    assert g.get_affected_objects("img_logo") == {"page2_logo"}
    assert g.get_affected_objects(new_rid) == {"page1_logo"}


def test_dependency_graph_cycle_detection_and_transitive_impact():
    g = ObjectDependencyGraph()
    g.register_resource("xo_leaf", "xobject", depends_on=["xo_parent"])
    g.register_resource("xo_parent", "xobject", depends_on=["xo_leaf"])
    g.link_object_resource("obj_1", "xo_parent")

    cycles = g.detect_cycles()
    assert len(cycles) >= 1
    assert "obj_1" in g.get_affected_objects("xo_leaf")


def test_dirty_tracker_journal_protected_conflict_and_rollback():
    tracker = DirtyObjectTracker(base_revision=1)
    tracker.register_object("weight_txt", {"text": "1 kg", "color": "#FFFFFF"})
    tracker.register_object("mesh_bg", {"effect": "corel_mesh"}, protected=True)

    # Protected object cannot be mutated
    with pytest.raises(ProtectedObjectError):
        tracker.apply_edit("mesh_bg", expected_revision=1, updates={"effect": "flat"})

    # Stale revision conflict is rejected and flagged
    with pytest.raises(RevisionConflictError):
        tracker.apply_edit("weight_txt", expected_revision=0, updates={"text": "2 kg"})
    assert tracker.states["weight_txt"] == ObjectDirtyState.CONFLICTED

    # Transactional edit + rollback restores clean state
    tracker.states["weight_txt"] = ObjectDirtyState.CLEAN
    tracker.begin_transaction()
    entries = tracker.apply_edit("weight_txt", expected_revision=1, updates={"text": "500 g"})
    assert len(entries) == 1
    assert entries[0].old_value == "1 kg"
    assert entries[0].new_value == "500 g"
    assert tracker.dirty_object_ids() == ["weight_txt"]

    tracker.rollback()
    assert tracker.properties["weight_txt"]["text"] == "1 kg"
    assert tracker.states["weight_txt"] == ObjectDirtyState.CLEAN
    assert tracker.journal == []

    # Commit advances revision
    tracker.begin_transaction()
    tracker.apply_edit("weight_txt", expected_revision=1, updates={"text": "2 kg"})
    assert tracker.commit() == 2
    assert tracker.properties["weight_txt"]["text"] == "2 kg"
