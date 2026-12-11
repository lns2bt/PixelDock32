from itertools import permutations, product
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.config import Settings


class LEDMapper:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.width = settings.panel_columns
        self.height = settings.panel_rows
        self._runtime_overrides: dict[str, object] = {}
        self.revision = 0
        self._pixel_fixes: dict[str, dict[str, int]] = {}
        self._state_file = Path(settings.mapping_state_file)
        # Mapping is static for the runtime config; precompute for the hot render path.
        self._rebuild_xy_index_table()
        self._load_persisted_state()

    def _rebuild_xy_index_table(self) -> None:
        self._xy_index_table = [
            [self._compute_index(x, y) for x in range(self.width)]
            for y in range(self.height)
        ]

    def _effective(self, key: str):
        if key in self._runtime_overrides:
            return self._runtime_overrides[key]
        return getattr(self.settings, key)

    def _effective_panel_count(self) -> int:
        return max(int(self._effective("chain_panels")), 1)

    def apply_runtime_overrides(
        self,
        *,
        first_pixel_offset: int,
        data_starts_right: bool,
        serpentine: bool,
        panel_order: list[int],
        panel_rotations: list[int],
    ) -> dict:
        overrides = self._normalize_runtime_overrides(
            first_pixel_offset, data_starts_right, serpentine, panel_order, panel_rotations
        )
        self._save_runtime_overrides(overrides)
        return self.get_runtime_mapping_snapshot()

    def _normalize_runtime_overrides(
        self, first_pixel_offset, data_starts_right, serpentine, panel_order, panel_rotations
    ) -> dict:
        panel_count = self._effective_panel_count()
        if len(panel_order) != panel_count:
            raise ValueError(f"panel_order length must be exactly {panel_count}")
        if len(set(panel_order)) != panel_count:
            raise ValueError("panel_order entries must be unique")
        if any(item < 0 or item >= panel_count for item in panel_order):
            raise ValueError(f"panel_order entries must be in range 0..{panel_count - 1}")

        normalized_rotations = [self._normalize_rotation(value) for value in panel_rotations]
        if len(normalized_rotations) != panel_count:
            raise ValueError(f"panel_rotations length must be exactly {panel_count}")

        return {
            "first_pixel_offset": int(first_pixel_offset),
            "data_starts_right": bool(data_starts_right),
            "serpentine": bool(serpentine),
            "panel_order": [int(item) for item in panel_order],
            "panel_rotations": normalized_rotations,
        }

    def clear_runtime_overrides(self) -> dict:
        self._save_runtime_overrides({})
        return self.get_runtime_mapping_snapshot()

    def _save_runtime_overrides(self, overrides: dict) -> None:
        self._persist_state(overrides, self._pixel_fixes)
        self._runtime_overrides = overrides
        self._rebuild_xy_index_table()
        self.revision += 1

    def get_runtime_mapping_snapshot(self) -> dict:
        panel_count = self._effective_panel_count()
        active = bool(self._runtime_overrides)
        panel_order = list(self._effective("panel_order"))
        panel_rotations = list(self._effective("panel_rotations"))
        if len(panel_order) != panel_count:
            panel_order = list(range(panel_count))
        if len(panel_rotations) < panel_count:
            panel_rotations = panel_rotations + [0] * (panel_count - len(panel_rotations))
        elif len(panel_rotations) > panel_count:
            panel_rotations = panel_rotations[:panel_count]
        return {
            "active": active,
            "first_pixel_offset": int(self._effective("first_pixel_offset")),
            "data_starts_right": bool(self._effective("data_starts_right")),
            "serpentine": bool(self._effective("serpentine")),
            "panel_order": [int(item) for item in panel_order],
            "panel_rotations": [self._normalize_rotation(value) for value in panel_rotations],
            "panel_count": panel_count,
            "panel_width": int(self._effective("panel_width")),
            "panel_height": int(self._effective("panel_height")),
            "panel_columns": int(self._effective("panel_columns")),
            "panel_rows": int(self._effective("panel_rows")),
            "led_count": int(self._effective("led_count")),
            "source": "runtime_override" if active else "settings",
            "pixel_fixes_count": len(self._pixel_fixes),
        }

    def _pixel_fix_key(self, logical_x: int, logical_y: int) -> str:
        return f"{int(logical_x)},{int(logical_y)}"

    def _validate_coordinate(self, *, x: int, y: int) -> None:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            raise ValueError("coordinate out of range")

    def _normalize_fix(self, *, logical_x: int, logical_y: int, observed_x: int, observed_y: int) -> dict[str, int]:
        logical_x = int(logical_x)
        logical_y = int(logical_y)
        observed_x = int(observed_x)
        observed_y = int(observed_y)
        self._validate_coordinate(x=logical_x, y=logical_y)
        self._validate_coordinate(x=observed_x, y=observed_y)
        return {
            "logical_x": logical_x,
            "logical_y": logical_y,
            "observed_x": observed_x,
            "observed_y": observed_y,
        }

    def set_pixel_fix(self, *, logical_x: int, logical_y: int, observed_x: int, observed_y: int) -> list[dict[str, int]]:
        fix = self._normalize_fix(
            logical_x=logical_x,
            logical_y=logical_y,
            observed_x=observed_x,
            observed_y=observed_y,
        )
        key = self._pixel_fix_key(fix["logical_x"], fix["logical_y"])
        self._save_pixel_fixes({**self._pixel_fixes, key: fix})
        return self.get_pixel_fixes_snapshot()

    def replace_pixel_fixes(self, fixes: list[dict]) -> list[dict[str, int]]:
        self._save_pixel_fixes(self._normalize_pixel_fixes(fixes))
        return self.get_pixel_fixes_snapshot()

    def _normalize_pixel_fixes(self, fixes: list[dict]) -> dict[str, dict[str, int]]:
        normalized: dict[str, dict[str, int]] = {}
        for raw in fixes:
            fix = self._normalize_fix(
                logical_x=int(raw["logical_x"]),
                logical_y=int(raw["logical_y"]),
                observed_x=int(raw["observed_x"]),
                observed_y=int(raw["observed_y"]),
            )
            normalized[self._pixel_fix_key(fix["logical_x"], fix["logical_y"])] = fix
        return normalized

    def clear_pixel_fixes(self) -> list[dict[str, int]]:
        self._save_pixel_fixes({})
        return self.get_pixel_fixes_snapshot()

    def _save_pixel_fixes(self, fixes: dict[str, dict[str, int]]) -> None:
        self._persist_state(self._runtime_overrides, fixes)
        self._pixel_fixes = fixes
        self.revision += 1

    def get_pixel_fixes_snapshot(self) -> list[dict[str, int]]:
        values = sorted(self._pixel_fixes.values(), key=lambda item: (item["logical_y"], item["logical_x"]))
        return [dict(item) for item in values]

    def _load_persisted_state(self) -> None:
        if not self._state_file.exists():
            return
        try:
            raw = json.loads(self._state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return

        runtime_overrides = raw.get("runtime_overrides") if isinstance(raw, dict) else None
        if isinstance(runtime_overrides, dict):
            try:
                self._runtime_overrides = self._normalize_runtime_overrides(
                    first_pixel_offset=int(runtime_overrides.get("first_pixel_offset", 0)),
                    data_starts_right=bool(runtime_overrides.get("data_starts_right", True)),
                    serpentine=bool(runtime_overrides.get("serpentine", True)),
                    panel_order=[int(item) for item in runtime_overrides.get("panel_order", [])],
                    panel_rotations=[int(item) for item in runtime_overrides.get("panel_rotations", [])],
                )
            except (TypeError, ValueError, OverflowError):
                pass
            else:
                self._rebuild_xy_index_table()

        fixes = raw.get("pixel_fixes") if isinstance(raw, dict) else None
        if isinstance(fixes, list):
            try:
                self._pixel_fixes = self._normalize_pixel_fixes(fixes)
            except (KeyError, TypeError, ValueError, OverflowError):
                pass

    def _persist_state(self, overrides, fixes) -> None:
        payload = {
            "runtime_overrides": overrides,
            "pixel_fixes": sorted(fixes.values(), key=lambda item: (item["logical_y"], item["logical_x"])),
        }
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self._state_file.parent,
                prefix=f".{self._state_file.name}.", delete=False,
            ) as file:
                temp_path = Path(file.name)
                json.dump(payload, file, indent=2, ensure_ascii=False)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp_path, self._state_file)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def _normalize_rotation(self, value: int) -> int:
        rotation = int(value) % 360
        if rotation not in (0, 90, 180, 270):
            raise ValueError("panel rotation must be one of 0, 90, 180, 270")
        return rotation

    def _resolve_panel_config(self, panel_x: int) -> tuple[int, int]:
        panel_count = self._effective_panel_count()

        panel_order = list(self._effective("panel_order"))
        if len(panel_order) != panel_count:
            panel_order = list(range(panel_count))

        panel_rotations = list(self._effective("panel_rotations"))
        if len(panel_rotations) < panel_count:
            panel_rotations = panel_rotations + [0] * (panel_count - len(panel_rotations))
        elif len(panel_rotations) > panel_count:
            panel_rotations = panel_rotations[:panel_count]

        physical_index = panel_count - 1 - panel_x if self._effective("data_starts_right") else panel_x
        panel_index = int(panel_order[physical_index])
        if panel_index < 0 or panel_index >= panel_count:
            panel_index = physical_index

        rotation = self._normalize_rotation(panel_rotations[panel_index])
        return panel_index, rotation

    def _rotate_local(self, local_x: int, local_y: int, rotation: int) -> tuple[int, int]:
        panel_w = int(self._effective("panel_width"))
        panel_h = int(self._effective("panel_height"))
        if rotation == 0:
            return local_x, local_y
        if rotation == 90:
            return panel_w - 1 - local_y, local_x
        if rotation == 180:
            return panel_w - 1 - local_x, panel_h - 1 - local_y
        return local_y, panel_h - 1 - local_x

    def map_components(self, x: int, y: int) -> dict:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            raise ValueError("coordinate out of range")

        panel_width = int(self._effective("panel_width"))
        panel_height = int(self._effective("panel_height"))
        first_pixel_offset = int(self._effective("first_pixel_offset"))
        serpentine = bool(self._effective("serpentine"))

        panel_x = x // panel_width
        local_x = x % panel_width
        local_y = y % panel_height

        panel_index, panel_rotation = self._resolve_panel_config(panel_x)
        local_x, local_y = self._rotate_local(local_x, local_y, panel_rotation)

        serpentine_flipped = bool(serpentine and (local_y % 2 == 1))
        if serpentine_flipped:
            local_x = panel_width - 1 - local_x

        pixel_in_panel = local_y * panel_width + local_x
        index = first_pixel_offset + panel_index * (
            panel_width * panel_height
        ) + pixel_in_panel

        return {
            "x": x,
            "y": y,
            "panel_x": panel_x,
            "panel_index": panel_index,
            "panel_rotation": panel_rotation,
            "local_x": local_x,
            "local_y": local_y,
            "serpentine_flipped": serpentine_flipped,
            "pixel_in_panel": pixel_in_panel,
            "index": index,
        }

    def _compute_index(self, x: int, y: int) -> int:
        return int(self.map_components(x, y)["index"])

    def xy_to_index(self, x: int, y: int) -> int:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            raise ValueError("coordinate out of range")
        override = self._pixel_fixes.get(self._pixel_fix_key(x, y))
        if override:
            x = int(override["observed_x"])
            y = int(override["observed_y"])
        return self._xy_index_table[y][x]

    def _map_index_with_overrides(
        self,
        *,
        x: int,
        y: int,
        first_pixel_offset: int,
        data_starts_right: bool,
        serpentine: bool,
        panel_order: list[int],
        panel_rotations: list[int],
    ) -> int:
        panel_width = int(self.settings.panel_width)
        panel_height = int(self.settings.panel_height)
        panel_count = max(int(self.settings.chain_panels), 1)

        panel_x = x // panel_width
        local_x = x % panel_width
        local_y = y % panel_height

        physical_index = panel_count - 1 - panel_x if data_starts_right else panel_x
        panel_index = int(panel_order[physical_index])
        panel_rotation = self._normalize_rotation(panel_rotations[panel_index])

        local_x, local_y = self._rotate_local(local_x, local_y, panel_rotation)
        if serpentine and (local_y % 2 == 1):
            local_x = panel_width - 1 - local_x

        pixel_in_panel = local_y * panel_width + local_x
        return int(first_pixel_offset) + panel_index * (panel_width * panel_height) + pixel_in_panel

    def infer_runtime_overrides(self, observations: list[dict], max_solutions: int = 8) -> dict:
        panel_count = self._effective_panel_count()
        if panel_count > 6:
            raise ValueError("mapping inference supports up to 6 panels")

        current_mapping = self.get_runtime_mapping_snapshot()
        logical_targets: list[dict] = []
        for item in observations:
            logical_x = int(item["logical_x"])
            logical_y = int(item["logical_y"])
            observed_x = int(item["observed_x"])
            observed_y = int(item["observed_y"])
            logical_index = int(self.map_components(logical_x, logical_y)["index"])
            logical_targets.append(
                {
                    "logical_x": logical_x,
                    "logical_y": logical_y,
                    "observed_x": observed_x,
                    "observed_y": observed_y,
                    "logical_index": logical_index,
                }
            )

        matches: list[dict] = []
        all_orders = list(permutations(range(panel_count)))
        all_rotations = list(product((0, 90, 180, 270), repeat=panel_count))

        for data_starts_right in (False, True):
            for serpentine in (False, True):
                for panel_order in all_orders:
                    for panel_rotations in all_rotations:
                        offset_guess: int | None = None
                        valid = True
                        for obs in logical_targets:
                            base_index = self._map_index_with_overrides(
                                x=obs["observed_x"],
                                y=obs["observed_y"],
                                first_pixel_offset=0,
                                data_starts_right=data_starts_right,
                                serpentine=serpentine,
                                panel_order=list(panel_order),
                                panel_rotations=list(panel_rotations),
                            )
                            inferred_offset = int(obs["logical_index"]) - int(base_index)
                            if offset_guess is None:
                                offset_guess = inferred_offset
                            elif inferred_offset != offset_guess:
                                valid = False
                                break
                        if not valid or offset_guess is None:
                            continue
                        matches.append(
                            {
                                "first_pixel_offset": int(offset_guess),
                                "data_starts_right": bool(data_starts_right),
                                "serpentine": bool(serpentine),
                                "panel_order": [int(value) for value in panel_order],
                                "panel_rotations": [int(value) for value in panel_rotations],
                            }
                        )
                        if len(matches) >= max_solutions:
                            return {
                                "observation_count": len(logical_targets),
                                "solutions_found": len(matches),
                                "solutions": matches,
                                "current_mapping": current_mapping,
                            }

        return {
            "observation_count": len(logical_targets),
            "solutions_found": len(matches),
            "solutions": matches,
            "current_mapping": current_mapping,
        }
