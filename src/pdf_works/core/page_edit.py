"""Non-destructive in-memory page edits. No PDF is opened here."""
from __future__ import annotations
from dataclasses import dataclass, replace
import json


@dataclass(frozen=True)
class PageSpec:
    source_index: int
    rotation_delta: int = 0
    fine_tenths: int = 0
    instance_id: int = 0
    geometry_json: str | None = None

    def geometry_config(self):
        return json.loads(self.geometry_json) if self.geometry_json is not None else None


class EditSession:
    def __init__(self, page_count: int):
        if page_count < 1:
            raise ValueError("PDF must have at least one page")
        self._pages = [PageSpec(i, instance_id=i + 1) for i in range(page_count)]
        self._next_id = page_count + 1
        self._redo: list[list[PageSpec]] = []
        self._history: list[list[PageSpec]] = []
        self._tilting: tuple[int, ...] | None = None

    @property
    def pages(self) -> tuple[PageSpec, ...]:
        return tuple(self._pages)

    @property
    def can_undo(self) -> bool:
        return bool(self._history)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def insert_specs(self, at, specs):
        specs = tuple(specs)
        if type(at) is not int or not 0 <= at <= len(self._pages):
            raise IndexError("Invalid insertion position")
        if not specs or len(self._pages) + len(specs) > 10000:
            raise ValueError("ページ数は1〜10000の範囲で指定してください")
        copies = []
        for p in specs:
            copies.append(replace(p, instance_id=self._next_id))
            self._next_id += 1
        self._record()
        self._pages[at:at] = copies
        return tuple(p.instance_id for p in copies)

    def duplicate_many(self, indices):
        selected = self._indices(indices)
        return self.insert_specs(selected[-1] + 1, [self._pages[i] for i in selected])

    def replace_source(self, at, indices):
        self._indices([at])
        specs = [PageSpec(i) for i in indices]
        if not specs or len(self._pages) - 1 + len(specs) > 10000:
            raise ValueError("ページ数は1〜10000の範囲で指定してください")
        copies = []
        for p in specs:
            copies.append(replace(p, instance_id=self._next_id))
            self._next_id += 1
        self._record()
        self._pages[at:at + 1] = copies
        return tuple(p.instance_id for p in copies)

    def reverse(self):
        if len(self._pages) > 1:
            self._record()
            self._pages.reverse()

    def insert_sources(self, at, indices):
        return self.insert_specs(at, [PageSpec(i) for i in indices])

    def end_tilting(self):
        """The next tilt change starts a new undo step, for example after saving."""
        self._tilting = None

    def _record(self):
        self._tilting = None
        self._redo.clear()
        self._history.append(self._pages.copy())
        if len(self._history) > 100:
            self._history.pop(0)

    def _indices(self, indices: list[int] | tuple[int, ...]) -> list[int]:
        if not indices:
            raise ValueError("Select at least one page")
        if any(type(index) is not int or not 0 <= index < len(self._pages)
               for index in indices):
            raise IndexError("Page out of range")
        selected = sorted(set(indices))
        if len(selected) != len(indices):
            raise ValueError("Duplicate selected page")
        return selected

    def rotate(self, index: int, degrees: int):
        self.rotate_many([index], degrees)

    def rotate_many(self, indices: list[int] | tuple[int, ...], degrees: int):
        if degrees not in (-90, 90, 180):
            raise ValueError("Only right-angle rotation is supported in beta")
        selected = self._indices(indices)
        if any(self._pages[i].geometry_json is not None for i in selected):
            raise ValueError("加工設定を解除してから回転してください")
        self._record()
        for index in selected:
            item = self._pages[index]
            self._pages[index] = replace(item, rotation_delta=(item.rotation_delta + degrees) % 360)

    def set_fine_many(self, indices: list[int] | tuple[int, ...], tenths: int):
        """Set the residual page tilt, in tenths of a degree (-10 to +10°)."""
        if type(tenths) is not int or not -100 <= tenths <= 100:
            raise ValueError("Fine tilt must be between -10.0° and +10.0°")
        selected = self._indices(indices)
        if any(self._pages[i].geometry_json is not None for i in selected):
            raise ValueError("加工設定を解除してから傾きを変更してください")
        if all(self._pages[i].fine_tenths == tenths for i in selected):
            return
        # Repeated 0.1 degree steps on the same pages are one undo step; a value
        # that was typed in stays a step of its own.
        small = all(abs(self._pages[i].fine_tenths - tenths) <= 1 for i in selected)
        target = tuple(self._pages[i].instance_id for i in selected)
        if not small or self._tilting != target:
            self._record()
        self._tilting = target if small else None
        for i in selected:
            old = self._pages[i]
            self._pages[i] = replace(old, fine_tenths=tenths)

    def set_geometry_many(self, indices, config):
        """One immutable history step. Caller validates dimensions in the worker."""
        selected = self._indices(indices)
        encoded = None if config is None else json.dumps(
            config, sort_keys=True, allow_nan=False, separators=(",", ":"))
        if all(self._pages[i].geometry_json == encoded for i in selected):
            return
        self._record()
        for i in selected:
            self._pages[i] = replace(self._pages[i], geometry_json=encoded)

    def geometry_snapshot(self):
        return [p.geometry_config() for p in self._pages]

    def fine_snapshot(self) -> list[int]:
        return [p.fine_tenths for p in self._pages]

    def state_snapshot(self) -> list[tuple[int, int, int]]:
        return [(p.source_index, p.rotation_delta, p.fine_tenths)
                for p in self._pages]

    def delete(self, index: int):
        self.delete_many([index])

    def delete_many(self, indices: list[int] | tuple[int, ...]):
        selected = self._indices(indices)
        if len(selected) >= len(self._pages):
            raise ValueError("The last remaining page cannot be removed")
        self._record()
        for index in reversed(selected):
            del self._pages[index]

    def tidy(self, turns: dict[int, int], deleted):
        """Turn some pages and delete others as one undo step."""
        deleted = self._indices(deleted) if deleted else []
        turned = self._indices(list(turns)) if turns else []
        if not deleted and not turned:
            return
        if len(deleted) >= len(self._pages):
            raise ValueError("The last remaining page cannot be removed")
        if set(deleted) & set(turned) or any(d not in (90, 180, 270) for d in turns.values()):
            raise ValueError("Invalid page changes")
        if any(self._pages[i].geometry_json is not None for i in turned):
            raise ValueError("加工設定を解除してから回転してください")
        self._record()
        for i in turned:
            page = self._pages[i]
            self._pages[i] = replace(page, rotation_delta=(page.rotation_delta + turns[i]) % 360)
        for i in reversed(deleted):
            del self._pages[i]

    def move(self, from_index: int, to_index: int):
        self._indices([from_index])
        if not 0 <= to_index < len(self._pages):
            raise IndexError("Destination page out of range")
        if from_index == to_index:
            return
        self._record()
        self._pages.insert(to_index, self._pages.pop(from_index))

    def move_block(self, indices, at: int) -> bool:
        """Gather pages, in order, before the page now at `at`. One undo step."""
        selected = self._indices(indices)
        if type(at) is not int or not 0 <= at <= len(self._pages):
            raise IndexError("Invalid insertion position")
        chosen = set(selected)
        rest = [page for i, page in enumerate(self._pages) if i not in chosen]
        position = at - sum(i < at for i in selected)
        moved = rest[:position] + [self._pages[i] for i in selected] + rest[position:]
        if moved == self._pages:
            return False
        self._record()
        self._pages = moved
        return True

    def undo(self) -> bool:
        if not self._history:
            return False
        self._tilting = None
        self._redo.append(self._pages.copy())
        self._pages = self._history.pop()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._tilting = None
        self._history.append(self._pages.copy())
        self._pages = self._redo.pop()
        return True

    def snapshot(self) -> list[tuple[int, int]]:
        return [(p.source_index, p.rotation_delta) for p in self._pages]
