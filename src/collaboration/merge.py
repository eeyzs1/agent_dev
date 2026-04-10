from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Any


@dataclass
class MergeResult:
    success: bool
    merged_content: str = ""
    has_conflicts: bool = False
    conflict_regions: list[dict[str, Any]] = field(default_factory=list)
    auto_resolved_count: int = 0
    manual_conflict_count: int = 0


class ThreeWayMerger:
    def merge(self, base: str, theirs: str, ours: str) -> MergeResult:
        if theirs == ours:
            return MergeResult(success=True, merged_content=theirs)

        if theirs == base:
            return MergeResult(success=True, merged_content=ours)

        if ours == base:
            return MergeResult(success=True, merged_content=theirs)

        base_lines = base.splitlines(keepends=True)
        theirs_lines = theirs.splitlines(keepends=True)
        ours_lines = ours.splitlines(keepends=True)

        diff_theirs = list(difflib.unified_diff(base_lines, theirs_lines, n=0))
        diff_ours = list(difflib.unified_diff(base_lines, ours_lines, n=0))

        if not diff_theirs and not diff_ours:
            return MergeResult(success=True, merged_content=base)

        theirs_changes = self._extract_changes(base_lines, theirs_lines)
        ours_changes = self._extract_changes(base_lines, ours_lines)

        conflict_regions = self._find_overlapping_changes(theirs_changes, ours_changes)

        if not conflict_regions:
            merged = self._apply_non_conflicting_changes(base_lines, theirs_changes, ours_changes)
            return MergeResult(
                success=True,
                merged_content=merged,
                has_conflicts=False,
                auto_resolved_count=len(theirs_changes) + len(ours_changes),
            )

        merged = self._merge_with_conflicts(base_lines, theirs_changes, ours_changes, conflict_regions)
        return MergeResult(
            success=False,
            merged_content=merged,
            has_conflicts=True,
            conflict_regions=conflict_regions,
            auto_resolved_count=len(theirs_changes) + len(ours_changes) - len(conflict_regions),
            manual_conflict_count=len(conflict_regions),
        )

    def _extract_changes(
        self, base_lines: list[str], modified_lines: list[str]
    ) -> list[dict[str, Any]]:
        changes: list[dict[str, Any]] = []
        matcher = difflib.SequenceMatcher(None, base_lines, modified_lines)

        for op, i1, i2, j1, j2 in matcher.get_opcodes():
            if op == "equal":
                continue
            changes.append({
                "op": op,
                "base_start": i1,
                "base_end": i2,
                "mod_start": j1,
                "mod_end": j2,
                "content": modified_lines[j1:j2],
            })

        return changes

    def _find_overlapping_changes(
        self,
        theirs: list[dict[str, Any]],
        ours: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        conflicts: list[dict[str, Any]] = []

        for t in theirs:
            for o in ours:
                if self._ranges_overlap(
                    t["base_start"], t["base_end"],
                    o["base_start"], o["base_end"],
                ):
                    conflicts.append({
                        "theirs": t,
                        "ours": o,
                        "base_range": (
                            min(t["base_start"], o["base_start"]),
                            max(t["base_end"], o["base_end"]),
                        ),
                    })

        return conflicts

    def _ranges_overlap(self, s1: int, e1: int, s2: int, e2: int) -> bool:
        return s1 < e2 and s2 < e1

    def _apply_non_conflicting_changes(
        self,
        base_lines: list[str],
        theirs: list[dict[str, Any]],
        ours: list[dict[str, Any]],
    ) -> str:
        all_changes = sorted(
            theirs + ours,
            key=lambda c: c["base_start"],
            reverse=True,
        )

        result = list(base_lines)
        for change in all_changes:
            start = change["base_start"]
            end = change["base_end"]
            result[start:end] = change["content"]

        return "".join(result)

    def _merge_with_conflicts(
        self,
        base_lines: list[str],
        theirs: list[dict[str, Any]],
        ours: list[dict[str, Any]],
        conflict_regions: list[dict[str, Any]],
    ) -> str:
        result = list(base_lines)
        conflict_base_ranges = set()
        for cr in conflict_regions:
            bs, be = cr["base_range"]
            for i in range(bs, be):
                conflict_base_ranges.add(i)

        non_conflict_theirs = [
            c for c in theirs
            if not any(
                self._ranges_overlap(c["base_start"], c["base_end"], cr["base_range"][0], cr["base_range"][1])
                for cr in conflict_regions
            )
        ]
        non_conflict_ours = [
            c for c in ours
            if not any(
                self._ranges_overlap(c["base_start"], c["base_end"], cr["base_range"][0], cr["base_range"][1])
                for cr in conflict_regions
            )
        ]

        all_safe = sorted(
            non_conflict_theirs + non_conflict_ours,
            key=lambda c: c["base_start"],
            reverse=True,
        )

        for change in all_safe:
            result[change["base_start"]:change["base_end"]] = change["content"]

        conflict_markers: list[str] = []
        for cr in conflict_regions:
            bs, be = cr["base_range"]
            theirs_content = cr["theirs"]["content"]
            ours_content = cr["ours"]["content"]
            marker = (
                f"<<<<<<< THEIRS ({cr['theirs'].get('source', 'unknown')})\n"
                + "".join(theirs_content)
                + "=======\n"
                + "".join(ours_content)
                + f">>>>>>> OURS ({cr['ours'].get('source', 'unknown')})\n"
            )
            conflict_markers.append(marker)

        return "".join(result) + "\n" + "".join(conflict_markers)
