# -*- coding: utf-8 -*-
"""scenario_loader.py — Load scenarios from TOML config + Python classes."""

import os
import sys
import types

import tomli

from gdm_bench.common.base import BaseScenario, ScenarioMeta
from gdm_bench import setting


def _flatten_toml(d, parent_key=""):
    """Flatten nested TOML dict to dot-notation keys."""
    items = {}
    for k, v in d.items():
        new_key = f"{parent_key}.{k}" if parent_key else k
        if isinstance(v, dict):
            # Check if v has scenario attributes (cql, csv_path, etc.)
            if any(attr in v for attr in ("cql", "csv_path", "vus", "rank")):
                items[new_key] = v
            else:
                items.update(_flatten_toml(v, new_key))
        else:
            items[new_key] = v
    return items


def load_toml_scenarios(toml_path=None):
    """Load scenarios from config/scenarios.toml and return as scenario classes."""
    if toml_path is None:
        toml_path = setting.WORKSPACE_PATH / "config" / "scenarios.toml"
    if not os.path.exists(toml_path):
        return []

    with open(toml_path, "rb") as f:
        config = tomli.loads(f.read().decode("utf-8"))

    # Flatten nested TOML tables
    flat_config = _flatten_toml(config)

    scenarios = []
    for section_name, section in flat_config.items():
        if not isinstance(section, dict):
            continue
        if "cql" not in section:
            continue
        # section_name like "ldbc.step1" or "write.create_node"
        class_name = _to_camel_case(section_name.replace(".", "_"))
        attrs = {
            "abstract": False,
            "name": class_name,
            "cql": section.get("cql", ""),
            "csv_path": section.get("csv_path", ""),
            "param_file": section.get("param_file", ""),
            "param_cols": section.get("param_cols", []),
            "value": section.get("value", "{0}"),
            "value_col": section.get("value_col", ""),
            "vus": section.get("vus", [50, 100, 200]),
            "rank": section.get("rank", 0),
            "is_insert_scenario": section.get("is_insert", False),
            "batch_size": section.get("batch_size", 1),
        }
        # Create a dynamic class inheriting from BaseScenario
        scenario_class = ScenarioMeta(class_name, (BaseScenario,), attrs)
        scenarios.append(scenario_class)

    return scenarios


def _to_camel_case(snake_str):
    """Convert snake_case to CamelCase."""
    components = snake_str.split("_")
    return "".join(x.capitalize() for x in components)


def merge_scenarios(python_scenarios, toml_scenarios):
    """Merge Python scenarios and TOML scenarios, deduplicate by name, sort by rank."""
    all_scenarios = list(python_scenarios)
    existing_names = {s.name for s in all_scenarios}
    for s in toml_scenarios:
        if s.name not in existing_names:
            all_scenarios.append(s)
    return sorted(all_scenarios, key=lambda x: x.rank)
