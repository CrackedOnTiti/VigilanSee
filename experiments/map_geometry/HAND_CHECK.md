# Compare Dust II sight lines with in-game observations

Use a local server without smoke, doors in motion or breakable cover. Record the CS2 build, Dust II revision if known, and the tick or screenshot for each check in private notes. Verify that the map matches the Awpy-data release before drawing conclusions. Keep every file with map coordinates outside Git.

Use a CSV with this exact header.

    id,ax,ay,az,bx,by,bz,expected

Use a unique label per line. Enter both endpoints in world units at eye height. Do not use player origins at ground level. Check the exact target point from the first endpoint and enter visible or blocked in lower case. A visible shoulder alone does not establish eye contact. Mark the cases before looking at predictions. Include a clear line, a solid wall, both sides of a corner and a change in elevation. Leave ambiguous lines out.

Run from this folder with the pinned archive and your private CSV.

    python check_lines.py /private/geometry.zip /private/lines.csv

The tool checks the index in both directions and scans the triangles directly. An inconsistent result needs investigation before comparing the label. The program lists cases by ID and returns a nonzero exit code on disagreement. A small sample can reveal mistakes but cannot establish overall accuracy.
