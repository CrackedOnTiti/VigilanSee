# Choosing a static sight line check

For [#160](https://github.com/CrackedOnTiti/VigilanSee/issues/160) we compare the same segments with different representations. The [pilot](../../experiments/map_geometry/SUMMARY.md) describes the Dust II source, licence and measurements.

## Collision mesh or grid?

A collision mesh keeps thin features that a coarse grid can lose. We chose [Awpy-data](https://github.com/pnxenopoulos/awpy-data#licensing) because it publishes versioned collision meshes. Another option is to [export a local map](https://github.com/ValveResourceFormat/ValveResourceFormat/blob/master/docs/guides/exporting-maps.md). An export would still need checks for glass, invisible collision surfaces and static objects. A tool licence does not grant rights to distribute the map.

We tested a [grid and triangle scan](../../experiments/map_geometry/los_prototype.py) against solid boxes with an opening. A grid cell is occupied if it touches either box. This can close gaps. On [10,000 synthetic segments](../../experiments/map_geometry/benchmark.txt), the triangle scan matched the box test. The grids missed no blockers in this sample but blocked 355 to 3,701 clear segments depending on cell size.

A [bounding volume hierarchy](../../experiments/map_geometry/mesh_index.py) skips groups of triangles beyond the segment. On [3,072 synthetic triangles](../../experiments/map_geometry/benchmark.txt), the scan took 427 microseconds per query and the index took 26. This comparison uses rotated walls. It does not give the speedup on Dust II.

## Limits

We test the finite segment between two points. A non-parallel contact on a triangle edge or endpoint counts as blocked. Coplanar rays and degenerate faces are skipped. A clear line does not establish that the target was in view. A blocked eye point does not rule out a visible shoulder.

Use the [previous tick](../../experiments/map_geometry/SUMMARY.md#which-tick-can-we-use-for-a-lethal-hit) for exploratory checks of lethal hits. Verify the map revision and collect independent labels before drawing conclusions about visibility. Keep static geometry separate from time-dependent blockers. Doors and breakable objects need state at the event tick. Smoke needs a separate volume check. Record missing state as unknown.
