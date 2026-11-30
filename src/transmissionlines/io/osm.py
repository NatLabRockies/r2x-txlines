"""Read OpenStreetMap power data, and build ``r2x-txlines`` lines from circuit records.

:func:`read_power` pulls power lines, supports and substations out of OSM files
(``.osm.pbf`` from Geofabrik, or ``.osm`` XML), keeping each way's ordered node IDs; the
tag helpers read OSM's tag syntax. :mod:`transmissionlines.io.osm_circuits` joins and
corrects the raw ways into :class:`CircuitRecord` objects, which :func:`line_from_circuit`
turns into a line, or :func:`route_geometry` into a route to rate along.

Reading needs the ``osm`` extra (``osmium``, ``shapely``); the records and line building
do not.
"""

from dataclasses import dataclass, field
from os import PathLike

from transmissionlines.models.assets import CrossSectionTransmissionLine, RoutedTransmissionLine
from transmissionlines.models.common import Bus, GeographicPoint
from transmissionlines.models.configurations import TowerConfiguration
from transmissionlines.models.routing import (
    ElectricalTower, LineSpan, RouteGeometry, StartEnd, span_component_name, tower_component_name,
)

Coordinate = tuple[float, float]  # (longitude, latitude)
LINE_POWER = frozenset({"line", "cable"})
SUPPORT_POWER = frozenset({"tower", "pole", "portal", "terminal"})
# Wiring inside substations, not lines between them.
SUBSTATION_LINES = frozenset({"busbar", "bay", "internal"})
WIRES_PER_PHASE = {"single": 1, "double": 2, "triple": 3, "quad": 4}
# North American grid frequency. Lines tagged with any other frequency, such as HVDC (0) or
# 25 Hz railway feeders, are not AC grid lines and are skipped when reading.
GRID_FREQUENCY_HZ = 60.0


@dataclass(frozen=True)
class PowerWay:
    osm_id: int
    tags: dict[str, str]
    node_ids: tuple[int, ...]
    coordinates: tuple[Coordinate, ...]


@dataclass(frozen=True)
class Support:
    osm_id: int
    coordinate: Coordinate
    tags: dict[str, str]


@dataclass(frozen=True)
class Substation:
    osm_ref: str  # "way/123" or "relation/456"
    tags: dict[str, str]
    area: object  # shapely (Multi)Polygon


@dataclass(frozen=True)
class OsmPower:
    ways: list[PowerWay]
    supports: dict[int, Support]
    substations: list[Substation]


def read_power(*paths: str | PathLike[str]) -> OsmPower:
    """Read power lines, supports and substations (ways and multipolygons) from OSM files.

    Several files, such as neighbouring state extracts, are combined; objects crossing
    their shared border appear in each and are kept once. Lines tagged with a ``frequency``
    other than :data:`GRID_FREQUENCY_HZ` are skipped.
    """
    import osmium
    from shapely import wkb

    ways, supports, substations = {}, {}, {}
    factory = osmium.geom.WKBFactory()
    for path in paths:
        processor = (
            osmium.FileProcessor(path)
            .with_locations()
            .with_areas(osmium.filter.TagFilter(("power", "substation")))
            .with_filter(osmium.filter.KeyFilter("power"))
        )
        for obj in processor:
            tags = {tag.k: tag.v for tag in obj.tags}
            power = tags.get("power")
            if obj.is_node() and power in SUPPORT_POWER:
                supports[obj.id] = Support(obj.id, (obj.location.lon, obj.location.lat), tags)
            elif (obj.is_way() and power in LINE_POWER and tags.get("line") not in SUBSTATION_LINES
                  and _on_grid(tags) and all(n.location.valid() for n in obj.nodes)):
                ways[obj.id] = PowerWay(
                    obj.id, tags, tuple(n.ref for n in obj.nodes), tuple((n.lon, n.lat) for n in obj.nodes),
                )
            elif obj.is_area() and power == "substation":
                ref = f"{'way' if obj.from_way() else 'relation'}/{obj.orig_id()}"
                substations[ref] = Substation(ref, tags, wkb.loads(factory.create_multipolygon(obj), hex=True))
    return OsmPower(list(ways.values()), supports, list(substations.values()))


def _on_grid(tags: dict[str, str]) -> bool:
    """Return whether every ``frequency`` a way lists, if any, is the grid frequency."""
    for value in split_values(tags.get("frequency")):
        try:
            if float(value) != GRID_FREQUENCY_HZ:
                return False
        except ValueError:
            return False
    return True


def voltage_list(tags: dict[str, str]) -> list[float | None]:
    """Return each ``;``-entry of ``voltage`` in kV, None where unreadable, keeping positions."""
    values: list[float | None] = []
    for value in split_values(tags.get("voltage")):
        try:
            kv = float(value) / 1000
        except ValueError:
            kv = None
        values.append(kv if kv and kv > 0 else None)
    return values


def voltages_kv(tags: dict[str, str]) -> list[float]:
    """Return the distinct voltages a way carries; ``69000;69000`` is two circuits at one."""
    return list(dict.fromkeys(kv for kv in voltage_list(tags) if kv is not None))


def split_values(value: str | None) -> list[str]:
    """Split an OSM ``;``-separated tag value into its stripped entries."""
    return [part.strip() for part in value.split(";")] if value else []


def values_at(tags, key, positions, count, parse) -> list:
    """Read one voltage's entries of a ``;``-list aligned with ``voltage``; all or nothing."""
    parts = split_values(tags.get(key))
    if len(parts) == count:
        raw = [parts[i] for i in positions]
    elif len(parts) == 1 and len(positions) == count:  # one value for e.g. ``230000;230000``
        raw = parts
    else:
        return []
    try:
        values = [parse(part) for part in raw]
    except ValueError:
        return []
    return values if None not in values else []


def structure_form(tags: dict[str, str]) -> str | None:
    """Return a support's ``ElectricalTower.structure_form`` from its tags, or None."""
    design = tags.get("design", "").lower().replace("_", "-")
    if "h-frame" in design:
        return "h_frame"
    if "y-frame" in design:
        return "y_frame"
    structure = tags.get("structure")
    if structure == "lattice":
        return "lattice"
    if structure in {"tubular", "solid"} or tags.get("power") == "pole":
        return "pole"
    return None


def support_role(tags: dict[str, str]) -> str | None:
    """Return a support's ``ElectricalTower.support_role`` from its tags, or None."""
    if tags.get("line_management") == "termination":
        return "terminal"
    return {"anchor": "retention", "suspension": "suspension"}.get(tags.get("line_attachment", ""))


@dataclass(frozen=True)
class TowerRecord:
    osm_node_id: int
    coordinate: Coordinate
    route_index: int  # position in CircuitRecord.route
    structure_form: str | None
    support_role: str | None
    elevation_ft: float | None = None
    tags: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class BusRecord:
    substation_ref: str
    name: str | None
    location: Coordinate  # one point inside the substation, shared by every line ending there
    distance_m: float = 0.0  # from the circuit's end to the substation outline; review long ones


@dataclass(frozen=True)
class CircuitRecord:
    """One circuit at one voltage, ready for enrichment and line building."""

    circuit_id: str
    voltage_kv: float
    way_ids: tuple[int, ...]
    route: tuple[Coordinate, ...]
    towers: tuple[TowerRecord, ...]
    from_bus: BusRecord | None
    to_bus: BusRecord | None
    circuits: int | None
    subconductor_count: int | None
    tags: dict[str, str]  # tags every joined way agrees on
    provenance: dict[str, str]  # field -> where its value came from


def route_geometry(record: CircuitRecord) -> RouteGeometry:
    """Return a circuit's route for ``thermal_rating(..., route=...)``."""
    return RouteGeometry(coordinates=list(record.route), source_feature_ids=[f"way/{w}" for w in record.way_ids])


def line_from_circuit(
    record: CircuitRecord,
    configuration: TowerConfiguration,
    *,
    earth_resistivity_ohm_m: float = 100.0,
    default_structure_form: str = "lattice",
) -> RoutedTransmissionLine | CrossSectionTransmissionLine:
    """Build the line a circuit record supports, every tower using ``configuration``.

    A circuit with substations at both ends and mapped towers becomes a
    :class:`RoutedTransmissionLine`. Each end of its route is extended to its
    substation's bus location, where a terminal tower is placed, so every line ending at
    a substation shares one bus. Any other circuit becomes a
    :class:`CrossSectionTransmissionLine`, to be rated along :func:`route_geometry`.
    """
    electrical = dict(
        name=record.circuit_id, nominal_voltage_kv=record.voltage_kv,
        nominal_frequency_hz=GRID_FREQUENCY_HZ,
        earth_resistivity_ohm_m=earth_resistivity_ohm_m,
    )
    if not (record.from_bus and record.to_bus and record.towers):
        return CrossSectionTransmissionLine(**electrical, configuration=configuration)

    # Extend the route to each bus location (``offset`` shifts tower indexes if one is
    # prepended), then list the stops: (route index, mapped tower or None for an added terminal).
    route = list(record.route)
    offset = 0
    if route[0] != record.from_bus.location:
        route.insert(0, record.from_bus.location)
        offset = 1
    if route[-1] != record.to_bus.location:
        route.append(record.to_bus.location)
    stops: list[tuple[int, TowerRecord | None]] = [(t.route_index + offset, t) for t in record.towers]
    if stops[0][0] != 0:
        stops.insert(0, (0, None))
    if stops[-1][0] != len(route) - 1:
        stops.append((len(route) - 1, None))
    towers = []
    for sequence, (index, mapped) in enumerate(stops):
        longitude, latitude = route[index]
        terminal = sequence in (0, len(stops) - 1)
        towers.append(ElectricalTower(
            name=tower_component_name(record.circuit_id, sequence),
            tower_id=f"node/{mapped.osm_node_id}" if mapped else f"end/{sequence}",
            sequence=sequence,
            location=GeographicPoint(
                longitude_deg=longitude, latitude_deg=latitude,
                elevation_ft=mapped.elevation_ft if mapped else None,
            ),
            configuration=configuration,
            structure_form=(mapped and mapped.structure_form) or default_structure_form,
            support_role="terminal" if terminal else (mapped.support_role or "suspension"),
        ))
    spans = []
    for sequence, ((first, _), (last, _)) in enumerate(zip(stops, stops[1:])):
        # A span runs between consecutive towers: route points `first` to `last`, both included.
        name = span_component_name(record.circuit_id, sequence)
        spans.append(LineSpan(
            name=name, span_id=f"span/{sequence}", sequence=sequence,
            start_end=StartEnd(name=f"{name}:endpoints", start=towers[sequence], end=towers[sequence + 1]),
            route_geometry=RouteGeometry(coordinates=route[first:last + 1]),
        ))
    return RoutedTransmissionLine(
        **electrical, spans=spans,
        from_bus=Bus(name=record.from_bus.substation_ref, location=towers[0].location),
        to_bus=Bus(name=record.to_bus.substation_ref, location=towers[-1].location),
    )


__all__ = [
    "GRID_FREQUENCY_HZ", "BusRecord", "CircuitRecord", "OsmPower", "PowerWay", "Substation", "Support", "TowerRecord",
    "line_from_circuit", "read_power", "route_geometry",
]
