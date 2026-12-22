"""
GOMZI BOB PRO V22.0 — Object Dependency Graph & Copy-on-Write Resource Engine.

Tracks shared resources (fonts, images, gradients, patterns, masks, clipPaths,
symbols, PDF Form XObjects) across objects and pages so an instance-level edit
never mutates unrelated instances or pages (Prompt Sections 07 & 08).
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Set


@dataclass
class ResourceNode:
    resource_id: str
    resource_type: str  # font | image | gradient | pattern | mask | clipPath | symbol | xobject
    payload: Dict[str, Any] = field(default_factory=dict)
    depends_on: Set[str] = field(default_factory=set)


class ObjectDependencyGraph:
    """Directed graph mapping canonical object_ids -> resource_ids and nested resources."""

    def __init__(self) -> None:
        self.resources: Dict[str, ResourceNode] = {}
        self.object_refs: Dict[str, Set[str]] = {}
        self.resource_users: Dict[str, Set[str]] = {}

    def register_resource(
        self,
        resource_id: str,
        resource_type: str,
        payload: Dict[str, Any] | None = None,
        depends_on: List[str] | None = None,
    ) -> ResourceNode:
        node = ResourceNode(
            resource_id=resource_id,
            resource_type=resource_type,
            payload=copy.deepcopy(payload or {}),
            depends_on=set(depends_on or []),
        )
        self.resources[resource_id] = node
        self.resource_users.setdefault(resource_id, set())
        return node

    def link_object_resource(self, object_id: str, resource_id: str) -> None:
        if resource_id not in self.resources:
            raise KeyError(f"Unknown resource_id: {resource_id}")
        self.object_refs.setdefault(object_id, set()).add(resource_id)
        self.resource_users.setdefault(resource_id, set()).add(object_id)

    def get_affected_objects(self, resource_id: str) -> Set[str]:
        """Return all object_ids directly or transitively using `resource_id`."""
        visited_res: Set[str] = set()
        queue = [resource_id]
        affected: Set[str] = set()
        while queue:
            cur = queue.pop()
            if cur in visited_res:
                continue
            visited_res.add(cur)
            affected.update(self.resource_users.get(cur, set()))
            # Reverse lookup: parent resources depending on `cur`
            for rid, node in self.resources.items():
                if cur in node.depends_on and rid not in visited_res:
                    queue.append(rid)
        return affected

    def is_shared_resource(self, resource_id: str) -> bool:
        return len(self.get_affected_objects(resource_id)) > 1

    def detect_cycles(self) -> List[List[str]]:
        """Detect circular resource dependencies (e.g. recursive Form XObject / use)."""
        cycles: List[List[str]] = []
        state: Dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
        stack: List[str] = []

        def dfs(rid: str) -> None:
            state[rid] = 1
            stack.append(rid)
            for dep in self.resources.get(rid, ResourceNode(rid, "unknown")).depends_on:
                if dep not in self.resources:
                    continue
                if state.get(dep, 0) == 1:
                    idx = stack.index(dep)
                    cycles.append(stack[idx:] + [dep])
                elif state.get(dep, 0) == 0:
                    dfs(dep)
            stack.pop()
            state[rid] = 2

        for rid in list(self.resources.keys()):
            if state.get(rid, 0) == 0:
                dfs(rid)
        return cycles

    def clone_resource_for_instance(
        self,
        resource_id: str,
        object_id: str,
        updates: Dict[str, Any] | None = None,
    ) -> str:
        """
        Copy-on-Write: if `resource_id` is shared by multiple objects, clone it
        for `object_id`, apply `updates` only to the clone, and leave all other
        objects bound to the untouched original resource.
        """
        if resource_id not in self.resources:
            raise KeyError(f"Unknown resource_id: {resource_id}")
        if object_id not in self.object_refs or resource_id not in self.object_refs[object_id]:
            raise ValueError(f"Object {object_id} does not reference resource {resource_id}")

        if not self.is_shared_resource(resource_id):
            node = self.resources[resource_id]
            if updates:
                node.payload.update(copy.deepcopy(updates))
            return resource_id

        orig = self.resources[resource_id]
        new_id = f"{resource_id}_cow_{uuid.uuid4().hex[:8]}"
        new_payload = copy.deepcopy(orig.payload)
        if updates:
            new_payload.update(copy.deepcopy(updates))
        self.register_resource(
            resource_id=new_id,
            resource_type=orig.resource_type,
            payload=new_payload,
            depends_on=list(orig.depends_on),
        )
        # Rebind ONLY target object_id
        self.object_refs[object_id].remove(resource_id)
        self.object_refs[object_id].add(new_id)
        self.resource_users[resource_id].discard(object_id)
        self.resource_users[new_id].add(object_id)
        return new_id
