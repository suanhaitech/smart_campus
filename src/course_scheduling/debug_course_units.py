import re

total_components = 0
total_units = 0

with open(
    "debug_course_units.txt",
    "r",
    encoding="utf-8"
) as f:

    text = f.read()

for m in re.finditer(
    r"components=(\d+)\s+units=(\d+)",
    text
):

    total_components += int(
        m.group(1)
    )

    total_units += int(
        m.group(2)
    )

print(
    "total_components =",
    total_components
)

print(
    "total_units =",
    total_units
)

print(
    "delta =",
    total_units - total_components
)