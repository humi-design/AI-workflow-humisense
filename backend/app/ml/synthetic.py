"""Deterministic synthetic industrial data for development and tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import MachineStatus, TagDataType
from app.models.industrial import IndustrialTag, Machine, ProductionLine, SensorReading


@dataclass(slots=True)
class SyntheticDataset:
    name: str
    seed: int
    scenario: str
    sensor_rows: list[dict[str, Any]] = field(default_factory=list)
    production_rows: list[dict[str, Any]] = field(default_factory=list)
    ground_truth: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "seed": self.seed,
            "scenario": self.scenario,
            "synthetic": True,
            "sensor_rows": len(self.sensor_rows),
            "production_rows": len(self.production_rows),
            "ground_truth": self.ground_truth,
            "metadata": self.metadata,
        }


def generate_dataset(
    *,
    seed: int = 42,
    scenario: str = "mixed",
    machines: int = 2,
    sensors: int = 2,
    hours: int = 72,
    interval_minutes: int = 5,
) -> SyntheticDataset:
    rng = np.random.default_rng(seed)
    start = datetime(2026, 1, 1, tzinfo=UTC).replace(tzinfo=None)
    steps = max(48, int(hours * 60 / interval_minutes))
    dataset = SyntheticDataset(
        name=f"SYNTHETIC industrial dataset ({scenario})",
        seed=seed,
        scenario=scenario,
        metadata={
            "synthetic": True,
            "interval_minutes": interval_minutes,
            "hours": hours,
            "machines": machines,
            "sensors": sensors,
            "note": "SYNTHETIC benchmark data; never present as real factory performance.",
        },
    )
    for machine_index in range(machines):
        machine_code = f"SYN-M{machine_index + 1}"
        for sensor_index in range(sensors):
            sensor_name = "Temperature" if sensor_index % 2 == 0 else "Vibration"
            base = 70.0 if sensor_name == "Temperature" else 2.5
            noise = 1.2 if sensor_name == "Temperature" else 0.2
            values = base + rng.normal(0, noise, steps)
            values += np.sin(np.arange(steps) / 12.0) * noise
            if scenario in {"drift", "mixed"} and machine_index == 0:
                values += np.linspace(0, base * 0.2, steps)
            if scenario in {"spikes", "mixed"} and machine_index == 0:
                for index in range(20, steps, max(20, steps // 4)):
                    values[index] += base * 0.7
                    dataset.ground_truth.append(
                        {
                            "type": "anomaly",
                            "machine": machine_code,
                            "sensor": sensor_name,
                            "index": index,
                            "timestamp": (
                                start + timedelta(minutes=index * interval_minutes)
                            ).isoformat(),
                        }
                    )
            if scenario == "level_shift" and machine_index == 0:
                values[steps // 2 :] += base * 0.35
                dataset.ground_truth.append(
                    {
                        "type": "level_shift",
                        "machine": machine_code,
                        "sensor": sensor_name,
                        "index": steps // 2,
                    }
                )
            if scenario in {"missing", "mixed"} and machine_index == 1:
                for index in range(10, steps, 17):
                    values[index] = np.nan
            if scenario == "stuck" and machine_index == 1:
                values[steps // 3 :] = values[steps // 3]
                dataset.ground_truth.append(
                    {"type": "stuck_sensor", "machine": machine_code, "sensor": sensor_name}
                )
            for index, value in enumerate(values):
                if np.isnan(value):
                    continue
                timestamp = start + timedelta(minutes=index * interval_minutes)
                dataset.sensor_rows.append(
                    {
                        "machine_code": machine_code,
                        "machine_type": "CNC" if machine_index == 0 else "Press",
                        "sensor_name": sensor_name,
                        "tag_key": f"{machine_code}.{sensor_name}",
                        "unit": "C" if sensor_name == "Temperature" else "mm/s",
                        "timestamp": timestamp,
                        "value": float(value),
                        "data_origin": "SIMULATED",
                        "synthetic": True,
                    }
                )
            if scenario == "duplicates":
                dataset.sensor_rows.append(dict(dataset.sensor_rows[-1]))
        for index in range(steps):
            produced = float(max(0, 100 + rng.normal(0, 8)))
            rejected = float(max(0, rng.normal(3, 1.5)))
            if (
                scenario in {"production_drop", "mixed"}
                and machine_index == 0
                and index > steps // 2
            ):
                produced *= 0.65
                rejected *= 1.8
            dataset.production_rows.append(
                {
                    "machine_code": machine_code,
                    "timestamp": start + timedelta(minutes=index * interval_minutes),
                    "units_produced": produced,
                    "units_rejected": rejected,
                    "data_origin": "SIMULATED",
                    "synthetic": True,
                }
            )
    return dataset


async def seed_organization(
    session: AsyncSession,
    *,
    organization_id: str,
    scenario: str = "mixed",
    seed: int = 42,
    machines: int = 2,
) -> dict[str, Any]:
    """Create a clearly labelled synthetic plant for one organization."""
    dataset = generate_dataset(seed=seed, scenario=scenario, machines=machines)
    line = ProductionLine(
        organization_id=organization_id,
        code="SYN-LINE-1",
        name="SYNTHETIC demonstration line",
        site="SYNTHETIC demo site",
        description="SYNTHETIC data for Layer 06 development only.",
    )
    session.add(line)
    await session.flush()
    machine_map: dict[str, Machine] = {}
    tag_map: dict[str, IndustrialTag] = {}
    for code in sorted({row["machine_code"] for row in dataset.sensor_rows}):
        machine_type = next(
            row["machine_type"] for row in dataset.sensor_rows if row["machine_code"] == code
        )
        machine = Machine(
            organization_id=organization_id,
            production_line_id=line.id,
            code=code,
            name=f"{code} SYNTHETIC machine",
            machine_type=machine_type,
            status=MachineStatus.RUNNING,
            metadata_json={"synthetic": True},
        )
        session.add(machine)
        await session.flush()
        machine_map[code] = machine
    for row in dataset.sensor_rows:
        machine = machine_map[row["machine_code"]]
        key = row["tag_key"]
        tag = tag_map.get(key)
        if tag is None:
            tag = IndustrialTag(
                organization_id=organization_id,
                machine_id=machine.id,
                production_line_id=line.id,
                tag_key=key,
                name=row["sensor_name"],
                data_type=TagDataType.NUMERIC,
                unit=row["unit"],
                metadata_json={"synthetic": True},
            )
            session.add(tag)
            await session.flush()
            tag_map[key] = tag
        session.add(
            SensorReading(
                organization_id=organization_id,
                tag_id=tag.id,
                value_float=row["value"],
                recorded_at=row["timestamp"],
                source="ml-synthetic",
                data_origin="SIMULATED",
                metadata_json={"synthetic": True, "scenario": scenario},
            )
        )
    for code in sorted({row["machine_code"] for row in dataset.production_rows}):
        machine = machine_map[code]
        for row in (item for item in dataset.production_rows if item["machine_code"] == code):
            produced_key = f"{code}.ProductionCount"
            rejected_key = f"{code}.Rejects"
            for key, value, name in (
                (produced_key, row["units_produced"], "ProductionCount"),
                (rejected_key, row["units_rejected"], "Rejects"),
            ):
                tag = tag_map.get(key)
                if tag is None:
                    tag = IndustrialTag(
                        organization_id=organization_id,
                        machine_id=machine.id,
                        production_line_id=line.id,
                        tag_key=key,
                        name=name,
                        data_type=TagDataType.NUMERIC,
                        unit="units",
                        metadata_json={
                            "synthetic": True,
                            "ml_role": "production" if name == "ProductionCount" else "rejection",
                        },
                    )
                    session.add(tag)
                    await session.flush()
                    tag_map[key] = tag
                session.add(
                    SensorReading(
                        organization_id=organization_id,
                        tag_id=tag.id,
                        value_float=value,
                        recorded_at=row["timestamp"],
                        source="ml-synthetic",
                        data_origin="SIMULATED",
                        metadata_json={"synthetic": True, "scenario": scenario},
                    )
                )
    await session.flush()
    return {
        "synthetic": True,
        "scenario": scenario,
        "seed": seed,
        "line_id": line.id,
        "machines": [machine.id for machine in machine_map.values()],
        "dataset": dataset.as_dict(),
    }
